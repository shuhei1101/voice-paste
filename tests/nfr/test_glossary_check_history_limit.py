"""影響の確認で参照する履歴の件数（glossary_check_history_limit）の非機能要件テスト。

本物の app を 127.0.0.1 で待ち受けさせ、決定値より 1 件多い履歴を配置して、MCP のツール check_glossary_changes を呼ぶ。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests.support.json_values import at

if TYPE_CHECKING:
    from collections.abc import Callable

    from tests.integration.glossary_helpers import GlossaryStack


def test_glossary_check_history_limit(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """決定値を超える履歴は、新しい順に決定値の件数だけ確認する（正常系）。"""
    # 準備: 最も古い 1 件だけが誤変換を含む
    stack = glossary_stack({"共通": [("くろーど", "Claude")]})
    stack.add_history("20261221000000", "デブの位置を開いて")
    stack.add_histories("20261222", 1000, "今日は晴れ")

    # 実行
    reply = stack.check("共通", [{"op": "add", "wrong": "デブの位置", "right": "dev1"}])

    # 検証
    assert at(reply.data, "history", "checked_count") == 1000
    assert at(reply.data, "history", "truncated") is True
    assert at(reply.data, "changes", 0, "affected_count") == 0
