"""features/correction/schemas.py（to_changes・ChangeInput）の単体テスト。"""

from __future__ import annotations

import pytest
from pydantic import TypeAdapter, ValidationError


def test_to_changes() -> None:
    """3 種類の入力を同じ並びの変更にする（正常系）。"""
    from voice_paste.features.correction.schemas import (
        AddChangeInput,
        DeleteChangeInput,
        EntrySetInput,
        EntryTargetInput,
        UpdateChangeInput,
        to_changes,
    )
    from voice_paste.features.correction.types import (
        AddChange,
        DeleteChange,
        EntryTarget,
        UpdateChange,
    )

    # 準備
    inputs = [
        AddChangeInput(op="add", wrong="デブの位置", right="dev1"),
        UpdateChangeInput(
            op="update",
            target=EntryTargetInput(wrong="くろーど"),
            set=EntrySetInput(right="Claude Code"),
        ),
        DeleteChangeInput(op="delete", target=EntryTargetInput(wrong="浅いな", position=2)),
    ]

    # 実行
    changes = to_changes(inputs)

    # 検証
    assert changes == [
        AddChange(wrong="デブの位置", right="dev1", enabled=True),
        UpdateChange(
            target=EntryTarget(wrong="くろーど"), wrong=None, right="Claude Code", enabled=None
        ),
        DeleteChange(target=EntryTarget(wrong="浅いな", position=2)),
    ]


def test_change_input_when_unknown_key() -> None:
    """知らない項目を断る（異常系）。"""
    from voice_paste.features.correction.schemas import ChangeInput

    # 準備
    adapter: TypeAdapter[object] = TypeAdapter(ChangeInput)
    value = {"op": "add", "wrong": "デブの位置", "right": "dev1", "position": 1}

    # 実行・検証
    with pytest.raises(ValidationError, match="position"):
        adapter.validate_python(value)
