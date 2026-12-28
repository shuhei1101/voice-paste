"""integrations/whisper/client.py（WhisperWorkerClient の start・transcribe・stop）の単体テスト。

子プロセス（subprocess.Popen）は、標準入出力の JSON Lines で応答する偽物に差し替える。
"""

from __future__ import annotations

import importlib.util
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import pytest

from tests.support.json_values import at, table
from tests.support.timeouts import TEST_TIMEOUT_KEY, make_limit
from tests.unit.voice_paste.integrations.worker_fakes import (
    BackgroundCall,
    FakePopen,
    FakeProcess,
    wait_until_received,
)
from tests.unit.voice_paste.settings_helpers import field_as
from voice_paste.integrations.whisper.settings import LocalWhisperSettings

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from pydantic import JsonValue

    from voice_paste.integrations.whisper.client import WhisperWorkerClient

BASE_ENVIRON: Mapping[str, str] = {"PATH": "base"}
"""窓口へ引き渡す、子プロセスの環境の元にする環境変数の既定。"""

PASSED_ENV_KEY = "VOICE_PASTE_TEST_PASSED"
"""引き渡した環境変数が子プロセスの環境に残ることを確かめるキー。"""

PASSED_ENV_VALUE = "passed"
"""PASSED_ENV_KEY の値。"""

READY_TIMEOUT_SEC = 0.1
STOP_TIMEOUT_SEC = 0.1
FIRST_READY_TIMEOUT_SEC = 10.0
OUTPUT_IDLE_TIMEOUT_SEC = 10.0
FIRST_READY_KEY = "test.timeouts.first_ready_sec"
READY_KEY = "test.timeouts.ready_sec"
OUTPUT_IDLE_KEY = "test.timeouts.output_idle_sec"
PROGRESS_INTERVAL_SEC = 0.2
SLOW_READY_DELAY_SEC = 0.3
AUDIO_PATH = Path("recording.wav")

# === 子プロセスの台本 ===


def ready_worker(process: FakeProcess, message: dict[str, JsonValue]) -> None:
    """config に ready、transcribe に進みと結果を返す、正常なワーカー。"""
    if message["type"] == "config":
        process.reply("ready")
    elif message["type"] == "transcribe":
        process.reply("progress", end=1.0, duration=2.0)
        process.reply(
            "result",
            segments=[{"text": "今日は", "start": 0.0}, {"text": "晴れ", "start": 1.2}],
        )


def crash_on_transcribe_worker(process: FakeProcess, message: dict[str, JsonValue]) -> None:
    """ready は返すが、transcribe の応答の途中で終わる（落ちる）ワーカー。"""
    if message["type"] == "config":
        process.reply("ready")
    elif message["type"] == "transcribe":
        process.reply("progress", end=0.5, duration=2.0)
        process.finish(1)


def error_on_transcribe_worker(process: FakeProcess, message: dict[str, JsonValue]) -> None:
    """ready は返すが、transcribe に error を返して動き続けるワーカー。"""
    if message["type"] == "config":
        process.reply("ready")
    elif message["type"] == "transcribe":
        process.reply("error", message="起こせない")


def model_load_failed_worker(process: FakeProcess, message: dict[str, JsonValue]) -> None:
    """config に ready ではなく error を返して終わるワーカー。"""
    if message["type"] == "config":
        process.reply("error", message="モデルを読めない")
        process.finish(1)


def silent_worker(process: FakeProcess, message: dict[str, JsonValue]) -> None:
    """何も返さないワーカー。"""


def silent_on_transcribe_worker(process: FakeProcess, message: dict[str, JsonValue]) -> None:
    """ready は返すが、transcribe には何も返さず固まるワーカー。"""
    if message["type"] == "config":
        process.reply("ready")


def slow_ready_worker(process: FakeProcess, message: dict[str, JsonValue]) -> None:
    """config から少し遅れて ready を返すワーカー。"""
    if message["type"] == "config":
        threading.Timer(SLOW_READY_DELAY_SEC, process.reply, args=["ready"]).start()


