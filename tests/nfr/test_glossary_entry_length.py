"""誤変換と正しい表記の長さ（glossary_entry_length）の非機能要件テスト。

本物の app を 127.0.0.1 で待ち受けさせ、決定値の長さと 1 字長い変換の追加を、MCP のツール check_glossary_changes で確認する。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    from tests.integration.glossary_helpers import GlossaryStack


def test_glossary_entry_length(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """決定値の長さまでの変換を受け付ける（正常系）。"""
    # 準備
    stack = glossary_stack({"共通": [("くろーど", "Claude")]})

    # 実行
    both_50 = stack.check("共通", [{"op": "add", "wrong": "あ" * 50, "right": "い" * 50}])
    wrong_51 = stack.check("共通", [{"op": "add", "wrong": "あ" * 51, "right": "い"}])
    right_51 = stack.check("共通", [{"op": "add", "wrong": "あ", "right": "い" * 51}])

    # 検証
    assert both_50.is_error is False
    assert wrong_51.is_error is True
    assert "50 字まで" in wrong_51.text
    assert right_51.is_error is True
    assert "50 字まで" in right_51.text
