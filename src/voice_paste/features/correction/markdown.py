"""用語集のツールの結果の Markdown。"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from voice_paste.features.correction.types import (
        ApplyResult,
        ChangeOutcome,
        ChangeWarning,
        CheckedChange,
        CheckedHistory,
        CheckResult,
        GlossaryOverview,
        PlacedEntry,
        SearchPage,
        SkippedGlossary,
    )

OP_LABELS: dict[str, str] = {"add": "追加", "update": "修正", "delete": "削除"}
"""変更の種類の表示。"""


def render_overview(overview: GlossaryOverview) -> str:
    """用語集の一覧を表にする。"""
    rows = [
        (
            summary.name,
            _mark(summary.in_use),
            "、".join(summary.presets),
            _count(summary.entry_count),
            _count(summary.enabled_count),
            summary.error or "",
        )
        for summary in overview.glossaries
    ]
    header = ("用語集", "使用中", "プリセット", "件数", "オンの件数", "読み込めない理由")
    return "\n".join([f"選んでいるプリセット: {overview.active_preset}", "", *_table(header, rows)])


def render_search_page(page: SearchPage) -> str:
    """変換の検索の結果を表にする。"""
    rows = [
        (entry.glossary, str(entry.position), entry.wrong, entry.right, _mark(entry.enabled))
        for entry in page.entries
    ]
    lines = [
        f"該当: {page.total} 件（返却: {len(page.entries)} 件）",
        "",
        *_table(("用語集", "position", "誤変換", "正しい表記", "オン"), rows),
    ]
    if page.next_cursor is not None:
        lines += ["", f"続きの next_cursor: {page.next_cursor}"]
    return "\n".join([*lines, *_skipped_lines(page.skipped_glossaries)])


def render_check_result(result: CheckResult) -> str:
    """影響の確認の結果を、ユーザーに示せる順に並べる。"""
    # 1. 用語集と適用されるか、2. 変更ごとの影響
    lines = [
        *_target_lines(result.glossary, is_in_use=result.applies_to_next_transcription),
        "",
        "## 変更",
        "",
    ]
    for index, change in enumerate(result.changes):
        lines += [_change_line(index, change), *_impact_lines(change)]

    # 3. 警告
    if result.warnings:
        lines += ["", "## 警告", "", *(_warning_line(warning) for warning in result.warnings)]

    # 4. 確認した履歴と、飛ばした用語集
    lines += ["", _history_line(result.history), *_skipped_lines(result.skipped_glossaries)]

    # 5. 確認の ID と、書き込む前にすること
    lines += [
        "",
        f"check_id: `{result.check_id}`（まだ書き込んでいません。この結果をユーザーに示し、確認を取ってから apply_glossary_changes で書き込んでください）",
    ]
    return "\n".join(lines)


def render_apply_result(result: ApplyResult) -> str:
    """書き込んだ変更を並べる。"""
    return "\n".join(
        [
            *_target_lines(result.glossary, is_in_use=result.applies_to_next_transcription),
            "",
            "## 書き込んだ変更",
            "",
            *(_change_line(index, change) for index, change in enumerate(result.changes)),
        ]
    )


def _target_lines(glossary: str, *, is_in_use: bool) -> list[str]:
    """用語集の名前と、次の文字起こしから適用されるかの行を作る。"""
    applied = (
        "次の文字起こしから適用されます"
        if is_in_use
        else "使用中でない用語集のため、次の文字起こしに適用されません"
    )
    return [f"用語集: {glossary}（{applied}）"]


def _change_line(index: int, change: ChangeOutcome | CheckedChange) -> str:
    """変更の前と後の行を作る。"""
    before = "" if change.before is None else f" {_entry(change.before)}"
    after = "" if change.after is None else f" {_entry(change.after)}"
    # 修正は前と後を並べ、追加と削除は片方だけを示す
    arrow = " ⇒" if before and after else ""
    return f"- [{index}] {OP_LABELS[change.op]}:{before}{arrow}{after}"


def _entry(entry: PlacedEntry) -> str:
    """変換を、順番とオン・オフつきで示す。"""
    right = f"「{entry.right}」" if entry.right else "（削除）"
    state = "オン" if entry.enabled else "オフ"
    return f"「{entry.wrong}」→{right}（{entry.position} 行目・{state}）"


def _impact_lines(change: CheckedChange) -> list[str]:
    """履歴への影響と例の行を作る。"""
    # 確認できなかった: 影響が無いことと区別する
    if change.history_check == "unavailable":
        return [
            "  - 影響は履歴から確認できません（履歴が無いか、補正した後の文字のため、この変更の影響が残らない）"
        ]
    note = (
        "（新しい誤変換だけを確認しました。今の誤変換は、補正した後の履歴に残りません）"
        if change.history_check == "partial"
        else ""
    )
    return [
        f"  - 置き換わる履歴: {change.affected_count} 件{note}",
        *(
            f"    - {example.recorded_at:%Y-%m-%d %H:%M:%S} 「{example.before}」→「{example.after}」"
            for example in change.examples
        ),
    ]


def _warning_line(warning: ChangeWarning) -> str:
    """警告の行を作る。"""
    target = "" if warning.change_index is None else f"[{warning.change_index}] "
    details: list[str] = []
    if warning.related is not None:
        related = warning.related
        details.append(
            f"関係する変換: 用語集「{related.glossary}」の {related.position} 行目「{related.wrong}」→「{related.right}」・全 {warning.related_count} 件"
        )
    if warning.final_text is not None:
        details.append(f"最終の表記: 「{warning.final_text}」")
    suffix = f"（{'。'.join(details)}）" if details else ""
    return f"- {target}{warning.kind}: {warning.message}{suffix}"


def _history_line(history: CheckedHistory) -> str:
    """確認した履歴の件数と期間の行を作る。"""
    # 期間は 1 件以上あるときだけ示す
    if history.oldest_at is None or history.newest_at is None:
        return "確認した履歴: 0 件（影響が無いとは限りません）"
    period = f"{history.oldest_at:%Y-%m-%d %H:%M:%S}〜{history.newest_at:%Y-%m-%d %H:%M:%S}"
    rest = "。上限を超えたため、これより古い履歴は確認していません" if history.truncated else ""
    return f"確認した履歴: {history.checked_count} 件（{period}{rest}）"


def _skipped_lines(skipped: Sequence[SkippedGlossary]) -> list[str]:
    """飛ばした用語集の行を作る。無ければ空。"""
    if not skipped:
        return []
    return [
        "",
        "読み込めずに飛ばした用語集:",
        *(f"- {glossary.name}: {glossary.reason}" for glossary in skipped),
    ]


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    """見出しと行から、Markdown の表の行を作る。"""
    return [_row(header), _row(["---"] * len(header)), *(_row(row) for row in rows)]


def _row(cells: Sequence[str]) -> str:
    """表の 1 行を作る。表を崩す文字は置き換える。"""
    return f"| {' | '.join(_cell(cell) for cell in cells)} |"


def _cell(text: str) -> str:
    """表のセルの中の、列と行を区切る文字を置き換える。"""
    return text.replace("|", r"\|").replace("\n", " ")


def _mark(value: bool) -> str:  # noqa: FBT001 値をそのまま表示に変える
    """真偽の値を ✓ と空欄にする。"""
    return "✓" if value else ""


def _count(value: int | None) -> str:
    """件数を文字にする。読み込めなければ「-」。"""
    return "-" if value is None else str(value)
