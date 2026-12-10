"""プリセットの種類「ブラウザ添付」のプリセットとオプションの設定のモデル。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from voice_paste.shared.settings import RELOAD_IMMEDIATE, URL_PATTERN, PresetBase


class BrowserPreset(PresetBase):
    """ブラウザ添付の種類のプリセット 1 件。"""

    kind: Literal["browser"] = Field(  # pyright: ignore[reportIncompatibleVariableOverride] 判別子として親の str をこの種類の値に絞る
        default="browser",
        description="プリセットの種類（設定の presets[] の判別子）",
        json_schema_extra={"reload": RELOAD_IMMEDIATE},
    )
    url: str = Field(
        description="Microsoft Edge の `--app` で開く URL（http か https）",
        json_schema_extra={"reload": RELOAD_IMMEDIATE},
        pattern=URL_PATTERN,
    )
    send_enter: bool = Field(
        default=True,
        description="貼り付けた後に Enter まで送信するか",
        json_schema_extra={"reload": RELOAD_IMMEDIATE},
    )


class BrowserPresetOptions(BaseModel):
    """ブラウザ添付の全てのプリセットで使用する、開いてから貼り付けるまでの間。"""

    model_config = ConfigDict(extra="forbid")

    open_delay_sec: float = Field(
        default=3.0,
        description="画面を開いてから貼り付けるまで待つ秒数",
        json_schema_extra={"reload": RELOAD_IMMEDIATE},
        ge=0,
    )