def slow_progress_worker(process: FakeProcess, message: dict[str, JsonValue]) -> None:
    """ready を返し、transcribe には間を空けて progress を 5 回返してから result を返すワーカー。"""
    if message["type"] == "config":
        process.reply("ready")
    elif message["type"] == "transcribe":

        def _reply() -> None:
            """間を空けて進みを返し、最後に結果を返す。"""
            for index in range(5):
                time.sleep(PROGRESS_INTERVAL_SEC)
                process.reply("progress", end=float(index), duration=5.0)
            process.reply("result", segments=[{"text": "晴れ", "start": 0.0}])

        threading.Thread(target=_reply, daemon=True).start()


# === 共通の準備 ===


@pytest.fixture
def local_whisper_settings() -> LocalWhisperSettings:
    """既定と違う値の、ローカルの Whisper の設定を返す。"""
    from tests.unit.voice_paste.settings_helpers import make_test_settings

    overrides: dict[str, JsonValue] = {
        "language": "en",
        "beam_size": 3,
        "best_of": 2,
        "temperature": 0.2,
        "vad_filter": False,
        "vad_threshold": 0.4,
        "vad_min_speech_ms": 300,
        "vad_min_silence_ms": 1500,
        "condition_on_previous_text": True,
        "no_speech_threshold": 0.7,
    }
    settings = make_test_settings({"transcription": {"local_whisper": overrides}})
    return field_as(settings.transcription, "local_whisper", LocalWhisperSettings)


@pytest.fixture
def make_client(
    tmp_path: Path, local_whisper_settings: LocalWhisperSettings
) -> Callable[..., WhisperWorkerClient]:
    """WhisperWorkerClient を作る関数を返す（立て直しの上限・終わりを待つ時間は短くする）。"""

    def _make_client(
        *,
        first_ready_timeout_sec: float = FIRST_READY_TIMEOUT_SEC,
        ready_timeout_sec: float = READY_TIMEOUT_SEC,
        output_idle_timeout_sec: float = OUTPUT_IDLE_TIMEOUT_SEC,
        stop_timeout_sec: float = STOP_TIMEOUT_SEC,
        environ: Mapping[str, str] = BASE_ENVIRON,
    ) -> WhisperWorkerClient:
        """既定の引数に、渡した待つ時間と環境変数を重ねて WhisperWorkerClient を作る。"""
        from voice_paste.integrations.whisper.client import WhisperWorkerClient

        return WhisperWorkerClient(
            settings=local_whisper_settings,
            first_ready_timeout=make_limit(first_ready_timeout_sec, FIRST_READY_KEY),
            ready_timeout=make_limit(ready_timeout_sec, READY_KEY),
            output_idle_timeout=make_limit(output_idle_timeout_sec, OUTPUT_IDLE_KEY),
            stop_timeout=make_limit(stop_timeout_sec),
            log_dir=tmp_path / "log",
            environ=environ,
        )

    return _make_client


@pytest.fixture
def install_popen(monkeypatch: pytest.MonkeyPatch) -> Callable[..., FakePopen]:
    """subprocess.Popen を、渡した子プロセスを順に返す偽物に差し替える関数を返す。"""

    def _install(*processes: FakeProcess) -> FakePopen:
        """差し替えて、起動の記録を持つ偽物を返す。"""
        fake_popen = FakePopen(*processes)
        monkeypatch.setattr(subprocess, "Popen", fake_popen)
        return fake_popen

    return _install


# === start ===


