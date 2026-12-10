"""OpenAI API の文字起こしのエンジンを起動する関数。"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from voice_paste.integrations.openai.credentials import read_openai_api_key
from voice_paste.integrations.openai.settings import OpenAISettings
from voice_paste.integrations.openai.transcriber import OpenAITranscriber

if TYPE_CHECKING:
    from collections.abc import Callable

    from voice_paste.features.transcription.types import EngineDeps, EngineFn

logger = logging.getLogger(__name__)


def start_openai(deps: EngineDeps) -> tuple[EngineFn, Callable[[], None]]:
    """API キーを参照して OpenAI API の文字起こしを作る（文字起こしワーカーは起動せず、止めるものも無い）。"""
    # 一覧（registry）が各エンジンの起動する関数を import するため、取得する関数は呼んだときに import する
    from voice_paste.features.transcription.registry import get_engine_settings

    # 1. API キーを参照する（無ければ StartupError）
    api_key = read_openai_api_key(deps.paths.openai_api_key_file, deps.environ)

    # 2. 設定と API キーで文字起こしを作る
    settings = get_engine_settings(deps.settings, "openai", OpenAISettings)
    transcriber = OpenAITranscriber(settings=settings, api_key=api_key)
    logger.info("文字起こしのエンジンは OpenAI API（%s）", settings.model)

    # 3. 止めるものは無いため、何もしない関数を引き渡す
    deps.on_engine_created(_stop_nothing)
    return transcriber.transcribe, _stop_nothing


def _stop_nothing() -> None:
    """止めるものが無いエンジンの停止の代わりに、何もしない。"""
