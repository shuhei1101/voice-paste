"""短い変換元とみなす文字数（glossary_short_wrong_length）の非機能要件テスト。

本物の app を 127.0.0.1 で待ち受けさせ、決定値の文字数と 1 字長い誤変換の追加を、MCP のツール check_glossary_changes で確認する。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests.support.json_values import rows

if TYPE_CHECKING:
    from collections.abc import Callable

    from tests.integration.glossary_helpers import GlossaryStack


def test_glossary_short_wrong_length(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """決定値の文字数までの誤変換に警告が付く（正常系）。"""
    # 準備
    stack = glossary_stack({"共通": [("くろーど", "Claude")]})

    # 実行
    four_chars = stack.check("共通", [{"op": "add", "wrong": "あさいな", "right": "assignee"}])
    five_chars = stack.check("共通", [{"op": "add", "wrong": "デブの位置", "right": "dev1"}])

    # 検証
    assert [warning["kind"] for warning in rows(four_chars.data, "warnings")] == ["short_wrong"]
    assert rows(five_chars.data, "warnings") == []
