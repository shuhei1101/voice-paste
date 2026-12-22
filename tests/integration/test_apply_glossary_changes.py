"""確認した変更を用語集へ書き込む（MCP のツール apply_glossary_changes）の結合テスト。

本物の app を 127.0.0.1 の空きポートに立て、公式の MCP Python SDK のクライアントで呼ぶ。
"""

from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest

from tests.support.json_values import rows
from tests.unit.voice_paste.features.correction.helpers import make_entries

if TYPE_CHECKING:
    from collections.abc import Callable

    from tests.integration.glossary_helpers import GlossaryStack
    from tests.support.json_values import JsonInput
    from tests.unit.voice_paste.features.correction.helpers import Row

GLOSSARY: list[Row] = [("くろーど", "Claude"), ("浅いな", "assignee", False)]
"""使用中の「共通」の変換（1 つはオフ）。"""

ADDED: list[Row] = [*GLOSSARY, ("デブの位置", "dev1")]
"""追加を書き込んだ後の「共通」の変換。"""

ADD_DEV1: dict[str, JsonInput] = {"op": "add", "wrong": "デブの位置", "right": "dev1"}

CHECKS_KEPT = 100
"""影響の確認を控える件数の決定値。"""


def test_normal(
    glossary_stack: Callable[..., GlossaryStack], caplog: pytest.LogCaptureFixture
) -> None:
    """確認した変更を用語集へ書き込み、次の補正から適用する（正常系）。"""
    # 準備
    caplog.set_level(logging.INFO)
    stack = glossary_stack({"共通": GLOSSARY})
    checked = stack.check("共通", [ADD_DEV1]).data
    [checked_change] = rows(checked, "changes")

    # 実行
    reply = stack.apply(str(checked["check_id"]))

    # 検証
    assert reply.data == {
        "glossary": "共通",
        "applies_to_next_transcription": True,
        "changes": [
            {
                "op": "add",
                "before": checked_change["before"],
                "after": checked_change["after"],
            }
        ],
    }
    assert stack.env.read("共通") == make_entries(ADDED)
    assert stack.correct("デブの位置を確認して") == "dev1を確認して"
    assert "Claude Code から用語集を書き込んだ（共通・1 件）" in caplog.text


