"""影響の確認のツールの引数 changes の入力の型。

綴りの違う項目を無視せずに断るため、全てのモデルを `extra="forbid"` にする。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Literal, assert_never

from pydantic import BaseModel, ConfigDict, Field

from voice_paste.features.correction.types import (
    AddChange,
    DeleteChange,
    EntryTarget,
    UpdateChange,
)

if TYPE_CHECKING:
    from collections.abc import Sequence


class EntryTargetInput(BaseModel):
    """修正・削除する変換の指定。"""

    model_config = ConfigDict(extra="forbid")

    wrong: str
    position: int | None = None


class EntrySetInput(BaseModel):
    """修正で変える項目。指定しない項目は変えない。"""

    model_config = ConfigDict(extra="forbid")

    wrong: str | None = None
    right: str | None = None
    enabled: bool | None = None


class AddChangeInput(BaseModel):
    """追加の変更。"""

    model_config = ConfigDict(extra="forbid")

    op: Literal["add"]
    wrong: str
    right: str
    enabled: bool = True


class UpdateChangeInput(BaseModel):
    """修正の変更。"""

    model_config = ConfigDict(extra="forbid")

    op: Literal["update"]
    target: EntryTargetInput
    set: EntrySetInput


class DeleteChangeInput(BaseModel):
    """削除の変更。"""

    model_config = ConfigDict(extra="forbid")

    op: Literal["delete"]
    target: EntryTargetInput


type ChangeInput = Annotated[
    AddChangeInput | UpdateChangeInput | DeleteChangeInput, Field(discriminator="op")
]
"""変更 1 件の入力。op の値で種類を分ける。"""


def to_changes(inputs: Sequence[ChangeInput]) -> list[AddChange | UpdateChange | DeleteChange]:
    """検証済みの入力の並びを、編集が受け取る変更の並びに変える。"""
    return [_to_change(item) for item in inputs]


def _to_change(item: ChangeInput) -> AddChange | UpdateChange | DeleteChange:
    """入力 1 件を、種類ごとの変更にする。"""
    match item:
        case AddChangeInput():
            return AddChange(wrong=item.wrong, right=item.right, enabled=item.enabled)
        case UpdateChangeInput():
            return UpdateChange(
                target=_to_target(item.target),
                wrong=item.set.wrong,
                right=item.set.right,
                enabled=item.set.enabled,
            )
        case DeleteChangeInput():
            return DeleteChange(target=_to_target(item.target))
        case _:
            assert_never(item)


def _to_target(target: EntryTargetInput) -> EntryTarget:
    """対象の指定の入力を変える。"""
    return EntryTarget(wrong=target.wrong, position=target.position)
