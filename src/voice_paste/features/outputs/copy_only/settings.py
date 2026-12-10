"""コピーのみの設定のモデル。"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from voice_paste.shared.settings import RELOAD_IMMEDIATE, OutputSettingsBase


class CopyOnlySettings(OutputSettingsBase):
    """出力先 copy_only のオン・オフ・確定のホットキー。"""

    id: Literal["copy_only"] = Field(  # pyright: ignore[reportIncompatibleVariableOverride] 判別子として親の str をこの種類の値に絞る
        default="copy_only",
        description="出力先の ID（設定の outputs[] の判別子）",
        json_schema_extra={"reload": RELOAD_IMMEDIATE},
    )
    hotkey: str = Field(
        description="この出力先で確定するホットキー",
        json_schema_extra={"reload": RELOAD_IMMEDIATE},
    )
