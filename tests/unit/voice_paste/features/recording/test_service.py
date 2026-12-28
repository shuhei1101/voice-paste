"""features/recording/service.py（Recorder の start・pause・resume・stop・discard・level・start_continuous・stop_continuous）の単体テスト。

音量と画面の消灯の操作は別のスレッドで実行されるため、呼び出しは Harness.finish で終わりを待ってから確かめる。
音量の操作・画面の消灯の抑止・マイクの入力を開く関数・設定を返す関数・話し声の判定を作る関数は、呼び出しを記録する偽物に差し替える。
マイクの入力は、入力のスレッドの代わりにテストが on_frames へ音を流す。
連続録音の区切りのスレッドは本物を動かし、区間や失敗の知らせが届くのを待って確かめる。
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import numpy as np
import pytest

from tests.support.timeouts import TEST_TIMEOUT_KEY, make_limit
from tests.unit.voice_paste.features.recording.helpers import (
    WAIT_SEC,
    FailureSink,
    ScriptedDetector,
    SegmentSink,
    queued_blocks,
    segmenter_threads_gone,
    windows,
)
from voice_paste.shared.errors import (
    DisplayInhibitError,
    MicrophoneUnavailableError,
    VolumeControlError,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from voice_paste.features.recording.service import Recorder
    from voice_paste.features.recording.types import OpenInputFn

SAMPLE_RATE = 16000
CHUNK_SEC = 0.1
VOLUME_BEFORE = 0.8
FADE_SEC = 0.5
MIN_SILENCE_SEC = 0.5
TASK_TIMEOUT_SEC = 10.0
"""音量と画面の消灯の操作の終わりを待つ上限。"""


class FakeStream:
    """sounddevice.InputStream の偽物。stop・close の呼び出しを覚える。"""

    def __init__(self, on_frames: Callable[[np.ndarray], None]) -> None:
        self.on_frames = on_frames
        self.stop_calls = 0
        self.close_calls = 0

    def stop(self) -> None:
        """入力を止めたことを覚える。"""
        self.stop_calls += 1

    def close(self) -> None:
        """入力を閉じたことを覚える。"""
        self.close_calls += 1


@dataclass
class Harness:
    """Recorder と、注入した偽物が覚えた呼び出し。"""

    recorder: Recorder = field(init=False)
    events: list[str] = field(default_factory=list)
    lower_calls: list[tuple[float, float]] = field(default_factory=list)
    restore_calls: list[tuple[float, float]] = field(default_factory=list)
    streams: list[FakeStream] = field(default_factory=list)
    lower_error: Exception | None = None
    restore_error: Exception | None = None
    inhibit_error: Exception | None = None
    release_error: Exception | None = None
    open_error: Exception | None = None
    restore_delay_sec: float = 0.0
    # 立っていない間は、音量と画面の消灯の操作が戻らない（既定は立てておき、すぐ戻る）
    unblocked: threading.Event = field(default_factory=threading.Event)
    # 連続録音を始めるたびに呼ばれ、新しい話し声の判定を返す（既定は常に無音と判定する）
    detector_factory: Callable[[], Callable[[np.ndarray], float]] = field(
        default=lambda: ScriptedDetector([])
    )

    def finish(self, timeout_sec: float = TASK_TIMEOUT_SEC) -> None:
        """積んだ音量と画面の消灯の操作の終わりを待つ（以降の操作は受け付けない）。"""
        self.recorder.close(
            volume_timeout=make_limit(timeout_sec), display_timeout=make_limit(timeout_sec)
        )

    def lower_volume(self, ratio: float, fade: float) -> float:
        """音量を下げる呼び出しを覚え、下げる前の音量を返す。"""
        self.unblocked.wait(TASK_TIMEOUT_SEC)
        self.events.append("lower_volume")
        self.lower_calls.append((ratio, fade))
        if self.lower_error is not None:
            raise self.lower_error
        return VOLUME_BEFORE

    def restore_volume(self, volume: float, fade: float) -> None:
        """音量を戻す呼び出しを覚える。"""
        self.unblocked.wait(TASK_TIMEOUT_SEC)
        time.sleep(self.restore_delay_sec)
        self.events.append("restore_volume")
        self.restore_calls.append((volume, fade))
        if self.restore_error is not None:
            raise self.restore_error

    def inhibit_display(self) -> None:
        """画面の消灯の抑止を覚える。"""
        self.unblocked.wait(TASK_TIMEOUT_SEC)
        self.events.append("inhibit_display")
        if self.inhibit_error is not None:
            raise self.inhibit_error

    def release_display(self) -> None:
        """画面の消灯の抑止の解除を覚える。"""
        self.unblocked.wait(TASK_TIMEOUT_SEC)
        self.events.append("release_display")
        if self.release_error is not None:
            raise self.release_error

    def open_input(self, on_frames: Callable[[np.ndarray], None]) -> FakeStream:
        """マイクの入力を開いた代わりの偽物を返す。"""
        self.events.append("open_input")
        if self.open_error is not None:
            raise self.open_error
        stream = FakeStream(on_frames)
        self.streams.append(stream)
        return stream

    def feed(self, seconds: float) -> None:
        """今開いている入力へ、無音を seconds 秒分（0.1 秒ずつ）流す。"""
        chunk = np.zeros((int(SAMPLE_RATE * CHUNK_SEC), 1), dtype=np.int16)
        for _ in range(round(seconds / CHUNK_SEC)):
            self.streams[-1].on_frames(chunk)

    def feed_square(self, amplitude: int) -> None:
        """今開いている入力へ、振幅 amplitude の矩形の音を 0.1 秒分流す。"""
        frames = int(SAMPLE_RATE * CHUNK_SEC)
        signs = np.where(np.arange(frames) % 2 == 0, 1, -1)
        self.streams[-1].on_frames((signs * amplitude).astype(np.int16).reshape(frames, 1))


@pytest.fixture
def harness_factory() -> Iterator[Callable[..., Harness]]:
    """偽物を注入した Recorder と、その呼び出しの記録を作る関数を返す。作った録音機はテストの後に捨てる（区切りのスレッドを残さない）。"""
    created: list[Harness] = []

    def _create(
        *,
        lower_volume: bool = True,
        volume_percent: float = 50,
        fade_sec: float = FADE_SEC,
        keep_display_on: bool = False,
        segment_stop_sec: float = WAIT_SEC,
    ) -> Harness:
        from tests.unit.voice_paste.settings_helpers import make_test_settings
        from voice_paste.features.recording.service import Recorder

        settings = make_test_settings(
            {
                "recording": {
                    "lower_volume": lower_volume,
                    "volume_percent": volume_percent,
                    "fade_sec": fade_sec,
                    "keep_display_on": keep_display_on,
                }
            }
        ).recording
        harness = Harness()
        harness.unblocked.set()
        harness.recorder = Recorder(
            lower_volume=harness.lower_volume,
            restore_volume=harness.restore_volume,
            inhibit_display=harness.inhibit_display,
            release_display=harness.release_display,
            open_input=cast("OpenInputFn", harness.open_input),
            get_settings=lambda: settings,
            create_speech_detector=lambda: harness.detector_factory(),
            segment_stop_timeout=make_limit(segment_stop_sec),
        )
        created.append(harness)
        return harness

    yield _create

    for harness in created:
        harness.unblocked.set()
        harness.recorder.discard()
        harness.finish()


# === start ===


def test_start(harness_factory: Callable[..., Harness]) -> None:
    """音量を下げてマイクを開く（正常系）。"""
    # 準備
    harness = harness_factory(lower_volume=True, volume_percent=50, fade_sec=0.5)

    # 実行
    harness.recorder.start()
    harness.finish()

    # 検証
    assert harness.lower_calls == [(0.5, 0.5)]
    assert "open_input" in harness.events


def test_start_when_lower_volume_disabled(harness_factory: Callable[..., Harness]) -> None:
    """音量を下げない設定なら音量に触れない（正常系）。"""
    # 準備
    harness = harness_factory(lower_volume=False)

    # 実行
    harness.recorder.start()
    harness.finish()

    # 検証
    assert harness.events == ["open_input"]


def test_start_when_microphone_unavailable(harness_factory: Callable[..., Harness]) -> None:
    """マイクを開けなければ音量を戻す（異常系）。"""
    # 準備
    harness = harness_factory()
    opening_error = OSError("マイクが無い")
    harness.open_error = opening_error

    # 実行・検証
    with pytest.raises(MicrophoneUnavailableError) as exc_info:
        harness.recorder.start()
    assert exc_info.value.__cause__ is opening_error

    # 失敗の後に続けて始められる
    harness.open_error = None
    harness.recorder.start()
    assert len(harness.streams) == 1
    harness.finish()
    assert harness.restore_calls == [(VOLUME_BEFORE, FADE_SEC)]


def test_start_when_volume_control_failed(harness_factory: Callable[..., Harness]) -> None:
    """音量を下げられなくても録音は始める（正常系）。"""
    # 準備
    harness = harness_factory()
    harness.lower_error = VolumeControlError("音量を読めない")

    # 実行
    harness.recorder.start()
    harness.recorder.stop()
    harness.finish()

    # 検証
    assert len(harness.streams) == 1
    assert harness.restore_calls == []


def test_start_when_already_recording(harness_factory: Callable[..., Harness]) -> None:
    """録音中の開始は断る（異常系）。"""
    # 準備
    harness = harness_factory()
    harness.recorder.start()

    # 実行・検証
    with pytest.raises(RuntimeError):
        harness.recorder.start()
    harness.finish()
    assert sorted(harness.events) == ["lower_volume", "open_input"]


def test_start_when_keep_display_on(harness_factory: Callable[..., Harness]) -> None:
    """画面を暗くしない設定なら抑止してマイクを開く（正常系）。"""
    # 準備
    harness = harness_factory(keep_display_on=True)

    # 実行
    harness.recorder.start()
    harness.finish()

    # 検証
    assert sorted(harness.events) == ["inhibit_display", "lower_volume", "open_input"]


def test_start_when_keep_display_off(harness_factory: Callable[..., Harness]) -> None:
    """画面を暗くしない設定でなければ抑止に触れない（正常系）。"""
    # 準備
    harness = harness_factory(keep_display_on=False)

    # 実行
    harness.recorder.start()
    harness.recorder.stop()
    harness.finish()

    # 検証
    assert "inhibit_display" not in harness.events
    assert "release_display" not in harness.events


def test_start_when_inhibit_failed(
    harness_factory: Callable[..., Harness], caplog: pytest.LogCaptureFixture
) -> None:
    """抑止できなくても録音は始め、解除しない（正常系）。"""
    # 準備
    harness = harness_factory(keep_display_on=True)
    harness.inhibit_error = DisplayInhibitError("電源要求を作れない")

    # 実行
    harness.recorder.start()
    harness.recorder.stop()
    harness.finish()

    # 検証
    assert len(harness.streams) == 1
    assert "release_display" not in harness.events
    assert "画面の消灯を抑止できなかった" in caplog.text


def test_start_when_microphone_unavailable_with_display(
    harness_factory: Callable[..., Harness],
) -> None:
    """マイクを開けなければ抑止も解除する（異常系）。"""
    # 準備
    harness = harness_factory(keep_display_on=True)
    harness.open_error = OSError("マイクが無い")

    # 実行・検証
    with pytest.raises(MicrophoneUnavailableError):
        harness.recorder.start()
    harness.finish()
    assert harness.events.count("release_display") == 1


# === pause ===


def test_pause_when_not_recording(harness_factory: Callable[..., Harness]) -> None:
    """録音していなければ何もしない（正常系）。"""
    # 準備
    harness = harness_factory()

    # 実行
    harness.recorder.pause()

    # 検証（続く start が通る）
    harness.recorder.start()
    assert len(harness.streams) == 1


# === stop ===


def test_stop(harness_factory: Callable[..., Harness]) -> None:
    """貯めた音を返して音量を戻す（正常系）。"""
    # 準備
    harness = harness_factory()
    harness.recorder.start()
    harness.feed(1.0)

    # 実行
    recording = harness.recorder.stop()
    harness.finish()

    # 検証
    assert recording.duration_sec == pytest.approx(1.0)
    assert recording.sample_rate == SAMPLE_RATE
    assert recording.samples.dtype == np.int16
    assert recording.samples.size == SAMPLE_RATE
    assert harness.streams[0].stop_calls == 1
    assert harness.streams[0].close_calls == 1
    assert harness.restore_calls == [(VOLUME_BEFORE, FADE_SEC)]


def test_stop_when_paused_between(harness_factory: Callable[..., Harness]) -> None:
    """一時停止の間の音は貯めない（正常系）。"""
    # 準備
    harness = harness_factory()
    harness.recorder.start()
    harness.feed(1.0)
    harness.recorder.pause()
    harness.feed(1.0)
    harness.recorder.resume()
    harness.feed(1.0)

    # 実行
    recording = harness.recorder.stop()

    # 検証
    assert recording.duration_sec == pytest.approx(2.0)


def test_stop_when_no_frames(harness_factory: Callable[..., Harness]) -> None:
    """音が届く前に止めたら長さ 0 の音を返す（正常系）。"""
    # 準備
    harness = harness_factory()
    harness.recorder.start()

    # 実行
    recording = harness.recorder.stop()

    # 検証
    assert recording.duration_sec == 0.0
    assert recording.samples.size == 0


def test_stop_when_restore_failed(harness_factory: Callable[..., Harness]) -> None:
    """音量を戻せなくても録音は返す（正常系）。"""
    # 準備
    harness = harness_factory()
    harness.recorder.start()
    harness.feed(1.0)
    harness.restore_error = VolumeControlError("音量を戻せない")

    # 実行
    recording = harness.recorder.stop()

    # 検証
    assert recording.duration_sec == pytest.approx(1.0)


def test_stop_when_display_inhibited(harness_factory: Callable[..., Harness]) -> None:
    """抑止の解除は 1 回だけで、一時停止の間は解除しない（正常系）。"""
    # 準備
    harness = harness_factory(keep_display_on=True)
    harness.recorder.start()
    harness.recorder.pause()
    paused_release_count = harness.events.count("release_display")
    harness.recorder.resume()

    # 実行
    harness.recorder.stop()
    harness.recorder.discard()
    harness.finish()

    # 検証
    assert paused_release_count == 0
    assert harness.events.count("release_display") == 1


def test_stop_when_release_failed(
    harness_factory: Callable[..., Harness], caplog: pytest.LogCaptureFixture
) -> None:
    """抑止を解除できなくても録音は返す（正常系）。"""
    # 準備
    harness = harness_factory(keep_display_on=True)
    harness.recorder.start()
    harness.feed(1.0)
    harness.release_error = DisplayInhibitError("抑止を解けない")

    # 実行
    recording = harness.recorder.stop()
    harness.finish()

    # 検証
    assert recording.duration_sec == pytest.approx(1.0)
    assert "画面の消灯の抑止を解除できなかった" in caplog.text


def test_stop_when_not_recording(harness_factory: Callable[..., Harness]) -> None:
    """録音していなければ断る（異常系）。"""
    # 準備
    harness = harness_factory()

    # 実行・検証
    with pytest.raises(RuntimeError):
        harness.recorder.stop()


# === discard ===


def test_discard(harness_factory: Callable[..., Harness]) -> None:
    """音を捨てて音量を戻す（正常系）。"""
    # 準備
    harness = harness_factory()
    harness.recorder.start()
    harness.feed(1.0)

    # 実行
    harness.recorder.discard()
    harness.recorder.start()
    recording = harness.recorder.stop()
    harness.finish()

    # 検証
    assert harness.restore_calls[0] == (VOLUME_BEFORE, FADE_SEC)
    assert recording.duration_sec == 0.0


def test_discard_when_not_recording(harness_factory: Callable[..., Harness]) -> None:
    """録音していなければ何もしない（正常系）。"""
    # 準備
    harness = harness_factory()

    # 実行
    harness.recorder.discard()
    harness.finish()

    # 検証
    assert harness.restore_calls == []


def test_discard_when_continuous(harness_factory: Callable[..., Harness]) -> None:
    """連続録音を捨てると残りの音を区間にしない（正常系）。"""
    # 準備
    harness = harness_factory()
    harness.detector_factory = lambda: ScriptedDetector([], tail=0.9)
    sink = SegmentSink()
    harness.recorder.start_continuous(sink, MagicMock(), min_silence_sec=MIN_SILENCE_SEC)
    harness.feed(1.0)

    # 実行
    harness.recorder.discard()

    # 検証
    assert sink.segments == []
    assert segmenter_threads_gone()
    harness.recorder.start()
    assert len(harness.streams) == 2
    harness.finish()
    assert harness.restore_calls == [(VOLUME_BEFORE, FADE_SEC)]


# === level ===


def test_level(harness_factory: Callable[..., Harness]) -> None:
    """直近の音の大きさを返す（正常系）。"""
    # 準備
    harness = harness_factory()
    harness.recorder.start()
    harness.feed_square(16384)

    # 実行
    level = harness.recorder.level()

    # 検証
    assert level == pytest.approx(0.5, abs=0.01)


def test_level_when_paused(harness_factory: Callable[..., Harness]) -> None:
    """一時停止中は 0（正常系）。"""
    # 準備
    harness = harness_factory()
    harness.recorder.start()
    harness.feed_square(16384)
    harness.recorder.pause()

    # 実行
    level = harness.recorder.level()

    # 検証
    assert level == 0.0


# === start_continuous ===


def test_start_continuous(harness_factory: Callable[..., Harness]) -> None:
    """届いた音が区切りへ流れ、区間が on_segment へ渡る（正常系）。"""
    # 準備: 最初の 1 秒だけ話し声と判定し、その後は無音と判定する
    harness = harness_factory()
    harness.detector_factory = lambda: ScriptedDetector([(0.9, windows(1.0))])
    sink = SegmentSink()

    # 実行
    harness.recorder.start_continuous(sink, MagicMock(), min_silence_sec=MIN_SILENCE_SEC)
    harness.feed(2.0)
    arrived = sink.arrived.wait(timeout=WAIT_SEC)
    harness.finish()

    # 検証
    assert arrived
    assert sink.reasons() == ["silence"]
    assert harness.lower_calls == [(0.5, FADE_SEC)]
    assert harness.streams[0].stop_calls == 0
    assert harness.streams[0].close_calls == 0


def test_start_continuous_when_microphone_unavailable(
    harness_factory: Callable[..., Harness],
) -> None:
    """マイクを開けなければ区切りのスレッドを止めて音量を戻す（異常系）。"""
    # 準備
    harness = harness_factory()
    harness.open_error = OSError("マイクが無い")
    sink = SegmentSink()

    # 実行・検証
    with pytest.raises(MicrophoneUnavailableError, match="マイク"):
        harness.recorder.start_continuous(sink, MagicMock(), min_silence_sec=MIN_SILENCE_SEC)
    harness.finish()
    assert harness.restore_calls == [(VOLUME_BEFORE, FADE_SEC)]
    assert sink.segments == []
    assert segmenter_threads_gone()


def test_start_continuous_when_segmenter_failed(harness_factory: Callable[..., Harness]) -> None:
    """区切りに失敗したら入力を閉じて音量を戻し、on_failed に知らせる（異常系）。"""
    # 準備: 3 窓目の判定で例外を送出する
    harness = harness_factory()
    harness.detector_factory = lambda: ScriptedDetector(
        [], fail_on_call=3, error=RuntimeError("VAD が落ちた")
    )
    failures = FailureSink()
    harness.recorder.start_continuous(MagicMock(), failures, min_silence_sec=MIN_SILENCE_SEC)

    # 実行
    harness.feed(1.0)
    notified = failures.arrived.wait(timeout=WAIT_SEC)
    harness.feed(1.0)

    # 検証
    assert notified
    assert len(failures.reasons) == 1
    assert "VAD が落ちた" in failures.reasons[0]
    assert harness.streams[0].stop_calls == 1
    assert harness.streams[0].close_calls == 1
    assert queued_blocks(harness.recorder) == 0
    harness.recorder.start()
    assert len(harness.streams) == 2
    harness.finish()
    assert harness.restore_calls == [(VOLUME_BEFORE, FADE_SEC)]


# === stop_continuous ===


def test_stop_continuous(harness_factory: Callable[..., Harness]) -> None:
    """話し声の途中で止めると、残りを最後の区間として渡してから戻る（正常系）。"""
    # 準備: 常に話し声と判定する
    harness = harness_factory()
    harness.detector_factory = lambda: ScriptedDetector([], tail=0.9)
    sink = SegmentSink()
    harness.recorder.start_continuous(sink, MagicMock(), min_silence_sec=MIN_SILENCE_SEC)
    harness.feed(1.0)

    # 実行
    harness.recorder.stop_continuous()

    # 検証
    assert sink.reasons() == ["flush"]
    assert harness.streams[0].stop_calls == 1
    assert harness.streams[0].close_calls == 1
    harness.recorder.start()
    assert len(harness.streams) == 2
    harness.finish()
    assert harness.restore_calls == [(VOLUME_BEFORE, FADE_SEC)]


def test_stop_continuous_when_no_speech(harness_factory: Callable[..., Harness]) -> None:
    """話し声が無ければ区間を渡さない（正常系）。"""
    # 準備: 常に無音と判定する
    harness = harness_factory()
    harness.detector_factory = lambda: ScriptedDetector([], tail=0.0)
    sink = SegmentSink()
    harness.recorder.start_continuous(sink, MagicMock(), min_silence_sec=MIN_SILENCE_SEC)
    harness.feed(2.0)

    # 実行
    harness.recorder.stop_continuous()

    # 検証
    assert sink.segments == []


def test_stop_continuous_when_not_recording(harness_factory: Callable[..., Harness]) -> None:
    """連続録音していなければ断る（異常系）。"""
    # 準備: 連続でない録音を始める
    harness = harness_factory()
    harness.recorder.start()

    # 実行・検証
    with pytest.raises(RuntimeError, match="連続録音"):
        harness.recorder.stop_continuous()


# === restore_volume・lower_volume・clear（取り消しの猶予） ===


def test_restore_volume_keeps_input(harness_factory: Callable[..., Harness]) -> None:
    """入力を閉じずに音量だけを戻す（正常系）。"""
    # 準備
    harness = harness_factory()
    harness.recorder.start()

    # 実行
    harness.recorder.restore_volume()
    harness.finish()

    # 検証
    assert harness.restore_calls == [(VOLUME_BEFORE, FADE_SEC)]
    assert harness.streams[-1].stop_calls == 0
    assert harness.streams[-1].close_calls == 0


def test_lower_volume_after_restore(harness_factory: Callable[..., Harness]) -> None:
    """戻した音量を下げ直す（正常系）。"""
    # 準備
    harness = harness_factory()
    harness.recorder.start()
    harness.recorder.restore_volume()

    # 実行
    harness.recorder.lower_volume()
    harness.finish()

    # 検証
    assert len(harness.lower_calls) == 2
    assert len(harness.streams) == 1


def test_clear_drops_frames(harness_factory: Callable[..., Harness]) -> None:
    """それまでの音を捨て、その後の音だけを残す（正常系）。"""
    # 準備
    harness = harness_factory()
    harness.recorder.start()
    harness.feed(1.0)

    # 実行
    harness.recorder.clear()
    harness.feed(0.5)
    recording = harness.recorder.stop()

    # 検証
    assert recording.duration_sec == 0.5


def test_lower_volume_order(harness_factory: Callable[..., Harness]) -> None:
    """音量の操作は、呼び出した順に実行する（正常系）。"""
    # 準備
    harness = harness_factory()

    # 実行
    harness.recorder.start()
    harness.recorder.restore_volume()
    harness.recorder.lower_volume()
    harness.recorder.stop()
    harness.finish()

    # 検証
    volume_events = [event for event in harness.events if event.endswith("_volume")]
    assert volume_events == ["lower_volume", "restore_volume", "lower_volume", "restore_volume"]
    assert harness.restore_calls == [(VOLUME_BEFORE, FADE_SEC), (VOLUME_BEFORE, FADE_SEC)]


# === 音量と画面の消灯の操作を待たないこと ===


def test_start_when_volume_blocked(harness_factory: Callable[..., Harness]) -> None:
    """音量の操作が終わらなくても、待たずに始める（正常系）。"""
    # 準備: 音量と画面の消灯の操作が、合図まで戻らない
    harness = harness_factory(keep_display_on=True)
    harness.unblocked.clear()

    # 実行
    started = time.monotonic()
    harness.recorder.start()
    elapsed_sec = time.monotonic() - started

    # 検証
    assert elapsed_sec < 1.0
    assert harness.events == ["open_input"]


def test_stop_when_release_blocked(harness_factory: Callable[..., Harness]) -> None:
    """音量の戻しと抑止の解除が終わらなくても、待たずに録音を返却する（正常系）。"""
    # 準備: 録音を始めた後の操作が、合図まで戻らない
    harness = harness_factory(keep_display_on=True)
    harness.unblocked.clear()
    harness.recorder.start()
    harness.feed(1.0)

    # 実行
    started = time.monotonic()
    recording = harness.recorder.stop()
    elapsed_sec = time.monotonic() - started
    harness.unblocked.set()
    harness.finish()

    # 検証
    assert elapsed_sec < 1.0
    assert recording.duration_sec == pytest.approx(1.0)
    assert harness.events.count("restore_volume") == 1
    assert harness.events.count("release_display") == 1


def test_stop_continuous_when_segmenter_hangs(
    harness_factory: Callable[..., Harness], caplog: pytest.LogCaptureFixture
) -> None:
    """区切りが終わらなくても、上限で戻る（正常系）。"""
    # 準備: 話し声の判定が、合図まで戻らない
    caplog.set_level(logging.WARNING)
    release = threading.Event()

    def _hang(_window: np.ndarray) -> float:
        """合図まで戻らない話し声の判定。"""
        release.wait(TASK_TIMEOUT_SEC)
        return 0.0

    harness = harness_factory(segment_stop_sec=0.1)
    harness.detector_factory = lambda: _hang
    harness.recorder.start_continuous(MagicMock(), MagicMock(), min_silence_sec=MIN_SILENCE_SEC)
    harness.feed(1.0)

    # 実行
    started = time.monotonic()
    harness.recorder.stop_continuous()
    elapsed_sec = time.monotonic() - started
    harness.recorder.start()
    release.set()

    # 検証
    assert elapsed_sec < 1.0
    assert "0.1 秒" in caplog.text
    assert TEST_TIMEOUT_KEY in caplog.text
    assert len(harness.streams) == 2


def test_stop_continuous_when_hung_segmenter_resumes(
    harness_factory: Callable[..., Harness],
) -> None:
    """手放した区切りが後から動き出しても、前の録音の区間を渡さない（正常系）。"""
    # 準備: 1 回目の録音の判定は、合図まで戻らず、その後は話し声と判定する
    release = threading.Event()
    hung_threads: list[threading.Thread] = []

    def _hang(_window: np.ndarray) -> float:
        """合図まで戻らず、その後は話し声と判定する。"""
        hung_threads.append(threading.current_thread())
        release.wait(TASK_TIMEOUT_SEC)
        return 0.9

    harness = harness_factory(segment_stop_sec=0.1)
    harness.detector_factory = lambda: _hang
    old_sink = SegmentSink()
    harness.recorder.start_continuous(old_sink, MagicMock(), min_silence_sec=MIN_SILENCE_SEC)
    harness.feed(1.0)
    harness.recorder.stop_continuous()
    harness.detector_factory = lambda: ScriptedDetector([(0.9, windows(1.0))])
    new_sink = SegmentSink()
    harness.recorder.start_continuous(new_sink, MagicMock(), min_silence_sec=MIN_SILENCE_SEC)

    # 実行: 次の録音の開始後に、手放したスレッドを動かす
    release.set()
    hung_threads[0].join(WAIT_SEC)
    harness.feed(2.0)
    arrived = new_sink.arrived.wait(timeout=WAIT_SEC)

    # 検証
    assert not hung_threads[0].is_alive()
    assert old_sink.segments == []
    assert arrived
    assert new_sink.reasons() == ["silence"]


def test_stop_continuous_when_hung_segmenter_fails(
    harness_factory: Callable[..., Harness],
) -> None:
    """手放した区切りが後から失敗しても、次の録音を止めない（正常系）。"""
    # 準備: 1 回目の録音の判定は、合図まで戻らず、その後に例外を送出する
    release = threading.Event()
    hung_threads: list[threading.Thread] = []

    def _hang(_window: np.ndarray) -> float:
        """合図まで戻らず、その後に例外を送出する。"""
        hung_threads.append(threading.current_thread())
        release.wait(TASK_TIMEOUT_SEC)
        msg = "VAD が落ちた"
        raise RuntimeError(msg)

    harness = harness_factory(segment_stop_sec=0.1)
    harness.detector_factory = lambda: _hang
    failures = FailureSink()
    harness.recorder.start_continuous(MagicMock(), failures, min_silence_sec=MIN_SILENCE_SEC)
    harness.feed(1.0)
    harness.recorder.stop_continuous()
    harness.detector_factory = lambda: ScriptedDetector([(0.9, windows(1.0))])
    new_sink = SegmentSink()
    harness.recorder.start_continuous(new_sink, MagicMock(), min_silence_sec=MIN_SILENCE_SEC)

    # 実行: 次の録音の開始後に、手放したスレッドを失敗させる
    release.set()
    hung_threads[0].join(WAIT_SEC)
    harness.feed(2.0)
    arrived = new_sink.arrived.wait(timeout=WAIT_SEC)

    # 検証
    assert not hung_threads[0].is_alive()
    assert failures.reasons == []
    assert harness.streams[1].stop_calls == 0
    assert harness.streams[1].close_calls == 0
    assert arrived
    assert new_sink.reasons() == ["silence"]


# === close ===


def test_close(harness_factory: Callable[..., Harness]) -> None:
    """積んだ操作の終わりを待つ（正常系）。"""
    # 準備
    harness = harness_factory(keep_display_on=True)
    harness.restore_delay_sec = 0.1
    harness.recorder.start()
    harness.recorder.discard()

    # 実行
    harness.finish()

    # 検証
    assert harness.events.count("restore_volume") == 1
    assert harness.events.count("release_display") == 1


def test_close_when_blocked(
    harness_factory: Callable[..., Harness], caplog: pytest.LogCaptureFixture
) -> None:
    """終わらない操作を上限で手放す（正常系）。"""
    # 準備: 音量と画面の消灯の操作が、合図まで戻らない
    caplog.set_level(logging.WARNING)
    harness = harness_factory()
    harness.unblocked.clear()
    harness.recorder.start()
    harness.recorder.discard()

    # 実行
    started = time.monotonic()
    harness.finish(0.1)
    elapsed_sec = time.monotonic() - started

    # 検証
    assert elapsed_sec < 2.0
    assert "0.1 秒" in caplog.text
    assert TEST_TIMEOUT_KEY in caplog.text
