"""影響の確認の応答時間（glossary_check_response_time）の非機能要件テスト。

本物の app を 127.0.0.1 で待ち受けさせ、1,280 字の履歴 1,000 件に対して、変更の件数の上限の変更を 5 回確認し、
接続してツールを呼んでから応答を受けるまでの時間を測る。
"""

from __future__ import annotations

import statistics
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    from tests.integration.glossary_helpers import GlossaryStack, ToolReply
    from tests.support.json_values import JsonInput

CALLS = 5
"""影響を確認する回数。"""

RESPONSE_LIMIT_SEC = 1.0
"""応答時間の中央値の決定値（秒）。"""

HISTORY_TEXT = "デブの位置を確認して今日は晴れ。" * 80
"""履歴 1 件の文字（1,280 字）。"""

CHANGES: list[JsonInput] = [
    {"op": "add", "wrong": "デブの位置", "right": "dev1"},
    {"op": "add", "wrong": "を確認して", "right": "をかくにんして"},
    {"op": "add", "wrong": "今日は晴れ", "right": "きょうははれ"},
    {"op": "add", "wrong": "して今日は", "right": "してきょうは"},
    {"op": "add", "wrong": "位置を確認", "right": "いちをかくにん"},
    {"op": "add", "wrong": "晴れ。デブ", "right": "はれ。デブ"},
]
"""変更の件数の上限（6 件）の、全ての履歴を置き換える追加。"""


def _timed_check(stack: GlossaryStack) -> tuple[ToolReply, float]:
    """影響を確認し、結果と、応答を受けるまでの秒数を返す。"""
    started = time.perf_counter()
    reply = stack.check("共通", CHANGES)
    return reply, time.perf_counter() - started


def test_glossary_check_response_time(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """上限いっぱいの履歴と変更の件数で、影響の確認が決定値以内に返る（正常系）。"""
    # 準備
    stack = glossary_stack({"共通": [("くろーど", "Claude")]})
    stack.add_histories("20261222", 1000, HISTORY_TEXT)
    assert len(HISTORY_TEXT) == 1280

    # 実行
    results = [_timed_check(stack) for _ in range(CALLS)]

    # 検証
    elapsed_list = [elapsed for _reply, elapsed in results]
    print(  # noqa: T201 測った値を実行の出力に残す
        f"glossary_check_response_time: n={len(elapsed_list)} "
        f"raw={[round(value, 2) for value in elapsed_list]} "
        f"median={statistics.median(elapsed_list):.2f} max={max(elapsed_list):.2f} sec"
    )
    assert [reply.is_error for reply, _elapsed in results] == [False] * CALLS
    assert statistics.median(elapsed_list) <= RESPONSE_LIMIT_SEC
