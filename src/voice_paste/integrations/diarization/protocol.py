"""常駐アプリと話者分離ワーカーが標準入出力でやり取りする 1 行の JSON。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue

type DiarizationMessageType = Literal["config", "ready", "diarize", "result", "error"]
"""標準入出力でやり取りするメッセージの種類。"""


class DiarizationMessage(BaseModel):
    """標準入出力でやり取りする 1 行の JSON。type で種類を分ける。

    config（常駐 → ワーカー）/ ready（ワーカー → 常駐）/ diarize（常駐 → ワーカー）/
    result（話者ごとの時間の範囲）/ error（理由）。
    """

    model_config = ConfigDict(frozen=True)

    type: DiarizationMessageType
    payload: dict[str, JsonValue] = Field(default_factory=dict)
    """種類ごとの中身。config: model・log_dir / diarize: audio_path /
    result: turns（start・end（秒）・speaker（0 からの番号）の並び）/ error: message。"""

    def to_line(self) -> str:
        """改行で終わる 1 行の JSON にする。"""
        return self.model_dump_json() + "\n"

    @classmethod
    def from_line(cls, line: str) -> DiarizationMessage:
        """1 行の JSON からメッセージを作る。JSON でない・知らない種類なら ValidationError を送出する。"""
        return cls.model_validate_json(line)
