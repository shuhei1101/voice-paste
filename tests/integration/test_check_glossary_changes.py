"""変換の変更の影響を確認する（MCP のツール check_glossary_changes）の結合テスト。

本物の app を 127.0.0.1 の空きポートに立て、公式の MCP Python SDK のクライアントで呼ぶ。
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING

import pytest

from tests.support.json_values import at, rows

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from pydantic import JsonValue

    from tests.integration.glossary_helpers import GlossaryStack, ToolReply
    from tests.support.json_values import JsonInput
    from tests.unit.voice_paste.features.correction.helpers import Row

GLOSSARY: list[Row] = [("くろーど", "Claude"), ("浅いな", "assignee", False)]
"""使用中の「共通」の変換（1 つはオフ）。"""

ADD_DEV1: dict[str, JsonInput] = {"op": "add", "wrong": "デブの位置", "right": "dev1"}
"""警告の付かない追加。"""

UNREADABLE_REASON = "見出しに「誤変換」「正しい表記」の列がありません"

HISTORY_LIMIT = 1000
"""影響の確認で参照する履歴の件数の決定値。"""


def _add(wrong: str, right: str) -> dict[str, JsonInput]:
    """追加の変更を作る。"""
    return {"op": "add", "wrong": wrong, "right": right}


def _delete(wrong: str, position: int | None = None) -> dict[str, JsonInput]:
    """削除の変更を作る。"""
    return {"op": "delete", "target": {"wrong": wrong, "position": position}}


def _update(target: str, **values: JsonInput) -> dict[str, JsonInput]:
    """修正の変更を作る。"""
    return {"op": "update", "target": {"wrong": target}, "set": values}


def _warnings(reply: ToolReply, index: int = 0) -> dict[str, dict[str, JsonValue]]:
    """index 番目の変更の警告を、種類をキーにして返す。"""
    return {
        str(warning["kind"]): warning
        for warning in rows(reply.data, "warnings")
        if warning["change_index"] == index
    }


def _assert_rejected(stack: GlossaryStack, reply: ToolReply, name: str, before: bytes) -> None:
    """結果が失敗で、確認の ID が無く、用語集のファイルが変わっていないことを確かめる。"""
    assert reply.is_error is True
    assert reply.structured is None
    assert "check_id" not in reply.text
    assert stack.env.path(name).read_bytes() == before


def test_normal(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """書き込まずに、履歴で置き換わる箇所と確認の ID を返却する（正常系）。"""
    # 準備
    stack = glossary_stack({"共通": GLOSSARY})
    stack.add_history("20261221091244", "デブの位置を開いて")
    stack.add_history("20261222100000", "今日は晴れ")
    stack.add_history("20261222140509", "デブの位置を確認して")
    path = stack.env.path("共通")
    before = (path.read_bytes(), path.stat().st_mtime_ns)

    # 実行
    reply = stack.check("共通", [ADD_DEV1])

    # 検証
    assert reply.data["check_id"]
    assert reply.data["changes"] == [
        {
            "op": "add",
            "before": None,
            "after": {"position": 3, "wrong": "デブの位置", "right": "dev1", "enabled": True},
            "history_check": "checked",
            "affected_count": 2,
            "examples": [
                {
                    "recorded_at": "2026-12-22T14:05:09",
                    "before": "デブの位置を確認して",
                    "after": "dev1を確認して",
                },
                {
                    "recorded_at": "2026-12-21T09:12:44",
                    "before": "デブの位置を開いて",
                    "after": "dev1を開いて",
                },
            ],
        }
    ]
    assert reply.data["history"] == {
        "checked_count": 3,
        "oldest_at": "2026-12-21T09:12:44",
        "newest_at": "2026-12-22T14:05:09",
        "truncated": False,
    }
    assert reply.data["warnings"] == []
    assert reply.data["applies_to_next_transcription"] is True
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before


def test_normal_when_short_wrong(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """決定値以下の長さの誤変換に警告を付ける（正常系）。"""
    # 準備
    stack = glossary_stack({"共通": GLOSSARY})

    # 実行: 4 字と 5 字の追加
    reply = stack.check("共通", [_add("えりあす", "alias"), ADD_DEV1])

    # 検証
    [warning] = rows(reply.data, "warnings")
    assert (warning["kind"], warning["change_index"]) == ("short_wrong", 0)
    assert "前後の言葉を含めた長い言い回し" in str(warning["message"])


@pytest.mark.parametrize(
    ("change", "kind", "related", "is_effective", "final_text"),
    [
        pytest.param(
            _add("アジェンだ", "議題"),
            "duplicate",
            {"glossary": "会議", "position": 1, "wrong": "アジェンだ", "right": "agenda"},
            True,
            None,
            id="duplicate",
        ),
        pytest.param(
            _add("クロード", "Claude"),
            "replaces_result",
            {"glossary": "共通", "position": 1, "wrong": "くろーど", "right": "クロード"},
            None,
            "Claude",
            id="replaces_result",
        ),
        pytest.param(
            _add("あじぇんだ", "アジェンだ"),
            "result_replaced",
            {"glossary": "会議", "position": 1, "wrong": "アジェンだ", "right": "agenda"},
            None,
            "agenda",
            id="result_replaced",
        ),
        pytest.param(_add("えーっと", ""), "deletes_text", None, None, None, id="deletes_text"),
    ],
)
def test_normal_when_related_entries(
    glossary_stack: Callable[..., GlossaryStack],
    change: dict[str, JsonInput],
    kind: str,
    related: dict[str, JsonInput] | None,
    is_effective: bool | None,  # noqa: FBT001 parametrize が名前で渡す
    final_text: str | None,
) -> None:
    """ほかの変換との関係と、誤変換を削除することに警告を付ける（正常系）。"""
    # 準備
    stack = glossary_stack({"共通": [("くろーど", "クロード")], "会議": [("アジェンだ", "agenda")]})

    # 実行
    reply = stack.check("共通", [change])

    # 検証
    warning = _warnings(reply)[kind]
    assert warning["related"] == related
    assert warning["is_effective"] is is_effective
    assert warning["final_text"] == final_text


@pytest.mark.parametrize(
    ("changes", "index", "expected"),
    [
        pytest.param(
            [ADD_DEV1], 0, {"shadowed": ("デブ", "devの位置", "後に追加し直す")}, id="shadowed"
        ),
        pytest.param(
            [_add("浅いな", "assignee")],
            0,
            {"shadows_other": ("浅いなの一覧", "assigneeの一覧", "適用されなくなります")},
            id="shadows_other",
        ),
        pytest.param([_delete("デブ"), ADD_DEV1, _add("デブ", "dev")], 1, {}, id="reordered_long"),
        pytest.param([_delete("デブ"), ADD_DEV1, _add("デブ", "dev")], 2, {}, id="reordered_short"),
    ],
)
def test_normal_when_shorter_entry_precedes(
    glossary_stack: Callable[..., GlossaryStack],
    changes: Sequence[JsonInput],
    index: int,
    expected: dict[str, tuple[str, str, str]],
) -> None:
    """登録しても適用されない変換と、既存の変換を適用されなくする変換を警告する（正常系）。"""
    # 準備
    stack = glossary_stack(
        {"共通": [("デブ", "dev")], "会議": [("浅いなの一覧", "assignee の一覧")]}
    )

    # 実行
    warnings = _warnings(stack.check("共通", changes), index)

    # 検証
    found = {kind: warnings[kind] for kind in ("shadowed", "shadows_other") if kind in warnings}
    assert {
        kind: (at(warning, "related", "wrong"), warning["final_text"])
        for kind, warning in found.items()
    } == {kind: (wrong, final_text) for kind, (wrong, final_text, _message) in expected.items()}
    assert all(
        message in str(found[kind]["message"]) for kind, (*_rest, message) in expected.items()
    )


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        pytest.param([_delete("くろーど"), _add("くろーど", "Claude")], [], id="delete_and_add"),
        pytest.param([_update("くろーど", right="Claude")], [], id="right_changed"),
        pytest.param(
            [_add("あじぇんだ", "アジェンだ"), _add("アジェンだ", "agenda")],
            [("result_replaced", 0, "アジェンだ", "agenda")],
            id="chained_additions",
        ),
    ],
)
def test_normal_when_changes_related_each_other(
    glossary_stack: Callable[..., GlossaryStack],
    changes: Sequence[JsonInput],
    expected: list[tuple[str, int, str, str]],
) -> None:
    """重複と連鎖を、全ての変更を適用した後の並びで判定する（正常系）。"""
    # 準備
    stack = glossary_stack({"共通": [("くろーど", "クロード")]})

    # 実行
    reply = stack.check("共通", changes)

    # 検証
    warnings = rows(reply.data, "warnings")
    assert [
        (item["kind"], item["change_index"], at(item, "related", "wrong"), item["final_text"])
        for item in warnings
        if item["kind"] in ("duplicate", "result_replaced")
    ] == expected


def test_normal_when_update_and_delete(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """変更の前と後を返却し、履歴から確認できない変更を区別する（正常系）。"""
    # 準備
    stack = glossary_stack(
        {
            "共通": [
                ("くろーど", "クロード"),
                ("ぎっとはぶ", "GitHub"),
                ("えーっと", ""),
                ("アジェンだ", "agenda"),
            ]
        }
    )
    stack.add_history("20261222140509", "あじぇんだを作って")

    # 実行
    reply = stack.check(
        "共通",
        [
            _update("くろーど", right="Claude"),
            _update("ぎっとはぶ", enabled=False),
            _delete("えーっと"),
            _update("アジェンだ", wrong="あじぇんだ"),
        ],
    )

    # 検証
    changes = rows(reply.data, "changes")
    assert [change["op"] for change in changes] == ["update", "update", "delete", "update"]
    assert [change["before"] for change in changes] == [
        {"position": 1, "wrong": "くろーど", "right": "クロード", "enabled": True},
        {"position": 2, "wrong": "ぎっとはぶ", "right": "GitHub", "enabled": True},
        {"position": 3, "wrong": "えーっと", "right": "", "enabled": True},
        {"position": 4, "wrong": "アジェンだ", "right": "agenda", "enabled": True},
    ]
    assert [change["after"] for change in changes] == [
        {"position": 1, "wrong": "くろーど", "right": "Claude", "enabled": True},
        {"position": 2, "wrong": "ぎっとはぶ", "right": "GitHub", "enabled": False},
        None,
        {"position": 3, "wrong": "あじぇんだ", "right": "agenda", "enabled": True},
    ]
    assert [(change["history_check"], change["affected_count"]) for change in changes] == [
        ("unavailable", None),
        ("unavailable", None),
        ("unavailable", None),
        ("partial", 1),
    ]


def test_normal_when_no_history(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """確認した履歴が 0 件であることを、置き換わる箇所が無いことと区別する（正常系）。"""
    # 準備
    stack = glossary_stack({"共通": GLOSSARY})

    # 実行
    reply = stack.check("共通", [ADD_DEV1])

    # 検証
    assert reply.data["history"] == {
        "checked_count": 0,
        "oldest_at": None,
        "newest_at": None,
        "truncated": False,
    }
    [change] = rows(reply.data, "changes")
    assert (change["history_check"], change["affected_count"]) == ("unavailable", None)
    assert reply.data["check_id"]


def test_normal_when_history_exceeds_limit(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """新しい履歴から決定値の件数だけを確認する（正常系）。"""
    # 準備: 決定値より 1 件多い履歴のうち、最も古い 1 件だけに誤変換を入れる
    stack = glossary_stack({"共通": GLOSSARY})
    stack.add_history("20261221000000", "デブの位置を開いて")
    newer = datetime(2026, 12, 22)  # noqa: DTZ001 履歴の日時は端末の時刻で、タイムゾーンを持たない
    for index in range(HISTORY_LIMIT):
        stack.add_history((newer + timedelta(seconds=index)).strftime("%Y%m%d%H%M%S"), "今日は晴れ")

    # 実行
    reply = stack.check("共通", [ADD_DEV1])

    # 検証
    assert at(reply.data, "history", "checked_count") == HISTORY_LIMIT
    assert at(reply.data, "history", "truncated") is True
    assert at(reply.data, "changes", 0, "affected_count") == 0


def test_normal_when_glossary_not_in_use(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """補正に適用されないことを返却する（正常系）。"""
    # 準備
    stack = glossary_stack({"共通": GLOSSARY, "会議": []}, {"既定": ["共通"], "会議用": ["会議"]})

    # 実行
    reply = stack.check("会議", [ADD_DEV1])

    # 検証
    assert reply.data["applies_to_next_transcription"] is False
    [warning] = rows(reply.data, "warnings")
    assert (warning["kind"], warning["change_index"]) == ("not_in_use", None)
    assert "共通" in str(warning["message"])


def test_normal_when_other_glossary_unreadable(
    glossary_stack: Callable[..., GlossaryStack],
) -> None:
    """補正と同じく飛ばして確認を続ける（正常系）。"""
    # 準備
    stack = glossary_stack({"共通": GLOSSARY, "壊れた表": None})

    # 実行
    reply = stack.check("共通", [ADD_DEV1])

    # 検証
    assert reply.data["check_id"]
    assert reply.data["skipped_glossaries"] == [{"name": "壊れた表", "reason": UNREADABLE_REASON}]


def test_error_when_glossary_not_found(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """一覧に無い用語集の名前を断る（異常系）。"""
    # 準備
    stack = glossary_stack({"共通": GLOSSARY})
    before = stack.env.path("共通").read_bytes()

    # 実行
    reply = stack.check("無い用語集", [ADD_DEV1])

    # 検証
    _assert_rejected(stack, reply, "共通", before)
    assert "「無い用語集」がありません" in reply.text
    assert "共通" in reply.text


def test_error_when_glossary_unreadable(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """読み込めない用語集への変更を断る（異常系）。"""
    # 準備
    stack = glossary_stack({"共通": GLOSSARY, "壊れた表": None})
    before = stack.env.path("壊れた表").read_bytes()

    # 実行
    reply = stack.check("壊れた表", [ADD_DEV1])

    # 検証
    _assert_rejected(stack, reply, "壊れた表", before)
    assert "壊れた表" in reply.text
    assert UNREADABLE_REASON in reply.text


@pytest.mark.parametrize(
    ("change", "message"),
    [
        pytest.param(_update("無い変換", right="x"), "の変換がありません", id="update"),
        pytest.param(_delete("無い変換"), "の変換がありません", id="delete"),
        pytest.param(
            _delete("くろーど", 2), "2 行目の誤変換は「くろーど」ではありません", id="position"
        ),
    ],
)
def test_error_when_entry_not_found(
    glossary_stack: Callable[..., GlossaryStack], change: dict[str, JsonInput], message: str
) -> None:
    """該当する変換が無い修正・削除を断る（異常系）。"""
    # 準備
    stack = glossary_stack({"共通": GLOSSARY})
    before = stack.env.path("共通").read_bytes()

    # 実行
    reply = stack.check("共通", [change])

    # 検証
    _assert_rejected(stack, reply, "共通", before)
    assert "changes[0]" in reply.text
    assert message in reply.text


def test_error_when_entry_ambiguous(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """同じ誤変換の変換が 2 つ以上ある場合に、position の無い指定を断る（異常系）。"""
    # 準備
    stack = glossary_stack({"共通": [("くろーど", "Claude"), ("くろーど", "クロード")]})
    before = stack.env.path("共通").read_bytes()

    # 実行
    reply = stack.check("共通", [_delete("くろーど")])

    # 検証
    _assert_rejected(stack, reply, "共通", before)
    assert "position 1（正しい表記「Claude」）" in reply.text
    assert "position 2（正しい表記「クロード」）" in reply.text


@pytest.mark.parametrize(
    ("changes", "index", "message"),
    [
        pytest.param([_add(" ", "x")], 1, "誤変換が空", id="blank_wrong"),
        pytest.param([_add("くろ\nーど", "x")], 1, "改行", id="line_break"),
        pytest.param([_add("Claude", "Claude")], 1, "同じ", id="same_as_right"),
        pytest.param([_add("あ" * 51, "x")], 1, "50 字まで", id="too_long"),
        pytest.param([_update("くろーど")], 1, "変わる項目がありません", id="nothing_changed"),
        pytest.param(
            [_update("くろーど", right="x"), _delete("くろーど")],
            2,
            "同じ変換への変更が 2 つ",
            id="same_entry_twice",
        ),
    ],
)
def test_error_when_change_invalid(
    glossary_stack: Callable[..., GlossaryStack],
    changes: list[JsonInput],
    index: int,
    message: str,
) -> None:
    """補正に使用できない変換を断る（異常系）。"""
    # 準備
    stack = glossary_stack({"共通": GLOSSARY})
    before = stack.env.path("共通").read_bytes()

    # 実行: 正しい追加を 1 つ、同じ依頼に含める
    reply = stack.check("共通", [ADD_DEV1, *changes])

    # 検証
    _assert_rejected(stack, reply, "共通", before)
    assert f"changes[{index}]" in reply.text
    assert message in reply.text


@pytest.mark.parametrize("count", [pytest.param(0, id="empty"), pytest.param(8, id="too_many")])
def test_error_when_too_many_changes(
    glossary_stack: Callable[..., GlossaryStack], count: int
) -> None:
    """0 件か、上限より多い変更を断る（異常系）。"""
    # 準備
    stack = glossary_stack({"共通": GLOSSARY})
    before = stack.env.path("共通").read_bytes()

    # 実行
    reply = stack.check("共通", [_add(f"誤変換その{number}", "x") for number in range(count)])

    # 検証
    _assert_rejected(stack, reply, "共通", before)
    assert "7 件まで" in reply.text
