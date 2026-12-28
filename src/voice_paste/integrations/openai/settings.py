"""OpenAI API の文字起こしのエンジンの設定のモデル。"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from voice_paste.shared.settings import (
    RELOAD_RESTART,
    URL_PATTERN,
    EngineSettingsBase,
    timeout_field,
)

OPENAI_NOTE: str = (
    "文字起こしのエンジンが OpenAI API のときに使う。"
    "API キーはここでは入れず、環境変数 OPENAI_API_KEY か、"
    "settings.yaml と同じフォルダの secrets/openai_api_key に置く。"
)
"""設定画面で OpenAI API の欄の下に出す補助文。"""


class OpenAITimeouts(BaseModel):
    """OpenAI API への接続と応答を待つ上限（秒）。"""

    model_config = ConfigDict(extra="forbid")

    connect_sec: Annotated[float, timeout_field("1 回の送信で接続を待つ上限")] = 10.0
    response_sec: Annotated[
        float,
        timeout_field("1 回の送信で読み込み・書き込み・接続プールからの取得のそれぞれを待つ上限"),
    ] = 600.0


class OpenAISettings(EngineSettingsBase):
    """OpenAI API の文字起こしへ引き渡すモデル・言語・送信先のベース URL。API キーは持たない。"""

    model: str = Field(
        default="gpt-transcribe",
        description="OpenAI のモデル",
        json_schema_extra={"reload": RELOAD_RESTART, "note": OPENAI_NOTE},
    )
    language: str = Field(
        default="ja",
        description="OpenAI の言語（ISO-639-1）",
        json_schema_extra={"reload": RELOAD_RESTART},
    )
    base_url: str = Field(
        default="https://api.openai.com/v1",
        description="OpenAI のベース URL",
        json_schema_extra={"reload": RELOAD_RESTART},
        pattern=URL_PATTERN,
    )
    timeouts: OpenAITimeouts = Field(
        default_factory=OpenAITimeouts, description="タイムアウト（設定画面には欄を出さない）"
    )
