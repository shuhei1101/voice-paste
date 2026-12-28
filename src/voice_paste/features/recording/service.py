"""録音の開始・一時停止・再開・停止・破棄と、録音中の音の大きさ。録音の間は設定に従って音量を下げ、画面の消灯を抑止する。連続録音では録音を止めずに区間を区切る。"""

from __future__ import annotations

import logging
import queue
import threading
from functools import partial
from typing import TYPE_CHECKING

import numpy as np

from voice_paste.features.recording.client import DTYPE, SAMPLE_RATE
from voice_paste.features.recording.segmenter import Segmenter
from voice_paste.shared.errors import (
    DisplayInhibitError,
    MicrophoneUnavailableError,
    VolumeControlError,
)
from voice_paste.shared.serial_worker import SerialWorker
from voice_paste.shared.types import OnContinuousFailedFn, OnSegmentFn, Recording, Segment

if TYPE_CHECKING:
    from collections.abc import Callable

    import sounddevice as sd

    from voice_paste.features.recording.types import (
        CreateSpeechDetectorFn,
        InhibitDisplayFn,
        LowerVolumeFn,
        OpenInputFn,
        ReleaseDisplayFn,
        RestoreVolumeFn,
    )
    from voice_paste.shared.settings import RecordingSettings
    from voice_paste.shared.timeouts import TimeoutLimit

logger = logging.getLogger(__name__)

PERCENT_DIVISOR: float = 100.0
"""設定の音量の割合（0〜100）を、音量の関数へ渡す割合（0.0〜1.0）にする除数。"""

INT16_MAX: int = int(np.iinfo(np.int16).max)
"""int16 の最大値。音の大きさ（RMS）を 0.0〜1.0 にする分母。"""

SEGMENT_THREAD_NAME: str = "recording-segmenter"
"""連続録音で、待ち行列の音を Segmenter へ流すスレッドの名前。"""

VOLUME_THREAD_NAME: str = "recording-volume"
"""音量の操作を順に実行するスレッドの名前。"""

DISPLAY_THREAD_NAME: str = "recording-display"
"""画面の消灯の抑止・解除を順に実行するスレッドの名前。"""

_DISCARD_MARK: np.ndarray = np.zeros(0, dtype=np.int16)
"""待ち行列に積む、残りを区間にせずにスレッドを終えるマーカー（None は残りを区切って終えるマーカー。中身ではなく同じ物かで比べる）。"""


class _CallbackGate:
    """1 回の連続録音の受け手（on_segment・on_failed）を、区切りのスレッドから呼んでよいかを持つ。

    区切りのスレッドを手放した後に閉じ、後から動き出したスレッドが次の録音に影響しないようにする。
    """

    def __init__(self) -> None:
        """開いた状態で作る。"""
        self._closed = False
        # 確認と呼び出しの間に閉じられないよう、呼び出しが戻るまで持つ
        self._lock = threading.Lock()

    def run(self, action: Callable[[], None]) -> bool:
        """閉じていなければ action を呼んで True を返す。閉じていれば呼ばずに False を返す。"""
        with self._lock:
            if self._closed:
                return False
            action()
            return True

    def close(self) -> None:
        """以降の呼び出しを止める。呼び出しの最中なら、戻るのを待つ。"""
        with self._lock:
            self._closed = True


