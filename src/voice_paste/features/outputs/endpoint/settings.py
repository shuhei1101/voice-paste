"""プリセットの種類「エンドポイントへ送信」のプリセットとオプションの設定のモデル。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from voice_paste.shared.settings import (
    ENDPOINT_TIMEOUT_MAX_SEC,
    ENDPOINT_TIMEOUT_MIN_SEC,
    RELOAD_IMMEDIATE,
    URL_PATTERN,
    PresetBase,
)


class EndpointPreset(PresetBase):
    """エンドポイントへ送信の種類のプリセット 1 件。"""

    kind: Literal["endpoint"] = Field(  # pyright: ignore[reportIncompatibleVariableOverride] 判別子として親の str をこの種類の値に絞る
        default="endpoint",
        description="プリセットの種類（設定の presets[] の判別子）",
        json_schema_extra={"reload": RELOAD_IMMEDIATE},
    )
    url: str = Field(
        description="起こした文字を POST する送信先（http か https）",
        json_schema_extra={"reload": RELOAD_IMMEDIATE},
        pattern=URL_PATTERN,
    )
    # repr に出さない: 設定や録音セッションを repr でログに出しても値が出ないようにする
    authorization: str = Field(
        default="",
        description="空でなければ Authorization ヘッダーにそのまま入れる値（秘密）",
        json_schema_extra={"reload": RELOAD_IMMEDIATE},
        repr=False,
    )


class EndpointPresetOptions(BaseModel):
    """エンドポイントへ送信の全てのプリセットで使用する、送信のタイムアウト。"""

    model_config = ConfigDict(extra="forbid")

    timeout_sec: float = Field(
        default=1.5,
        description="送信のタイムアウトの秒数",
        json_schema_extra={"reload": RELOAD_IMMEDIATE},
        ge=ENDPOINT_TIMEOUT_MIN_SEC,
        le=ENDPOINT_TIMEOUT_MAX_SEC,
    )
