"""ローカルの Whisper のエンジンを起動する関数。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from voice_paste.features.transcription.types import EngineOutput
from voice_paste.integrations.whisper.client import (
    WhisperWorkerClient,
    ensure_local_whisper_installed,
)
from voice_paste.integrations.whisper.settings import LocalWhisperSettings

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from voice_paste.features.transcription.types import EngineDeps, EngineFn
    from voice_paste.shared.types import ProgressFn

WORKER_READY_TIMEOUT_SEC: float = 27.0
"""文字起こしワーカーの立て直しで ready を待つ上限。非機能要件の文字起こしワーカーの立て直しの時間の決定値。"""

WORKER_STOP_TIMEOUT_SEC: float = 2.0
"""文字起こしワーカーの終わりを待つ時間。非機能要件の文字起こしワーカーの終わりを待つ時間の決定値。"""


def start_local_whisper(deps: EngineDeps) -> tuple[EngineFn, Callable[[], None]]:
    """依存が入っているかを確認し、文字起こしワーカーを作って起動する。"""
    # 一覧（registry）が各エンジンの起動する関数を import するため、取得する関数は呼んだときに import する
    from voice_paste.features.transcription.registry import get_engine_settings

    # 1. 依存を確認する（入っていなければ StartupError）
    ensure_local_whisper_installed()

    # 2. 文字起こしワーカーを作る
    worker = WhisperWorkerClient(
        settings=get_engine_settings(deps.settings, "local_whisper", LocalWhisperSettings),
        ready_timeout_sec=WORKER_READY_TIMEOUT_SEC,
        log_dir=deps.paths.log_dir,
        stop_timeout_sec=WORKER_STOP_TIMEOUT_SEC,
        environ=deps.environ,
        creationflags=deps.worker_creationflags,
    )

    # 3. ready を待つ間に止められるよう、起動する前に止める関数を引き渡す
    deps.on_engine_created(worker.stop)

    # 4. 起動する（ready にならなければ EngineError のまま送出する）
    worker.start()

    def transcribe(
        audio_path: Path,
        *,
        on_progress: ProgressFn | None = None,
        hint: str | None = None,
        allow_focus: bool = False,
    ) -> EngineOutput:
        """ワーカーが返却した区間の文字と始まりを EngineOutput にする。"""
        lines = worker.transcribe(audio_path, on_progress=on_progress, hint=hint)
        return EngineOutput(segments=[line.text for line in lines], timed=lines)

    return transcribe, worker.stop
