"""影響の確認結果に入れる例の件数（glossary_check_example_limit）の非機能要件テスト。

本物の app を 127.0.0.1 で待ち受けさせ、誤変換を含む履歴を決定値より 1 件多く配置して、MCP のツール check_glossary_changes を呼ぶ。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests.support.json_values import rows

if TYPE_CHECKING:
    from collections.abc import Callable

    from tests.integration.glossary_helpers import GlossaryStack


def test_glossary_check_example_limit(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """変更ごとの例が決定値までになり、総数は全件になる（正常系）。"""
    # 準備
    stack = glossary_stack({"共通": [("くろーど", "Claude")]})
    stack.add_histories("20261222", 4, "デブの位置を開いて")

    # 実行
    reply = stack.check("共通", [{"op": "add", "wrong": "デブの位置", "right": "dev1"}])

    # 検証
    [change] = rows(reply.data, "changes")
    assert [example["recorded_at"] for example in rows(change, "examples")] == [
        "2026-12-22T00:00:03",
        "2026-12-22T00:00:02",
        "2026-12-22T00:00:01",
    ]
    assert change["affected_count"] == 4