def test_start(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    make_client: Callable[..., WhisperWorkerClient],
    install_popen: Callable[..., FakePopen],
) -> None:
    """config を送信し ready を受けて立ち上がる（正常系）。"""
    # 準備（venv に cublas・cudnn の bin だけがある）
    cublas_bin = tmp_path / "Lib" / "site-packages" / "nvidia" / "cublas" / "bin"
    cudnn_bin = tmp_path / "Lib" / "site-packages" / "nvidia" / "cudnn" / "bin"
    nvrtc_bin = tmp_path / "Lib" / "site-packages" / "nvidia" / "cuda_nvrtc" / "bin"
    cublas_bin.mkdir(parents=True)
    cudnn_bin.mkdir(parents=True)
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    process = FakeProcess(ready_worker)
    fake_popen = install_popen(process)
    client = make_client(environ={"PATH": "base", PASSED_ENV_KEY: PASSED_ENV_VALUE})

    # 実行
    client.start()

    # 検証
    assert process.received[0]["type"] == "config"
    environment = cast("dict[str, str]", fake_popen.calls[0][1]["env"])
    path_entries = environment["PATH"].split(os.pathsep)
    assert set(path_entries[:2]) == {str(cublas_bin), str(cudnn_bin)}
    assert path_entries[-1] == "base"
    assert str(nvrtc_bin) not in path_entries
    assert environment[PASSED_ENV_KEY] == PASSED_ENV_VALUE


