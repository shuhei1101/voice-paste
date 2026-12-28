"""OpenAI API の文字起こしのエンジンを起動する関数。"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from voice_paste.features.transcription.types import EngineOutput
from voice_paste.integrations.openai.credentials import read_openai_api_key
from voice_paste.integrations.openai.settings import OpenAISettings
from voice_paste.integrations.openai.transcriber import OpenAITranscriber
from voice_paste.shared.timeouts import get_timeout
from voice_paste.shared.types import TranscriptLine

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from voice_paste.features.transcription.types import EngineDeps, EngineFn
    from voice_paste.shared.types import ProgressFn

logger = logging.getLogger(__name__)

TIMEOUTS_KEY: str = "transcription.openai.timeouts"
"""OpenAI API のタイムアウトのまとまりの設定のキー。"""


def start_openai(deps: EngineDeps) -> tuple[EngineFn, Callable[[], None]]:
    """API キーを参照して OpenAI API の文字起こしを作る（文字起こしワーカーは起動せず、止めるものも無い）。"""
    # 一覧（registry）が各エンジンの起動する関数を import するため、取得する関数は呼んだときに import する
    from voice_paste.features.transcription.registry import get_engine_settings

    # 1. API キーを参照する（無ければ StartupError）
    api_key = read_openai_api_key(deps.paths.openai_api_key_file, deps.environ)

    # 2. 設定と API キーで文字起こしを作る
    settings = get_engine_settings(deps.settings, "openai", OpenAISettings)
    transcriber = OpenAITranscriber(
        settings=settings,
        api_key=api_key,
        connect_timeout=get_timeout(deps.settings, f"{TIMEOUTS_KEY}.connect_sec"),
        response_timeout=get_timeout(deps.settings, f"{TIMEOUTS_KEY}.response_sec"),
    )
    logger.info("文字起こしのエンジンは OpenAI API（%s）", settings.model)

    # 3. 止めるものは無いため、何もしない関数を引き渡す
    deps.on_engine_created(_stop_nothing)

    def transcribe(
        audio_path: Path,
        *,
        on_progress: ProgressFn | None = None,
        hint: str | None = None,
        allow_focus: bool = False,
    ) -> EngineOutput:
        """区間の文字を、始まりを持たない行にもした EngineOutput にする（OpenAI API は時刻を返却しない）。"""
        segments = transcriber.transcribe(audio_path, on_progress=on_progress, hint=hint)
        return EngineOutput(
            segments=segments,
            timed=[TranscriptLine(text=text, start_sec=None) for text in segments],
        )

    return transcribe, _stop_nothing


def _stop_nothing() -> None:
    """止めるものが無いエンジンの停止の代わりに、何もしない。"""
