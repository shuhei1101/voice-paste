"""1 回の依頼で扱う変換の件数（glossary_changes_per_request）の非機能要件テスト。

本物の app を 127.0.0.1 で待ち受けさせ、変更 1 件ごとに 5 種類の警告と 3 件の例が付く、最も長くなる結果の文字数を調べる。
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from tests.support.json_values import rows

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from tests.integration.glossary_helpers import GlossaryStack
    from tests.support.json_values import JsonInput
    from tests.unit.voice_paste.features.correction.helpers import Row

CHANGES_LIMIT = 6
"""1 回の依頼で受け付ける変更の件数の決定値。"""

RESULT_MAX_CHARS = 20_000
"""結果の文字数の上限。"""

ENTRY_CHARS = 50
"""誤変換と正しい表記の長さ（1 件の変更が受け付ける上限）。"""


CONTEXT = "え" * 20
"""履歴の、置き換わる箇所の前と後ろに置く文字（例に含める長さ）。"""


def _text(label: str, number: int) -> str:
    """label と番号で始まる、上限の長さの文字を作る。"""
    return f"{label}{number}".ljust(ENTRY_CHARS, "あ")


def _entries_before(count: int) -> list[Row]:
    """修正する変換より先に並ぶ変換（同じ誤変換・結果が誤変換になる変換・誤変換の一部を置き換える短い変換）を count 組作る。"""
    return [
        entry
        for number in range(count)
        for entry in (
            (_text("誤", number), _text("別", number)),
            (_text("前", number), _text("誤", number)),
            (_text("誤", number)[:-1], _text("短", number)),
        )
    ]


def _entries_after(count: int) -> list[Row]:
    """修正する変換より後に並ぶ変換（結果を置き換える変換・誤変換を含む長い変換）を count 組作る。"""
    return [
        entry
        for number in range(count)
        for entry in (
            (_text("正", number), _text("後", number)),
            (_text("誤", number) + "い", _text("長", number)),
        )
    ]


def _entries_to_update(count: int) -> list[Row]:
    """修正の対象にする、誤変換と正しい表記が上限の長さの変換を count 件作る。"""
    return [(_text("旧", number), _text("元", number)) for number in range(count)]


def _update_changes(count: int) -> Sequence[JsonInput]:
    """誤変換と正しい表記の両方を、上限の長さの文字に変える修正を count 件作る。"""
    return [
        {
            "op": "update",
            "target": {"wrong": _text("旧", number)},
            "set": {"wrong": _text("誤", number), "right": _text("正", number)},
        }
        for number in range(count)
    ]


def test_glossary_changes_per_request(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """決定値の件数までの変更を受け付け、最も長くなる結果が 20,000 字に収まる（正常系）。"""
    # 準備
    stack = glossary_stack(
        {
            "先": _entries_before(CHANGES_LIMIT),
            "共通": _entries_to_update(CHANGES_LIMIT + 1),
            "後": _entries_after(CHANGES_LIMIT),
        }
    )
    replaced = "".join(_text("誤", number) for number in range(CHANGES_LIMIT))
    stack.add_histories("20261222", 3, CONTEXT + replaced + CONTEXT)
    accepted = {"glossary": "共通", "changes": _update_changes(CHANGES_LIMIT)}

    # 実行
    as_markdown = stack.call("check_glossary_changes", {**accepted, "format": "markdown"})
    as_json = stack.call("check_glossary_changes", {**accepted, "format": "json"})
    rejected = stack.check("共通", _update_changes(CHANGES_LIMIT + 1))

    # 検証
    print(  # noqa: T201 測った値を実行の出力に残す
        f"glossary_changes_per_request: markdown={len(as_markdown.text)} json={len(as_json.text)} chars"
    )
    warnings = Counter(warning["kind"] for warning in rows(as_json.data, "warnings"))
    assert warnings == {
        "duplicate": 6,
        "replaces_result": 6,
        "result_replaced": 6,
        "shadowed": 6,
        "shadows_other": 6,
    }
    assert [len(rows(change, "examples")) for change in rows(as_json.data, "changes")] == [3] * 6
    assert as_markdown.is_error is False
    assert len(as_markdown.text) <= RESULT_MAX_CHARS
    assert len(as_json.text) <= RESULT_MAX_CHARS
    assert rejected.is_error is True
    assert "6 件まで" in rejected.text
