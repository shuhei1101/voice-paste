"""設定の YAML・JSON を素の値にした入れ子の dict・list（pydantic の JsonValue）を、キーと添字でたどる補助。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pydantic import JsonValue

type JsonInput = Mapping[str, JsonInput] | Sequence[JsonInput] | str | int | float | bool | None
"""テストが書く JSON の値。読み取り専用の Mapping・Sequence で受け、要素の型が狭い dict・list のリテラルも渡せる。"""


def to_json(value: JsonInput) -> JsonValue:
    """テストが書いた JSON の値を、素の dict・list の JsonValue にしたコピーを返す。"""
    # 文字列は Sequence でもあるため先に見る
    if isinstance(value, str) or value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, Mapping):
        return to_json_mapping(value)
    return [to_json(item) for item in value]


def to_json_mapping(value: Mapping[str, JsonInput]) -> dict[str, JsonValue]:
    """テストが書いた JSON の表を、素の dict にしたコピーを返す。"""
    return {key: to_json(item) for key, item in value.items()}


def at(value: Mapping[str, JsonValue], first: str, *rest: str | int) -> JsonValue:
    """入れ子の dict・list を、キーと添字の並びでたどった値を返す。途中の型が合わなければ AssertionError。"""
    current: JsonValue = value[first]
    for step in rest:
        # 添字: 一覧の要素へ進む
        if isinstance(step, int):
            assert isinstance(current, list), f"{step} の前が一覧でない（{current!r}）"
            current = current[step]
        # キー: 表の値へ進む
        else:
            assert isinstance(current, dict), f"{step} の前が表でない（{current!r}）"
            current = current[step]
    return current


def table(value: Mapping[str, JsonValue], first: str, *rest: str | int) -> dict[str, JsonValue]:
    """キーと添字の並びでたどった表を返す。表でなければ AssertionError。"""
    found = at(value, first, *rest)
    assert isinstance(found, dict), f"表でない（{found!r}）"
    return found


def rows(
    value: Mapping[str, JsonValue], first: str, *rest: str | int
) -> list[dict[str, JsonValue]]:
    """キーと添字の並びでたどった、表の一覧を返す。表の一覧でなければ AssertionError。"""
    found = at(value, first, *rest)
    assert isinstance(found, list), f"一覧でない（{found!r}）"
    tables = [item for item in found if isinstance(item, dict)]
    assert len(tables) == len(found), f"表でない要素がある（{found!r}）"
    return tables