def test_normal_when_multiple_changes(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """追加・修正・削除を 1 回の置き換えで書き込む（正常系）。"""
    # 準備
    stack = glossary_stack(
        {"共通": [("くろーど", "クロード"), ("えーっと", ""), ("ぎっとはぶ", "GitHub")]}
    )
    check_id = stack.check_id(
        "共通",
        [
            {"op": "update", "target": {"wrong": "くろーど"}, "set": {"right": "Claude"}},
            {"op": "delete", "target": {"wrong": "えーっと"}},
            ADD_DEV1,
            {"op": "add", "wrong": "エリアス", "right": "alias"},
        ],
    )

    # 実行
    with pytest.MonkeyPatch.context() as patch:
        replace = MagicMock(side_effect=os.replace)
        patch.setattr(os, "replace", replace)
        reply = stack.apply(check_id)

    # 検証
    assert len(rows(reply.data, "changes")) == 4
    assert replace.call_count == 1
    assert stack.env.read("共通") == make_entries(
        [
            ("くろーど", "Claude"),
            ("ぎっとはぶ", "GitHub"),
            ("デブの位置", "dev1"),
            ("エリアス", "alias"),
        ]
    )


def test_error_when_not_confirmed(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """user_confirmed が true でない書き込みを断る（異常系）。"""
    # 準備
    stack = glossary_stack({"共通": GLOSSARY})
    check_id = stack.check_id("共通", [ADD_DEV1])
    before = stack.env.path("共通").read_bytes()

    # 実行
    reply = stack.apply(check_id, user_confirmed=False)

    # 検証
    assert reply.is_error is True
    assert "影響の確認結果をユーザーに示し、書き込んでよいと確認を取ってから" in reply.text
    assert stack.env.path("共通").read_bytes() == before

    # 実行・検証: 確認を示して呼び直すと書き込める
    assert stack.apply(check_id).is_error is False
    assert stack.env.read("共通") == make_entries(ADDED)


def _unknown_id(_stack: GlossaryStack) -> str:
    """発行していない ID を返す。"""
    return "unknown"


def _used_id(stack: GlossaryStack) -> str:
    """1 回書き込んだ ID を返す。"""
    check_id = stack.check_id("共通", [ADD_DEV1])
    assert stack.apply(check_id).is_error is False
    return check_id


def _discarded_id(stack: GlossaryStack) -> str:
    """控えの件数を超えて捨てられた ID を返す。"""
    check_id = stack.check_id("共通", [ADD_DEV1])
    edit = stack.env.deps.checks.get(check_id)
    assert edit is not None
    # 1 件ずつ接続して呼ぶと長くかかるため、同じ控えへ決定値の件数を直接足す
    for _ in range(CHECKS_KEPT):
        stack.env.deps.checks.add(edit)
    return check_id


@pytest.mark.parametrize(
    "make_id",
    [
        pytest.param(_unknown_id, id="unknown"),
        pytest.param(_used_id, id="used"),
        pytest.param(_discarded_id, id="discarded"),
    ],
)
def test_error_when_check_id_invalid(
    glossary_stack: Callable[..., GlossaryStack], make_id: Callable[[GlossaryStack], str]
) -> None:
    """控えの無い check_id を断る（異常系）。"""
    # 準備
    stack = glossary_stack({"共通": GLOSSARY})
    check_id = make_id(stack)
    before = stack.env.path("共通").read_bytes()

    # 実行
    reply = stack.apply(check_id)

    # 検証
    assert reply.is_error is True
    assert "影響の確認からやり直してください" in reply.text
    assert stack.env.path("共通").read_bytes() == before


def _read_files(stack: GlossaryStack) -> dict[str, bytes]:
    """用語集のファイルの中身を、用語集の名前ごとに返す。"""
    return {name: stack.env.path(name).read_bytes() for name in ("共通", "会議")}


def _change_target(stack: GlossaryStack) -> None:
    """書き込む用語集の変換を変える。"""
    stack.env.write("共通", [("くろーど", "クロード")])


def _change_other(stack: GlossaryStack) -> None:
    """使用中の別の用語集の変換を変える。"""
    stack.env.write("会議", [("アジェンだ", "agenda")])


def _change_preset(stack: GlossaryStack) -> None:
    """選んでいるプリセットを変える。"""
    stack.env.use_preset("会議用")


def _delete_glossary(stack: GlossaryStack) -> None:
    """設定の一覧から、書き込む用語集を削除する。"""
    settings = stack.env.settings
    stack.env.settings = settings.model_copy(
        update={"glossaries": [item for item in settings.glossaries if item.name != "共通"]}
    )


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(_change_target, id="target_rows"),
        pytest.param(_change_other, id="other_rows"),
        pytest.param(_change_preset, id="preset"),
        pytest.param(_delete_glossary, id="glossary_deleted"),
    ],
)
def test_error_when_glossary_changed(
    glossary_stack: Callable[..., GlossaryStack], change: Callable[[GlossaryStack], None]
) -> None:
    """確認に使用した中身が変わっていれば断る（異常系）。"""
    # 準備
    stack = glossary_stack(
        {"共通": GLOSSARY, "会議": []}, {"既定": ["共通", "会議"], "会議用": ["共通"]}
    )
    check_id = stack.check_id("共通", [ADD_DEV1])
    change(stack)
    before = _read_files(stack)

    # 実行
    reply = stack.apply(check_id)

    # 検証: 追加しようとした変換が無く、確認の後の変更が残っている
    assert reply.is_error is True
    assert "変わったため" in reply.text
    assert "影響の確認からやり直してください" in reply.text
    assert _read_files(stack) == before


def test_error_when_settings_open(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """設定画面を開いている間の書き込みを断る（異常系）。"""
    # 準備
    stack = glossary_stack({"共通": GLOSSARY})
    check_id = stack.check_id("共通", [ADD_DEV1])
    before = stack.env.path("共通").read_bytes()
    stack.env.deps.edit_gate.open_settings()

    # 実行
    reply = stack.apply(check_id)

    # 検証
    assert reply.is_error is True
    assert "設定画面を閉じてから、同じ check_id で呼び直してください" in reply.text
    assert stack.env.path("共通").read_bytes() == before

    # 実行・検証: 設定画面を閉じた後に、同じ check_id で書き込める
    stack.env.deps.edit_gate.close_settings()
    assert stack.apply(check_id).is_error is False
    assert stack.env.read("共通") == make_entries(ADDED)


def test_error_when_write_failed(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """書き込みの失敗を返却し、元の中身を保つ（異常系）。"""
    # 準備
    stack = glossary_stack({"共通": GLOSSARY})
    check_id = stack.check_id("共通", [ADD_DEV1])
    path = stack.env.path("共通")
    before = path.read_bytes()

    # 実行: 用語集のファイルの置き換えを失敗させる
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(os, "replace", MagicMock(side_effect=OSError("アクセスが拒否されました")))
        reply = stack.apply(check_id)

    # 検証
    assert reply.is_error is True
    assert "アクセスが拒否されました" in reply.text
    assert path.read_bytes() == before
    assert list(path.parent.iterdir()) == [path]

    # 実行・検証: 失敗の原因を除いた後に、同じ check_id で書き込める
    assert stack.apply(check_id).is_error is False
    assert stack.env.read("共通") == make_entries(ADDED)