class Recorder:
    """開いているマイクの入力と貯めた音、下げる前の音量、画面の消灯を抑止しているかを持つ録音機。

    音量の操作と画面の消灯の抑止・解除は、それぞれ専用のスレッドへ呼び出した順に積み、終わりを待たずに戻る
    （録音の開始と確定は画面のスレッドが呼ぶため、進行中のフェードと抑止の子プロセスの終わりで画面を止めない）。
    """

    def __init__(
        self,
        *,
        lower_volume: LowerVolumeFn,
        restore_volume: RestoreVolumeFn,
        inhibit_display: InhibitDisplayFn,
        release_display: ReleaseDisplayFn,
        open_input: OpenInputFn,
        get_settings: Callable[[], RecordingSettings],
        create_speech_detector: CreateSpeechDetectorFn,
        segment_stop_timeout: TimeoutLimit,
    ) -> None:
        """音量を下げる・戻す関数、画面の消灯を抑止する・解除する関数、マイクの入力を開く関数、今の録音の設定を返す関数、連続録音用の話し声の判定を作る関数、区切りのスレッドの終わりを待つ上限を受ける。"""
        self._lower_volume = lower_volume
        self._restore_volume = restore_volume
        self._inhibit_display = inhibit_display
        self._release_display = release_display
        self._open_input = open_input
        self._get_settings = get_settings
        self._create_speech_detector = create_speech_detector
        self._segment_stop_timeout = segment_stop_timeout
        self._volume_tasks = SerialWorker(VOLUME_THREAD_NAME)
        self._display_tasks = SerialWorker(DISPLAY_THREAD_NAME)
        self._stream: sd.InputStream | None = None
        self._frames: list[np.ndarray] = []
        self._paused = False
        self._latest_frame: np.ndarray | None = None
        # 下げる前の音量。下げていなければ None（音量のスレッドだけが読み書きする）
        self._volume_before: float | None = None
        # この録音で画面の消灯を抑止しているか（抑止できたときだけ真。解除は真のときだけ 1 回。画面の消灯のスレッドだけが読み書きする）
        self._display_inhibited = False
        # 始めたときに読んだ、音量を変えるときの秒数（戻すときも同じ値を使う。音量のスレッドだけが読み書きする）
        self._fade_sec = 0.0
        # 連続録音で、入力のスレッドから区切りのスレッドへ渡す音の待ち行列（None は残りを区切って終えるマーカー）と、そのスレッド。連続録音でなければ None
        self._blocks: queue.Queue[np.ndarray | None] | None = None
        self._segment_thread: threading.Thread | None = None
        # この連続録音の受け手を呼んでよいか。連続録音でなければ None
        self._segment_gate: _CallbackGate | None = None
        # 入力のスレッドと呼び出し元のスレッドの間で、貯めた音と状態を守る
        self._lock = threading.Lock()

    def queued_block_count(self) -> int:
        """区切りのスレッドへ渡す待ち行列に残っている音の数を返す（待ち行列が無ければ 0）。"""
        blocks = self._blocks
        return 0 if blocks is None else blocks.qsize()

    def start(self) -> None:
        """音量を下げてマイクを開く。開けなければ音量を戻して MicrophoneUnavailableError を送出する。"""
        # 1. 録音中なら断る（呼び出し順の誤り。録音セッションが排他する）
        if self._stream is not None:
            msg = "すでに録音中です"
            raise RuntimeError(msg)

        # 2〜3. 設定を読み直して貯めた音を空に戻し、音量を下げる操作と画面の消灯を抑止する操作を積む
        settings = self._prepare_recording()

        # 4. マイクの入力を開く。開けなければ下げた音量を戻す
        try:
            self._stream = self._open_input(self._on_frames)
        except Exception as error:  # sounddevice が送出する例外の型は決まっていない
            logger.exception("マイクを開けなかった（%s）", error)
            self._submit_restore()
            msg = f"マイクを開けませんでした: {error}"
            raise MicrophoneUnavailableError(msg) from error
        logger.info(
            "録音を始めた（音量を下げる設定: %s・画面の消灯を抑止する設定: %s）",
            settings.lower_volume,
            settings.keep_display_on,
        )

    def start_continuous(
        self,
        on_segment: OnSegmentFn,
        on_failed: OnContinuousFailedFn,
        *,
        min_silence_sec: float,
    ) -> None:
        """音量を下げてマイクを開き、届いた音を区切りのスレッドで Segmenter へ流す。区切った区間は on_segment へ渡る。"""
        # 1. 録音中なら断る（呼び出し順の誤り。録音セッションが排他する）
        if self._stream is not None:
            msg = "すでに録音中です"
            raise RuntimeError(msg)

        # 2. 設定を読み直し、音量を下げる操作と画面の消灯を抑止する操作を積む
        settings = self._prepare_recording()

        # 3. 新しい話し声の判定で Segmenter を作り、区切りのスレッドを始める
        gate = _CallbackGate()
        segmenter = Segmenter(
            detect_speech=self._create_speech_detector(),
            on_segment=partial(self._pass_segment, gate, on_segment),
            min_silence_sec=min_silence_sec,
        )
        blocks: queue.Queue[np.ndarray | None] = queue.Queue()
        thread = threading.Thread(
            target=self._run_segmenter,
            args=(segmenter, blocks, gate, on_failed),
            name=SEGMENT_THREAD_NAME,
            daemon=True,
        )
        with self._lock:
            self._blocks = blocks
            self._segment_thread = thread
            self._segment_gate = gate
        thread.start()

        # 4. マイクの入力を開く。開けなければ区切りのスレッドを flush せずに止め、下げた音量を戻す
        try:
            self._stream = self._open_input(self._on_frames)
        except Exception as error:  # sounddevice が送出する例外の型は決まっていない
            logger.exception("マイクを開けなかった（%s）", error)
            self._stop_segment_thread(flush=False)
            self._submit_restore()
            msg = f"マイクを開けませんでした: {error}"
            raise MicrophoneUnavailableError(msg) from error
        logger.info(
            "連続録音を始めた（区切る無音: %s 秒・音量を下げる設定: %s・画面の消灯を抑止する設定: %s）",
            min_silence_sec,
            settings.lower_volume,
            settings.keep_display_on,
        )

    def stop_continuous(self) -> None:
        """入力を閉じて音量を戻し、待ち行列に残った音を区切り終えてから、区間に切り出していない話し声を最後の区間として渡す。"""
        # 1. 連続録音していなければ断る（呼び出し順の誤り。区切りに失敗して自ら止めた後を含む）
        with self._lock:
            continuous = self._blocks is not None
        if self._stream is None or not continuous:
            msg = "連続録音していません"
            raise RuntimeError(msg)

        # 2. 入力を閉じて音量を戻す（閉じた後は音が届かない）
        self._close()

        # 3. 待ち行列に残った音を区切り終え、最後の区間まで渡し終えるのを待つ
        self._stop_segment_thread(flush=True)
        logger.info("連続録音を止めた")

    def pause(self) -> None:
        """入力は開いたまま、音を貯めるのを止める。録音していなければ何もしない。"""
        with self._lock:
            if self._stream is None:
                return
            self._paused = True
            self._latest_frame = None

    def resume(self) -> None:
        """音を貯めるのを再び始める。録音していなければ何もしない。"""
        with self._lock:
            if self._stream is None:
                return
            self._paused = False

    def stop(self) -> Recording:
        """入力を閉じ、音量を戻し、貯めた音を返す。録音していなければ RuntimeError を送出する。"""
        # 1. 録音していなければ断る（呼び出し順の誤り）
        if self._stream is None:
            msg = "録音していません"
            raise RuntimeError(msg)

        # 2. 入力を閉じて音量を戻す（閉じた後は音が届かない）
        self._close()

        # 3. 貯めた音をつないで Recording にする。音が無ければ長さ 0 の音にする
        with self._lock:
            frames = self._frames
            self._frames = []
        samples = np.concatenate(frames).reshape(-1) if frames else np.zeros(0, dtype=DTYPE)
        recording = Recording(
            samples=samples, sample_rate=SAMPLE_RATE, duration_sec=samples.size / SAMPLE_RATE
        )
        logger.info("録音を止めた（%.1f 秒）", recording.duration_sec)
        return recording

    def discard(self) -> None:
        """入力を閉じ、音量を戻し、貯めた音を捨てる。録音していなければ何もしない。"""
        if self._stream is None:
            return
        self._close()
        with self._lock:
            self._frames = []
        # 連続録音なら、区切りのスレッドを残りの音を区間にせずに止める
        self._stop_segment_thread(flush=False)
        logger.info("録音を捨てた")

    def restore_volume(self) -> None:
        """入力は開いたまま、下げた音量があれば録音前の値に戻す（取り消しの猶予の間）。"""
        self._volume_tasks.submit(self._restore_volume_once)

    def lower_volume(self) -> None:
        """入力は開いたまま、今の設定が音量を下げるなら下げる（猶予の間に始め直したとき）。録音していなければ何もしない。"""
        # 1. 録音していなければ何もしない
        if self._stream is None:
            return

        # 2. 設定を読み直し、音量を下げる設定なら、まだ下げていなければ下げる操作を積む
        settings = self._get_settings()
        if settings.lower_volume:
            self._volume_tasks.submit(
                partial(self._lower_volume_once, settings.volume_percent, settings.fade_sec)
            )

    def close(self, *, volume_timeout: TimeoutLimit, display_timeout: TimeoutLimit) -> None:
        """積んだ音量と画面の消灯の操作の終わりを待ち、以降の操作を受け付けない（下げた音量と抑止を残して終わらないようにする）。"""
        # 音量は下げる操作と戻す操作、画面の消灯は終了と強制終了の、それぞれ 2 回の待ちが続くことがある
        works = [
            ("音量", self._volume_tasks, volume_timeout),
            ("画面の消灯", self._display_tasks, display_timeout),
        ]
        for name, tasks, timeout in works:
            # 終わらなければ手放して戻る（デーモンスレッドのため、プロセスの終了を妨げない）
            if not tasks.close(timeout.sec * 2):
                logger.warning(
                    "録音の片付けが %s の 2 回分を待っても終わらない（%s）", timeout, name
                )

    def clear(self) -> None:
        """入力は開いたまま、貯めた音と直近の音を捨て、一時停止を解く（猶予の間に始め直したとき）。"""
        with self._lock:
            self._frames = []
            self._latest_frame = None
            self._paused = False

    def level(self) -> float:
        """直近に届いた音の RMS を int16 の最大で割り、0.0〜1.0 で返す。届いていなければ 0.0 を返す。"""
        with self._lock:
            frame = self._latest_frame
            # 録音していない・一時停止中・音が届いていない場合は 0
            if self._stream is None or self._paused or frame is None:
                return 0.0
        rms = float(np.sqrt(np.mean(np.square(frame.astype(np.float64)))))
        return min(rms / INT16_MAX, 1.0)

    def _on_frames(self, frames: np.ndarray) -> None:
        """入力のスレッドから呼ばれ、一時停止中でなければ届いた音を貯める。"""
        with self._lock:
            # 連続録音は貯めず、区切りのスレッドへ渡すだけにする（入力のコールバックを遅らせない）
            if self._blocks is not None:
                self._blocks.put(frames)
                return
            if self._paused:
                return
            self._frames.append(frames)
            self._latest_frame = frames

    def _prepare_recording(self) -> RecordingSettings:
        """設定を読み直し、貯めた音・一時停止・直近の音を空に戻して、設定が音量を下げるなら下げる操作、画面を暗くしないなら抑止する操作を積む。"""
        # 1. 設定を読み直し、貯めた音・一時停止・直近の音を空に戻す
        settings = self._get_settings()
        with self._lock:
            self._frames = []
            self._paused = False
            self._latest_frame = None

        # 2. 設定が音量を下げるなら、下げる操作を積む
        if settings.lower_volume:
            self._volume_tasks.submit(
                partial(self._lower_volume_once, settings.volume_percent, settings.fade_sec)
            )

        # 3. 設定が画面を暗くしないなら、画面の消灯を抑止する操作を積む
        if settings.keep_display_on:
            self._display_tasks.submit(self._inhibit_display_once)
        return settings

    @staticmethod
    def _pass_segment(gate: _CallbackGate, on_segment: OnSegmentFn, segment: Segment) -> None:
        """区切った区間を on_segment へ渡す。手放された後なら捨てる（次の録音に混ぜない）。"""
        if not gate.run(partial(on_segment, segment)):
            logger.warning(
                "手放した連続録音の区間を捨てた（%.1f 秒）", segment.recording.duration_sec
            )

    def _run_segmenter(
        self,
        segmenter: Segmenter,
        blocks: queue.Queue[np.ndarray | None],
        gate: _CallbackGate,
        on_failed: OnContinuousFailedFn,
    ) -> None:
        """区切りのスレッドの本体。待ち行列の音を Segmenter へ流し、終わりのマーカーで残りを区切って終える。"""
        try:
            while True:
                block = blocks.get()
                # 捨てるマーカー: 残りを区間にせずに終える
                if block is _DISCARD_MARK:
                    return
                # 終わりのマーカー: 話し声の途中なら最後の区間を渡して終える
                if block is None:
                    segmenter.flush()
                    return
                segmenter.feed(block)
        except Exception as error:  # 区切りの失敗はどの例外でも録音を止めて知らせる
            # 手放された後か
            if gate.run(partial(self._abort_continuous, blocks, on_failed, str(error))):
                # いいえ: 録音を止めて知らせた
                logger.exception("連続録音の区切りに失敗したため録音を止めた")
            else:
                # はい: 次の録音が始まっていることがあるため、録音には触れない
                logger.warning("手放した連続録音の区切りが失敗した（%s）", error)

    def _abort_continuous(
        self,
        blocks: queue.Queue[np.ndarray | None],
        on_failed: OnContinuousFailedFn,
        reason: str,
    ) -> None:
        """区切りに失敗した連続録音を終えて知らせる。入力を閉じて音量を戻し、待ち行列を空にする。それまでに渡した区間はそのまま。"""
        # 待ち行列とスレッドを手放し、入力が音を積めないようにする
        with self._lock:
            self._blocks = None
            self._segment_thread = None
            self._segment_gate = None
        self._close()
        while not blocks.empty():
            blocks.get_nowait()
        on_failed(reason)

    def _stop_segment_thread(self, *, flush: bool) -> None:
        """区切りのスレッドの終わりを上限まで待ち、待ち行列とスレッドを手放す。flush なら残りを区切ってから、そうでなければ残りを区間にせずに終える。"""
        with self._lock:
            blocks = self._blocks
            thread = self._segment_thread
            gate = self._segment_gate
            self._blocks = None
            self._segment_thread = None
            self._segment_gate = None
        if blocks is None or thread is None or gate is None:
            return

        # 残りを区間にしないなら待ち行列の音を捨ててから、終わりのマーカーを積む
        if not flush:
            while not blocks.empty():
                blocks.get_nowait()
        blocks.put(None if flush else _DISCARD_MARK)
        thread.join(self._segment_stop_timeout.sec)
        # 終わらなければ手放して続ける（残りの区間は渡さない。後から動き出しても、次の録音に影響させない）
        if thread.is_alive():
            gate.close()
            logger.warning(
                "連続録音の区切りが %s 待っても終わらないため手放した（待ち行列に残る音: %s）",
                self._segment_stop_timeout,
                blocks.qsize(),
            )

    def _close(self) -> None:
        """入力を止めて閉じ、下げた音量を戻す操作と、画面の消灯の抑止を解除する操作を積む。"""
        # 1. 入力を止めて閉じる。ロックは持たない（止めるときに入力のスレッドの終わりを待つため）
        stream = self._stream
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception as error:  # noqa: BLE001 sounddevice が送出する例外の型は決まっていない
                # 閉じられなくても閉じたものとして続ける
                logger.warning("マイクの入力を閉じられなかった（%s）", error)
        with self._lock:
            self._stream = None
            self._latest_frame = None

        # 2. 音量を戻す操作と、画面の消灯の抑止を解除する操作を積む
        self._submit_restore()

    def _submit_restore(self) -> None:
        """下げた音量を戻す操作と、画面の消灯の抑止を解除する操作を積む。"""
        self._volume_tasks.submit(self._restore_volume_once)
        self._display_tasks.submit(self._release_display_once)

    def _lower_volume_once(self, volume_percent: float, fade_sec: float) -> None:
        """音量を下げ、下げる前の音量を持つ。既に下げていれば何もしない（音量のスレッドが実行する）。"""
        if self._volume_before is not None:
            return
        self._fade_sec = fade_sec
        try:
            self._volume_before = self._lower_volume(volume_percent / PERCENT_DIVISOR, fade_sec)
        except VolumeControlError as error:
            # 音量を操作できなくても録音は止めない
            logger.warning("音量を下げられなかった（%s）", error)

    def _inhibit_display_once(self) -> None:
        """画面の消灯を抑止する（画面の消灯のスレッドが実行する）。"""
        try:
            self._inhibit_display()
        except DisplayInhibitError as error:
            # 抑止できなくても録音は止めない
            logger.warning("画面の消灯を抑止できなかった（%s）", error)
        else:
            self._display_inhibited = True

    def _restore_volume_once(self) -> None:
        """下げる前の音量があれば戻し、持っていた音量を捨てる（戻すのは 1 回だけ。音量のスレッドが実行する）。"""
        if self._volume_before is None:
            return
        volume = self._volume_before
        self._volume_before = None
        try:
            self._restore_volume(volume, self._fade_sec)
        except VolumeControlError as error:
            logger.warning("音量を戻せなかった（%s）", error)

    def _release_display_once(self) -> None:
        """画面の消灯を抑止していれば解除する（解除は 1 回だけ。画面の消灯のスレッドが実行する）。"""
        if not self._display_inhibited:
            return
        self._display_inhibited = False
        try:
            self._release_display()
        except DisplayInhibitError as error:
            logger.warning("画面の消灯の抑止を解除できなかった（%s）", error)
