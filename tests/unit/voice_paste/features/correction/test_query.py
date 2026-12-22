"""features/correction/query.py（read_snapshot・list_glossaries・search_entries）の単体テスト。"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.unit.voice_paste.features.correction.helpers import BROKEN_CSV, make_env

if TYPE_CHECKING:
    from pathlib import Path

    from tests.unit.voice_paste.features.correction.helpers import GlossaryEnv
    from voice_paste.features.correction.types import SearchPage


def _render(page: SearchPage) -> str:
    """検索の結果の正しい表記をつないで、字数を数える文にする。"""
    return "".join(entry.right for entry in page.entries)


def _search(env: GlossaryEnv, *, limit: int = 20, cursor: str | None = None) -> SearchPage:
    """条件を付けずに検索する。"""
    from voice_paste.features.correction.query import search_entries

    return search_entries(
        env.deps, query=None, glossary=None, limit=limit, cursor=cursor, render=_render
    )


# === read_snapshot ===


def test_read_snapshot_when_unreadable(tmp_path: Path) -> None:
    """読み込めない CSV は理由を持つ（正常系）。"""
    from voice_paste.features.correction.query import read_snapshot
    from voice_paste.shared.settings import GlossarySettings

    # 準備
    path = tmp_path / "壊れた表.csv"
    path.write_text(BROKEN_CSV, encoding="utf-8")

    # 実行
    snapshot = read_snapshot(GlossarySettings(name="壊れた表", path=path))

    # 検証
    assert snapshot.name == "壊れた表"
    assert snapshot.rows == ()
    assert snapshot.error == "見出しに「誤変換」「正しい表記」の列がありません"


# === list_glossaries ===


def test_list_glossaries(tmp_path: Path) -> None:
    """使用中かと件数をまとめる（正常系）。"""
    from voice_paste.features.correction.query import list_glossaries
    from voice_paste.features.correction.types import GlossaryOverview, GlossarySummary

    # 準備
    env = make_env(
        tmp_path,
        {
            "共通": [
                ("くろーど", "Claude"),
                ("ぎっとはぶ", "GitHub"),
                ("浅いな", "assignee", False),
            ],
            "会議": [("アジェンだ", "agenda")],
        },
        presets={"既定": ["共通"], "会議用": ["会議"]},
    )

    # 実行
    overview = list_glossaries(env.deps)

    # 検証
    assert overview == GlossaryOverview(
        active_preset="既定",
        glossaries=[
            GlossarySummary(
                name="共通",
                in_use=True,
                presets=["既定"],
                entry_count=3,
                enabled_count=2,
                error=None,
            ),
            GlossarySummary(
                name="会議",
                in_use=False,
                presets=["会議用"],
                entry_count=1,
                enabled_count=1,
                error=None,
            ),
        ],
    )


def test_list_glossaries_when_unreadable(tmp_path: Path) -> None:
    """読み込めない用語集も一覧に残す（正常系）。"""
    from voice_paste.features.correction.query import list_glossaries

    # 準備
    env = make_env(tmp_path, {"壊れた表": None})

    # 実行
    [summary] = list_glossaries(env.deps).glossaries

    # 検証
    assert summary.name == "壊れた表"
    assert summary.entry_count is None
    assert summary.enabled_count is None
    assert summary.error == "見出しに「誤変換」「正しい表記」の列がありません"


# === search_entries ===


def test_search_entries(tmp_path: Path) -> None:
    """大文字小文字を区別せずに両方の列から探す（正常系）。"""
    from voice_paste.features.correction.query import search_entries
    from voice_paste.features.correction.types import FoundEntry, SearchPage

    # 準備
    env = make_env(
        tmp_path,
        {"共通": [("くろーど", "Claude"), ("エリアス", "alias"), ("浅いな", "assignee", False)]},
    )

    # 実行
    page = search_entries(
        env.deps, query="As", glossary=None, limit=20, cursor=None, render=_render
    )

    # 検証
    assert page == SearchPage(
        entries=[
            FoundEntry(glossary="共通", position=2, wrong="エリアス", right="alias", enabled=True),
            FoundEntry(
                glossary="共通", position=3, wrong="浅いな", right="assignee", enabled=False
            ),
        ],
        total=2,
        next_cursor=None,
        skipped_glossaries=[],
    )


def test_search_entries_when_paginated(tmp_path: Path) -> None:
    """続きを重複せずに返却する（正常系）。"""
    # 準備
    env = make_env(
        tmp_path, {"共通": [("あ", "1"), ("い", "2"), ("う", "3"), ("え", "4"), ("お", "5")]}
    )

    # 実行
    first = _search(env, limit=2)
    second = _search(env, limit=2, cursor=first.next_cursor)
    third = _search(env, limit=2, cursor=second.next_cursor)

    # 検証
    assert [entry.position for entry in first.entries] == [1, 2]
    assert [entry.position for entry in second.entries] == [3, 4]
    assert [entry.position for entry in third.entries] == [5]
    assert first.next_cursor is not None
    assert second.next_cursor is not None
    assert third.next_cursor is None
    assert third.total == 5


def test_search_entries_when_result_too_long(tmp_path: Path) -> None:
    """字数の上限で区切る（正常系）。"""
    # 準備: 正しい表記が 5,000 字の行を 5 つ
    env = make_env(
        tmp_path,
        {
            "共通": [
                ("あ", "x" * 5000),
                ("い", "x" * 5000),
                ("う", "x" * 5000),
                ("え", "x" * 5000),
                ("お", "x" * 5000),
            ]
        },
    )

    # 実行
    page = _search(env, limit=5)

    # 検証: 上限の 20,000 字に収まる 4 件で区切る
    assert len(page.entries) == 4
    assert len(_render(page)) == 20000
    assert page.next_cursor is not None


def test_search_entries_when_single_entry_too_long(tmp_path: Path) -> None:
    """1 件目は長さによらず返却する（正常系）。"""
    # 準備
    env = make_env(tmp_path, {"共通": [("あ", "x" * 30000)]})

    # 実行
    page = _search(env)

    # 検証
    assert len(page.entries) == 1
    assert page.next_cursor is None


@pytest.mark.parametrize(
    ("glossary", "limit", "cursor", "message"),
    [
        pytest.param(None, 0, None, "100", id="limit_zero"),
        pytest.param(None, 101, None, "100", id="limit_too_large"),
        pytest.param(None, 20, "abc", "cursor を省いて", id="cursor_not_number"),
        pytest.param("無い用語集", 20, None, "共通", id="glossary_not_found"),
    ],
)
def test_search_entries_when_invalid_argument(
    tmp_path: Path, glossary: str | None, limit: int, cursor: str | None, message: str
) -> None:
    """正しくない引数を断る（異常系）。"""
    from voice_paste.features.correction.query import search_entries
    from voice_paste.shared.errors import GlossaryEditError

    # 準備
    env = make_env(tmp_path, {"共通": [("くろーど", "Claude")]})

    # 実行・検証
    with pytest.raises(GlossaryEditError, match=message):
        search_entries(
            env.deps, query=None, glossary=glossary, limit=limit, cursor=cursor, render=_render
        )
