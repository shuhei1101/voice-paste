"""ローカルの Whisper のエンジンを起動する関数。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from voice_paste.features.transcription.types import EngineOutput
from voice_paste.integrations.whisper.client import (
    WhisperWorkerClient,
    ensure_local_whisper_installed,
)
from voice_paste.integrations.whisper.settings import LocalWhisperSettings
from voice_paste.shared.timeouts import get_timeout

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from voice_paste.features.transcription.types import EngineDeps, EngineFn
    from voice_paste.shared.types import ProgressFn

TIMEOUTS_KEY: str = "transcription.local_whisper.timeouts"
"""文字起こしワーカーのタイムアウトのまとまりの設定のキー。"""


def start_local_whisper(deps: EngineDeps) -> tuple[EngineFn, Callable[[], None]]:
    """依存が入っているかを確認し、文字起こしワーカーを作って起動する。"""
    # 一覧（registry）が各エンジンの起動する関数を import するため、取得する関数は呼んだときに import する
    from voice_paste.features.transcription.registry import get_engine_settings

    # 1. 依存を確認する（入っていなければ StartupError）
    ensure_local_whisper_installed()

    # 2. 文字起こしワーカーを作る
    worker = WhisperWorkerClient(
        settings=get_engine_settings(deps.settings, "local_whisper", LocalWhisperSettings),
        first_ready_timeout=get_timeout(deps.settings, f"{TIMEOUTS_KEY}.first_ready_sec"),
        ready_timeout=get_timeout(deps.settings, f"{TIMEOUTS_KEY}.ready_sec"),
        output_idle_timeout=get_timeout(deps.settings, f"{TIMEOUTS_KEY}.output_idle_sec"),
        stop_timeout=get_timeout(deps.settings, f"{TIMEOUTS_KEY}.stop_sec"),
        log_dir=deps.paths.log_dir,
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
