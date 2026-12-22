"""変換を検索する（MCP のツール search_glossary_entries）の結合テスト。

本物の app を 127.0.0.1 の空きポートに立て、公式の MCP Python SDK のクライアントで呼ぶ。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests.support.json_values import rows

if TYPE_CHECKING:
    from collections.abc import Callable

    from tests.integration.glossary_helpers import GlossaryStack

GLOSSARIES = {
    "共通": [("くろーど", "Claude"), ("エリアス", "alias"), ("浅いな", "assignee", False)],
    "会議": [("アジェンだ", "agenda")],
}
"""「共通」に 3 つ（1 つはオフ）、「会議」に 1 つの変換を持つ用語集。"""


def test_normal(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """大文字小文字を区別せずに、オフの変換も含めて返却する（正常系）。"""
    # 準備
    stack = glossary_stack(GLOSSARIES)

    # 実行
    reply = stack.call("search_glossary_entries", {"query": "As", "format": "json"})

    # 検証
    assert reply.data == {
        "entries": [
            {
                "glossary": "共通",
                "position": 2,
                "wrong": "エリアス",
                "right": "alias",
                "enabled": True,
            },
            {
                "glossary": "共通",
                "position": 3,
                "wrong": "浅いな",
                "right": "assignee",
                "enabled": False,
            },
        ],
        "total": 2,
        "next_cursor": None,
        "skipped_glossaries": [],
    }


def test_normal_when_long_entries(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """結果の文字数の上限で、limit より前で区切る（正常系）。"""
    # 準備: 正しい表記が 5,000 字の変換を 5 つ
    long_right = "x" * 5000
    stack = glossary_stack(
        {
            "共通": [
                ("変換1", long_right),
                ("変換2", long_right),
                ("変換3", long_right),
                ("変換4", long_right),
                ("変換5", long_right),
            ]
        }
    )
    arguments = {"glossary": "共通", "limit": 5, "format": "json"}

    # 実行
    first = stack.call("search_glossary_entries", arguments)
    second = stack.call(
        "search_glossary_entries", {**arguments, "cursor": str(first.data["next_cursor"])}
    )

    # 検証: 項目名を含めて 20,000 字に収まる 3 件で区切り、続きで残りの 2 件が返る
    assert [entry["wrong"] for entry in rows(first.data, "entries")] == ["変換1", "変換2", "変換3"]
    assert first.data["total"] == 5
    assert len(first.text) <= 20000
    assert [entry["wrong"] for entry in rows(second.data, "entries")] == ["変換4", "変換5"]
    assert second.data["next_cursor"] is None


def test_normal_when_no_match(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """該当する変換が無ければ 0 件を返却する（正常系）。"""
    # 準備
    stack = glossary_stack(GLOSSARIES)

    # 実行
    reply = stack.call("search_glossary_entries", {"query": "無い言葉", "format": "json"})

    # 検証
    assert reply.data["entries"] == []
    assert reply.data["total"] == 0


def test_normal_when_paginated(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """件数の上限を超えた分を、next_cursor で続きから返却する（正常系）。"""
    # 準備
    stack = glossary_stack(
        {"共通": [("あ", "1"), ("い", "2"), ("う", "3"), ("え", "4"), ("お", "5")]}
    )
    arguments = {"glossary": "共通", "limit": 2, "format": "json"}

    # 実行
    first = stack.call("search_glossary_entries", arguments).data
    second = stack.call(
        "search_glossary_entries", {**arguments, "cursor": str(first["next_cursor"])}
    ).data
    third = stack.call(
        "search_glossary_entries", {**arguments, "cursor": str(second["next_cursor"])}
    ).data

    # 検証
    assert [entry["position"] for entry in rows(first, "entries")] == [1, 2]
    assert [entry["position"] for entry in rows(second, "entries")] == [3, 4]
    assert [entry["position"] for entry in rows(third, "entries")] == [5]
    assert third["next_cursor"] is None
    assert (first["total"], second["total"], third["total"]) == (5, 5, 5)


def test_normal_when_unreadable_glossary_exists(
    glossary_stack: Callable[..., GlossaryStack],
) -> None:
    """読み込めない用語集を飛ばし、名前と理由を添える（正常系）。"""
    # 準備
    stack = glossary_stack({"共通": [("くろーど", "Claude")], "壊れた表": None})

    # 実行
    reply = stack.call("search_glossary_entries", {"format": "json"})

    # 検証
    assert [entry["wrong"] for entry in rows(reply.data, "entries")] == ["くろーど"]
    assert reply.data["skipped_glossaries"] == [
        {"name": "壊れた表", "reason": "見出しに「誤変換」「正しい表記」の列がありません"}
    ]


def test_error_when_glossary_not_found(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """一覧に無い用語集の名前を断る（異常系）。"""
    # 準備
    stack = glossary_stack(GLOSSARIES)

    # 実行
    reply = stack.call("search_glossary_entries", {"glossary": "無い用語集"})

    # 検証
    assert reply.is_error is True
    assert "共通、会議" in reply.text


def test_error_when_cursor_invalid(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """このツールが返却していない cursor を断る（異常系）。"""
    # 準備
    stack = glossary_stack(GLOSSARIES)

    # 実行
    reply = stack.call("search_glossary_entries", {"cursor": "abc"})

    # 検証
    assert reply.is_error is True
    assert "cursor を省いて" in reply.text
