"""用語集の一覧と、変換の検索。"""

from __future__ import annotations

import unicodedata
from typing import TYPE_CHECKING

from voice_paste.features.correction.service import (
    pick_glossary_preset,
    read_glossary_rows,
    resolve_glossaries,
    resolve_glossary_presets,
)
from voice_paste.features.correction.types import (
    SEARCH_LIMIT_MAX,
    SEARCH_RESULT_MAX_CHARS,
    FoundEntry,
    GlossaryOverview,
    GlossarySnapshot,
    GlossarySummary,
    GlossaryToolDeps,
    SearchPage,
    SkippedGlossary,
)
from voice_paste.shared.errors import GlossaryEditError, GlossaryReadError

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from voice_paste.shared.settings import GlossarySettings


def read_snapshot(glossary: GlossarySettings) -> GlossarySnapshot:
    """用語集 1 つの行か、読み込めない理由を返却する。"""
    try:
        rows = tuple(read_glossary_rows(glossary.path))
    except GlossaryReadError as error:
        # 読み込めない: 理由を値として持つ（一覧・検索・確認は、ほかの用語集で続ける）
        return GlossarySnapshot(name=glossary.name, path=glossary.path, rows=(), error=str(error))
    return GlossarySnapshot(name=glossary.name, path=glossary.path, rows=rows, error=None)


def find_glossary(glossaries: Sequence[GlossarySettings], name: str) -> GlossarySettings:
    """一覧から名前の用語集を選ぶ。無ければ、今ある名前を並べた GlossaryEditError にする。"""
    found = next((glossary for glossary in glossaries if glossary.name == name), None)
    if found is None:
        names = "、".join(glossary.name for glossary in glossaries)
        msg = f"用語集「{name}」がありません。今ある用語集: {names}"
        raise GlossaryEditError(msg)
    return found


def list_glossaries(deps: GlossaryToolDeps) -> GlossaryOverview:
    """用語集ごとの件数・使用中か・読み込めない理由を返却する。"""
    # 1. 今の設定から、用語集・プリセット・選んでいるプリセットを取得する
    settings = deps.get_settings()
    presets = resolve_glossary_presets(settings, deps.settings_dir)
    active = pick_glossary_preset(settings, deps.settings_dir)

    # 2. 用語集ごとに読み込んでまとめる
    summaries: list[GlossarySummary] = []
    for glossary in resolve_glossaries(settings, deps.settings_dir):
        snapshot = read_snapshot(glossary)
        is_readable = snapshot.error is None
        summaries.append(
            GlossarySummary(
                name=glossary.name,
                in_use=glossary.name in active.glossaries,
                presets=[preset.name for preset in presets if glossary.name in preset.glossaries],
                entry_count=len(snapshot.rows) if is_readable else None,
                enabled_count=sum(row.enabled for row in snapshot.rows) if is_readable else None,
                error=snapshot.error,
            )
        )
    return GlossaryOverview(active_preset=active.name, glossaries=summaries)


def search_entries(
    deps: GlossaryToolDeps,
    *,
    query: str | None,
    glossary: str | None,
    limit: int,
    cursor: str | None,
    render: Callable[[SearchPage], str],
) -> SearchPage:
    """条件に該当する変換を、件数と字数の上限で区切って返却する。"""
    # 1. 件数の上限と、2. 続きの位置を確認する
    if not 1 <= limit <= SEARCH_LIMIT_MAX:
        msg = f"limit は 1〜{SEARCH_LIMIT_MAX} で指定してください"
        raise GlossaryEditError(msg)
    if cursor is not None and not (cursor.isascii() and cursor.isdigit()):
        msg = "cursor が正しくありません。前回の結果の next_cursor を指定してください"
        raise GlossaryEditError(msg)
    start = 0 if cursor is None else int(cursor)

    # 3. 検索する用語集を決める
    glossaries: Sequence[GlossarySettings] = resolve_glossaries(
        deps.get_settings(), deps.settings_dir
    )
    if glossary is not None:
        glossaries = [find_glossary(glossaries, glossary)]

    # 4. 用語集を読み込み、5. 該当する行を集める
    snapshots = [read_snapshot(item) for item in glossaries]
    skipped = [
        SkippedGlossary(name=snapshot.name, reason=snapshot.error)
        for snapshot in snapshots
        if snapshot.error is not None
    ]
    needle = _normalize(query or "")
    matched = [
        FoundEntry(
            glossary=snapshot.name,
            position=position,
            wrong=row.wrong,
            right=row.right,
            enabled=row.enabled,
        )
        for snapshot in snapshots
        for position, row in enumerate(snapshot.rows, start=1)
        if needle in _normalize(row.wrong) or needle in _normalize(row.right)
    ]

    # 6. 始まりの位置から limit 件を取る
    entries = matched[start : start + limit]
    page = _make_page(entries, start=start, total=len(matched), skipped=skipped)

    # 7. 字数の上限を超える間、末尾の 1 件を除く（1 件目は長さによらず返却する）
    while len(entries) > 1 and len(render(page)) > SEARCH_RESULT_MAX_CHARS:
        entries = entries[:-1]
        page = _make_page(entries, start=start, total=len(matched), skipped=skipped)
    return page


def _make_page(
    entries: list[FoundEntry], *, start: int, total: int, skipped: list[SkippedGlossary]
) -> SearchPage:
    """返却する変換と、続きがあれば次の位置を持つ結果を作る。"""
    end = start + len(entries)
    return SearchPage(
        entries=entries,
        total=total,
        next_cursor=str(end) if end < total else None,
        skipped_glossaries=skipped,
    )


def _normalize(text: str) -> str:
    """大文字と小文字、全角と半角をそろえる。"""
    return unicodedata.normalize("NFKC", text).casefold()