def test_start_when_model_load_failed(
    make_client: Callable[..., WhisperWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """ready の代わりに error が届いたら EngineError にする（異常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備
    install_popen(FakeProcess(model_load_failed_worker))
    client = make_client()

    # 実行・検証
    with pytest.raises(EngineError, match="モデルを読めない"):
        client.start()


def test_start_when_ready_timeout(
    make_client: Callable[..., WhisperWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """立て直しで ready を待ちきれなければ子プロセスを止めて EngineError にする（異常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備
    process = FakeProcess(silent_worker)
    install_popen(process)
    client = make_client()

    # 実行・検証
    with pytest.raises(EngineError, match=r"0\.1 秒") as exc_info:
        client.start(ready_timeout=make_limit(READY_TIMEOUT_SEC, READY_KEY))
    assert READY_KEY in str(exc_info.value)
    assert process.was_stopped


def test_start_when_first_ready_is_slow(
    make_client: Callable[..., WhisperWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """起動時の 1 回目は、立て直しの上限を過ぎても ready を待つ（正常系）。"""
    # 準備（ready は _ready_timeout より遅れて届く）
    process = FakeProcess(slow_ready_worker)
    install_popen(process)
    client = make_client(ready_timeout_sec=READY_TIMEOUT_SEC)

    # 実行
    client.start()

    # 検証
    assert not process.was_stopped


def test_start_when_first_ready_timeout(
    make_client: Callable[..., WhisperWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """起動時の 1 回目も、上限を過ぎたら止める（異常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備
    process = FakeProcess(silent_worker)
    install_popen(process)
    client = make_client(first_ready_timeout_sec=0.1)

    # 実行・検証
    with pytest.raises(EngineError, match=FIRST_READY_KEY):
        client.start()
    assert process.was_stopped


def test_start_when_stopped(
    make_client: Callable[..., WhisperWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """stop の後の start は子プロセスを起動しない（異常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備（子プロセスを起動する前に止める）
    fake_popen = install_popen(FakeProcess(ready_worker))
    client = make_client()
    client.stop()

    # 実行・検証
    with pytest.raises(EngineError):
        client.start()
    assert fake_popen.calls == []


def test_start_when_stopped_during_launch(
    monkeypatch: pytest.MonkeyPatch, make_client: Callable[..., WhisperWorkerClient]
) -> None:
    """起動の間に stop が呼ばれたら、起動した子プロセスを止める（異常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備（subprocess.Popen の差し替えは、子プロセスを返す前に stop を呼ぶ）
    process = FakeProcess(ready_worker)
    client = make_client()

    def _popen_with_stop(*_args: object, **_kwargs: object) -> FakeProcess:
        """stop を呼んでから、起動した子プロセスを返す。"""
        client.stop()
        return process

    monkeypatch.setattr(subprocess, "Popen", _popen_with_stop)

    # 実行・検証
    with pytest.raises(EngineError):
        client.start()
    assert process.stdin.closed


# === transcribe ===


def test_transcribe_when_worker_crashed_once(
    make_client: Callable[..., WhisperWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """1 回落ちてもやり直しで結果を得る（正常系）。"""
    from voice_paste.shared.types import TranscriptLine

    # 準備
    fake_popen = install_popen(FakeProcess(crash_on_transcribe_worker), FakeProcess(ready_worker))
    client = make_client()
    client.start()

    # 実行
    segments = client.transcribe(AUDIO_PATH)

    # 検証
    assert segments == [
        TranscriptLine(text="今日は", start_sec=0.0),
        TranscriptLine(text="晴れ", start_sec=1.2),
    ]
    assert len(fake_popen.calls) == 2


def test_transcribe_when_retry_crashed(
    make_client: Callable[..., WhisperWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """やり直しも落ちたら EngineError にし、次に備えて起動し直す（異常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備（3 つ目は次の録音に備えて起動し直したワーカー）
    fake_popen = install_popen(
        FakeProcess(crash_on_transcribe_worker),
        FakeProcess(crash_on_transcribe_worker),
        FakeProcess(ready_worker),
    )
    client = make_client()
    client.start()

    # 実行・検証
    with pytest.raises(EngineError):
        client.transcribe(AUDIO_PATH)
    assert len(fake_popen.calls) == 3


def test_transcribe(
    local_whisper_settings: LocalWhisperSettings,
    make_client: Callable[..., WhisperWorkerClient],
    install_popen: Callable[..., FakePopen],
) -> None:
    """進みを知らせ、区間ごとの文字を返す（正常系）。"""
    from voice_paste.shared.types import TranscriptLine

    # 準備
    process = FakeProcess(ready_worker)
    install_popen(process)
    client = make_client()
    client.start()
    progress_calls: list[tuple[float, float]] = []

    # 実行
    segments = client.transcribe(
        AUDIO_PATH, on_progress=lambda end, duration: progress_calls.append((end, duration))
    )

    # 検証
    assert segments == [
        TranscriptLine(text="今日は", start_sec=0.0),
        TranscriptLine(text="晴れ", start_sec=1.2),
    ]
    assert progress_calls == [(1.0, 2.0)]
    assert process.received[-1] == {
        "type": "transcribe",
        "payload": {
            "audio_path": str(AUDIO_PATH),
            "language": "en",
            "beam_size": 3,
            "best_of": 2,
            "temperature": 0.2,
            "vad_filter": False,
            "vad_threshold": 0.4,
            "vad_min_speech_ms": 300,
            "vad_min_silence_ms": 1500,
            "condition_on_previous_text": True,
            "no_speech_threshold": 0.7,
        },
    }


def test_transcribe_when_hint(
    make_client: Callable[..., WhisperWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """手がかりを hotwords に載せて送信する（正常系）。"""
    from voice_paste.shared.types import TranscriptLine

    # 準備
    process = FakeProcess(ready_worker)
    install_popen(process)
    client = make_client()
    client.start()

    # 実行
    segments = client.transcribe(AUDIO_PATH, hint="voice-paste、Whisper")

    # 検証
    assert segments == [
        TranscriptLine(text="今日は", start_sec=0.0),
        TranscriptLine(text="晴れ", start_sec=1.2),
    ]
    assert at(process.received[-1], "payload", "hotwords") == "voice-paste、Whisper"


def test_transcribe_when_no_hint(
    make_client: Callable[..., WhisperWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """手がかりが無ければ hotwords を載せない（正常系）。"""
    # 準備
    process = FakeProcess(ready_worker)
    install_popen(process)
    client = make_client()
    client.start()

    # 実行
    client.transcribe(AUDIO_PATH)

    # 検証
    assert "hotwords" not in table(process.received[-1], "payload")


def test_transcribe_when_worker_error(
    make_client: Callable[..., WhisperWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """ワーカーが error を返したら起動し直さずに EngineError にする（異常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備
    fake_popen = install_popen(FakeProcess(error_on_transcribe_worker))
    client = make_client()
    client.start()

    # 実行・検証
    with pytest.raises(EngineError, match="起こせない"):
        client.transcribe(AUDIO_PATH)
    assert len(fake_popen.calls) == 1


def test_transcribe_when_restart_ready_timeout(
    make_client: Callable[..., WhisperWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """立て直しで ready を待ちきれなければ _ready_timeout の後に EngineError にする（異常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備（2 つ目の子プロセスは立て直しで ready を返さない）
    restarted = FakeProcess(silent_worker)
    install_popen(FakeProcess(crash_on_transcribe_worker), restarted)
    client = make_client(ready_timeout_sec=READY_TIMEOUT_SEC)
    client.start()

    # 実行
    started = time.monotonic()
    call = BackgroundCall(lambda: client.transcribe(AUDIO_PATH))

    # 検証（上限なく待ち続ける実装では、待ちが終わらない）
    assert call.finished_within(1.0)
    assert time.monotonic() - started < 1.0
    assert isinstance(call.error, EngineError)
    assert restarted.was_stopped


def test_transcribe_when_output_idle(
    make_client: Callable[..., WhisperWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """出力が途絶えたら、止めて起動し直し、再送しない（異常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備（1 つ目の子プロセスは transcribe に何も返さない）
    hung = FakeProcess(silent_on_transcribe_worker)
    restarted = FakeProcess(ready_worker)
    fake_popen = install_popen(hung, restarted)
    client = make_client(output_idle_timeout_sec=0.1)
    client.start()

    # 実行
    call = BackgroundCall(lambda: client.transcribe(AUDIO_PATH))

    # 検証
    assert call.finished_within(2.0)
    assert isinstance(call.error, EngineError)
    assert "0.1 秒" in str(call.error)
    assert OUTPUT_IDLE_KEY in str(call.error)
    assert hung.was_stopped
    assert len(fake_popen.calls) == 2
    assert [message["type"] for message in restarted.received] == ["config"]


def test_transcribe_when_hung_worker_ignores_terminate(
    make_client: Callable[..., WhisperWorkerClient],
    install_popen: Callable[..., FakePopen],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """応答しない子プロセスが terminate でも終わらなければ、上限をログに書いて kill する（異常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備（1 つ目の子プロセスは transcribe に何も返さず、terminate しても終わらない）
    caplog.set_level(logging.WARNING)
    hung = FakeProcess(silent_on_transcribe_worker, terminate_ends=False)
    install_popen(hung, FakeProcess(ready_worker))
    client = make_client(output_idle_timeout_sec=0.1, stop_timeout_sec=0.2)
    client.start()

    # 実行
    call = BackgroundCall(lambda: client.transcribe(AUDIO_PATH))

    # 検証
    assert call.finished_within(2.0)
    assert isinstance(call.error, EngineError)
    assert hung.signals == ["terminate", "kill"]
    assert "0.2 秒" in caplog.text
    assert TEST_TIMEOUT_KEY in caplog.text


def test_transcribe_when_progress_continues(
    make_client: Callable[..., WhisperWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """出力が続く間は、合計の時間が無出力の時間を超えても待つ（正常系）。"""
    from voice_paste.shared.types import TranscriptLine

    # 準備
    process = FakeProcess(slow_progress_worker)
    install_popen(process)
    client = make_client(output_idle_timeout_sec=0.5)
    client.start()

    # 実行
    segments = client.transcribe(AUDIO_PATH)

    # 検証
    assert segments == [TranscriptLine(text="晴れ", start_sec=0.0)]
    assert not process.was_stopped


# === stop ===


def test_stop_when_worker_hangs(
    make_client: Callable[..., WhisperWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """標準入力を閉じても終わらなければ止める（正常系）。"""
    # 準備
    process = FakeProcess(ready_worker, hangs_on_close=True)
    install_popen(process)
    client = make_client()
    client.start()

    # 実行
    client.stop()

    # 検証
    assert process.stdin.closed
    assert "terminate" in process.signals


def test_stop_when_terminate_hangs(
    make_client: Callable[..., WhisperWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """terminate しても終わらなければ kill する（正常系）。"""
    # 準備
    process = FakeProcess(ready_worker, hangs_on_close=True, terminate_ends=False)
    install_popen(process)
    client = make_client(stop_timeout_sec=0.1)
    client.start()

    # 実行
    client.stop()

    # 検証
    assert process.signals == ["terminate", "kill"]
    assert process.wait_timeouts[:2] == [0.1, 0.1]


def test_stop_when_transcribing(
    make_client: Callable[..., WhisperWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """文字起こしの最中に止めても _stop_timeout で止まり、立て直さない（正常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備（子プロセスは transcribe に何も返さず、標準入力を閉じても終わらない）
    process = FakeProcess(silent_on_transcribe_worker, hangs_on_close=True)
    fake_popen = install_popen(process)
    client = make_client(stop_timeout_sec=STOP_TIMEOUT_SEC)
    client.start()
    transcription = BackgroundCall(lambda: client.transcribe(AUDIO_PATH))
    wait_until_received(process, "transcribe")

    # 実行（別のスレッドから止める）
    stopping = BackgroundCall(client.stop)

    # 検証（文字起こしの終わりを待つ実装では、stop が戻らない）
    assert stopping.finished_within(1.0)
    assert "terminate" in process.signals
    assert transcription.finished_within(1.0)
    assert isinstance(transcription.error, EngineError)
    assert len(fake_popen.calls) == 1


# === ensure_local_whisper_installed ===


def _patch_find_spec(monkeypatch: pytest.MonkeyPatch, spec: object | None) -> None:
    """faster_whisper の find_spec だけを、spec を返す（None なら見つからない）ものに差し替える。"""
    real_find_spec = importlib.util.find_spec

    def _find_spec(name: str, package: str | None = None) -> object | None:
        if name != "faster_whisper":
            return real_find_spec(name, package)
        return spec

    monkeypatch.setattr(importlib.util, "find_spec", _find_spec)


@pytest.fixture
def without_faster_whisper(monkeypatch: pytest.MonkeyPatch) -> None:
    """faster_whisper とその下のモジュールを sys.modules から外す（import されれば入り直して分かる）。"""
    loaded = [
        module_name
        for module_name in sys.modules
        if module_name == "faster_whisper" or module_name.startswith("faster_whisper.")
    ]
    for module_name in loaded:
        monkeypatch.delitem(sys.modules, module_name)


def test_ensure_local_whisper_installed(
    monkeypatch: pytest.MonkeyPatch, without_faster_whisper: None
) -> None:
    """パッケージがあれば何もしない（正常系）。"""
    from voice_paste.integrations.whisper.client import ensure_local_whisper_installed

    # 準備: find_spec が spec を返す
    _patch_find_spec(monkeypatch, SimpleNamespace(name="faster_whisper"))

    # 実行
    ensure_local_whisper_installed()

    # 検証: 送出せず、faster_whisper を import していない
    assert "faster_whisper" not in sys.modules


def test_ensure_local_whisper_installed_when_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """パッケージが無ければ extra を入れるよう示して起動の失敗にする（異常系）。"""
    from voice_paste.integrations.whisper.client import ensure_local_whisper_installed
    from voice_paste.shared.errors import StartupError

    # 準備: find_spec が None を返す
    _patch_find_spec(monkeypatch, None)

    # 実行・検証
    with pytest.raises(StartupError, match="local-whisper"):
        ensure_local_whisper_installed()
