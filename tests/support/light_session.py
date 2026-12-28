"""文字起こしのエンジンを使わない SessionManager の組み立て（GPU を使わない非機能要件テストの補助）。

録音の入力は WAV を流すもの、システム音量は何もしないものに差し替えた録音機（実機のマイクを開かない）で、
話し声の判定（Silero VAD）は本物、返送はコールバック先の受信先へ届ける出力先だけを使う。
文字起こしは、渡された関数（既定はエンジンが無いので呼ばれたら失敗させるもの）で起こす。
"""

from __future__ import annotations

import threading
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, cast

from tests.support.inprocess import (
    WavInput,
    ignore_display,
    ignore_lower_volume,
    ignore_restore_volume,
)
from tests.support.settings import load_test_default_settings
from tests.support.timeouts import make_limit
from voice_paste.features.history import append_text, discard_temporary, save_recording
from voice_paste.features.outputs import OUTPUTS, deliver
from voice_paste.features.outputs.callback.service import (
    CALLBACK_RETRY_BASE_SEC,
    CALLBACK_RETRY_COUNT,
    deliver_to_caller,
)
from voice_paste.features.outputs.registry import CALLBACK_OUTPUT_ID
from voice_paste.features.recording import Recorder
from voice_paste.features.session import Session, SessionDeps, SessionManager
from voice_paste.features.transcription.service import transcribe
from voice_paste.integrations.http.client import post_json
from voice_paste.integrations.vad.adapter import StreamingVad, load_vad_session
from voice_paste.shared.constants import resolve_app_paths
from voice_paste.shared.errors import EngineError

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from voice_paste.features.recording.types import OpenInputFn
    from voice_paste.features.session.types import TranscribeFn
    from voice_paste.features.transcription.types import AudioPiece, EngineOutput
    from voice_paste.shared.types import (
        AudioSource,
        ProgressFn,
        TranscriptionOptions,
        TranscriptionOutcome,
    )


def _start_cancel_timer(delay_sec: float, callback: Callable[[], None]) -> Callable[[], None]:
    """猶予の終わりを daemon の threading.Timer で予約し、予約を取りやめる関数を返す（取り消しの猶予を 0 にしているため使われない）。"""
    timer = threading.Timer(delay_sec, callback)
    timer.daemon = True
    timer.start()
    return timer.cancel


def _no_engine(*_args: object, **_kwargs: object) -> EngineOutput:
    """文字起こしを呼ばない場面で、呼ばれたら失敗させる文字起こしのエンジン。"""
    msg = "この場面では文字起こしを呼ばない"
    raise EngineError(msg)


def _no_split(audio_path: Path, options: TranscriptionOptions, out_dir: Path) -> list[AudioPiece]:
    """話者分離・改行を指定しない場面で、呼ばれたら失敗させる音声の区切り。"""
    msg = f"この場面では音声を区切らない（{audio_path}・{options}・{out_dir}）"
    raise AssertionError(msg)


def _transcribe_text(
    audio_path: Path,
    on_progress: ProgressFn | None = None,
    options: TranscriptionOptions | None = None,
    source: AudioSource = "file",
) -> str:
    """文字起こしを呼ばない場面の、呼ばれたら失敗させるエンジンで起こした文字を返す文字起こし。"""
    transcript = transcribe(
        audio_path,
        on_progress,
        options,
        source,
        engine=_no_engine,
        get_hint=lambda: None,
        split_audio=_no_split,
    )
    return transcript.text


def _local_now() -> datetime:
    """今の時刻を、この端末のタイムゾーンつきで返す。"""
    return datetime.now(UTC).astimezone()


def build_light_manager(
    tmp_path: Path,
    wav_input: WavInput,
    *,
    session_limit_sec: float,
    continuous_session_limit_sec: float | None = None,
    transcribe_fn: TranscribeFn | None = None,
) -> SessionManager:
    """録音の入力に wav_input を流し、上限時間を短くした SessionManager を作る（履歴は tmp_path に残す）。

    連続録音の録音セッションの上限時間は、渡さなければ設定の既定の値にする。文字起こしは、渡さなければ呼ばれたら失敗させる。
    """
    # 1. 録音機に、WAV を流す入力と何もしない音量と本物の話し声の判定を渡す
    paths = resolve_app_paths(tmp_path)
    settings = load_test_default_settings()
    vad_session = load_vad_session()
    recorder = Recorder(
        lower_volume=ignore_lower_volume,
        restore_volume=ignore_restore_volume,
        inhibit_display=ignore_display,
        release_display=ignore_display,
        open_input=cast("OpenInputFn", wav_input),
        get_settings=lambda: settings.recording,
        create_speech_detector=partial(StreamingVad, vad_session),
        segment_stop_timeout=make_limit(5.0),
    )

    # 2. 出力先はコールバック先へ届けるものだけにし、Session を入口・出力先・コールバック先に分けて渡す
    callback_spec = next(spec for spec in OUTPUTS if spec.id == CALLBACK_OUTPUT_ID)
    callback_handler = partial(
        deliver_to_caller,
        post=partial(post_json, timeout=make_limit(5.0, "api.timeouts.callback_sec")),
        allowed_hosts=frozenset(),
        retry_count=CALLBACK_RETRY_COUNT,
        retry_base_sec=CALLBACK_RETRY_BASE_SEC,
        sleep=time.sleep,
        jitter=lambda upper: upper,
    )
    outputs = (replace(callback_spec, handler=callback_handler),)

    def deliver_session(session: Session, outcome: TranscriptionOutcome) -> None:
        """Session を入口・出力先・コールバック先に分けて出力先の deliver へ渡す。"""
        deliver(
            session.entry,
            session.output_id,
            session.output_preset,
            session.callback_url,
            outcome,
            enabled_ids=frozenset(),
            outputs=outputs,
            preset_kinds=(),
        )

    # 3. SessionDeps を組み、上限時間を短くした SessionManager を作る
    deps = SessionDeps(
        start_recording=recorder.start,
        pause_recording=recorder.pause,
        resume_recording=recorder.resume,
        stop_recording=recorder.stop,
        discard_recording=recorder.discard,
        save_recording=partial(save_recording, history_enabled=True, paths=paths, now=_local_now),
        transcribe=transcribe_fn or _transcribe_text,
        correct=lambda text, glossary_preset: text,
        append_text=partial(append_text, paths=paths),
        deliver=deliver_session,
        notify=lambda event, detail=None: None,
        now=_local_now,
        discard_temporary=partial(discard_temporary, paths=paths),
        report_progress=lambda position_sec, duration_sec: None,
        start_continuous_recording=partial(
            recorder.start_continuous, min_silence_sec=settings.api.continuous.min_silence_sec
        ),
        stop_continuous_recording=recorder.stop_continuous,
        restore_recording_volume=recorder.restore_volume,
        lower_recording_volume=recorder.lower_volume,
        clear_recording=recorder.clear,
        get_cancel_grace=lambda: timedelta(0),
        start_cancel_timer=_start_cancel_timer,
        probe_audio_file=lambda audio_path: None,
    )
    continuous_limit_sec = (
        settings.api.continuous.session_limit_sec
        if continuous_session_limit_sec is None
        else continuous_session_limit_sec
    )
    return SessionManager(
        deps, timedelta(seconds=session_limit_sec), timedelta(seconds=continuous_limit_sec)
    )
