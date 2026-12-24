"""影響の確認を控える件数（glossary_check_kept）の非機能要件テスト。

本物の app を 127.0.0.1 で待ち受けさせ、影響の確認を決定値より 1 回多く呼び、最初と最後の確認の ID で書き込む。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    from tests.integration.glossary_helpers import GlossaryStack


def test_glossary_check_kept(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """控えが決定値を超えると、最も古い確認の ID から使用できなくなる（正常系）。"""
    # 準備
    stack = glossary_stack({"共通": [("くろーど", "Claude")]})

    # 実行
    check_ids = [
        stack.check_id("共通", [{"op": "add", "wrong": f"誤変換その{number}", "right": "x"}])
        for number in range(101)
    ]
    first = stack.apply(check_ids[0])
    last = stack.apply(check_ids[100])

    # 検証
    assert first.is_error is True
    assert last.is_error is False
    assert [entry.wrong for entry in stack.env.read("共通")] == ["くろーど", "誤変換その100"]
