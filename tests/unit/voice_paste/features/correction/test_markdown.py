"""features/correction/markdown.py（render_overview・render_search_page・render_check_result・render_apply_result）の単体テスト。"""

from __future__ import annotations

from tests.unit.voice_paste.features.correction.helpers import NEWEST_AT, make_outcome


def test_render_overview() -> None:
    """全ての項目を表に入れる（正常系）。"""
    from voice_paste.features.correction.markdown import render_overview
    from voice_paste.features.correction.types import GlossaryOverview, GlossarySummary

    # 準備
    overview = GlossaryOverview(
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
                name="壊れた表",
                in_use=False,
                presets=["会議用"],
                entry_count=None,
                enabled_count=None,
                error="文字コードが UTF-8 ではありません",
            ),
        ],
    )

    # 実行
    text = render_overview(overview)

    # 検証: 見出しと区切りの後に 2 行ある
    table = [line for line in text.splitlines() if line.startswith("|")]
    assert len(table) == 4
    assert "共通" in table[2]
    assert "| 3 | 2 |" in table[2]
    assert "壊れた表" in table[3]
    assert "文字コードが UTF-8 ではありません" in table[3]
    assert "既定" in text.splitlines()[0]


def test_render_search_page_when_cell_has_pipe() -> None:
    """表を崩す文字を置き換える（正常系）。"""
    from voice_paste.features.correction.markdown import render_search_page
    from voice_paste.features.correction.types import FoundEntry, SearchPage

    # 準備
    page = SearchPage(
        entries=[
            FoundEntry(glossary="共通", position=1, wrong="ぱいぷ", right="a|b", enabled=True)
        ],
        total=1,
        next_cursor=None,
        skipped_glossaries=[],
    )

    # 実行
    text = render_search_page(page)

    # 検証
    table = [line for line in text.splitlines() if line.startswith("|")]
    assert r"a\|b" in table[2]
    assert table[2].replace(r"\|", "").count("|") == table[0].count("|")


def test_render_check_result() -> None:
    """全ての項目を並べる（正常系）。"""
    from voice_paste.features.correction.markdown import render_check_result
    from voice_paste.features.correction.types import (
        ChangeWarning,
        CheckedChange,
        CheckedHistory,
        CheckResult,
        HistoryExample,
        PlacedEntry,
        RelatedEntry,
        SkippedGlossary,
    )

    # 準備
    result = CheckResult(
        check_id="check-1",
        glossary="共通",
        applies_to_next_transcription=True,
        changes=[
            CheckedChange(
                op="add",
                before=None,
                after=PlacedEntry(position=3, wrong="デブの位置", right="dev1", enabled=True),
                history_check="checked",
                affected_count=2,
                examples=[
                    HistoryExample(
                        recorded_at=NEWEST_AT,
                        before="デブの位置を確認して",
                        after="dev1を確認して",
                    )
                ],
            )
        ],
        history=CheckedHistory(
            checked_count=7, oldest_at=NEWEST_AT, newest_at=NEWEST_AT, truncated=False
        ),
        warnings=[
            ChangeWarning(
                kind="shadowed",
                change_index=0,
                message="先に並ぶ変換のため適用されません",
                related=RelatedEntry(glossary="会議", position=1, wrong="デブ", right="dev"),
                related_count=1,
                final_text="devの位置",
            )
        ],
        skipped_glossaries=[SkippedGlossary(name="壊れた表", reason="列がありません")],
    )

    # 実行
    text = render_check_result(result)

    # 検証
    assert "デブの位置" in text
    assert "dev1を確認して" in text
    assert "2 件" in text
    assert "先に並ぶ変換のため適用されません" in text
    assert "会議" in text
    assert "devの位置" in text
    assert "7 件" in text
    assert "壊れた表" in text
    assert "列がありません" in text
    assert "check-1" in text
    assert "確認を取って" in text.splitlines()[-1]


def test_render_check_result_when_unavailable() -> None:
    """確認できない影響を「影響なし」と書かない（正常系）。"""
    from voice_paste.features.correction.markdown import render_check_result
    from voice_paste.features.correction.types import (
        CheckedChange,
        CheckedHistory,
        CheckResult,
        PlacedEntry,
    )

    # 準備
    result = CheckResult(
        check_id="check-1",
        glossary="共通",
        applies_to_next_transcription=True,
        changes=[
            CheckedChange(
                op="delete",
                before=PlacedEntry(position=1, wrong="くろーど", right="Claude", enabled=True),
                after=None,
                history_check="unavailable",
                affected_count=None,
                examples=[],
            )
        ],
        history=CheckedHistory(
            checked_count=3, oldest_at=NEWEST_AT, newest_at=NEWEST_AT, truncated=False
        ),
        warnings=[],
        skipped_glossaries=[],
    )

    # 実行
    text = render_check_result(result)

    # 検証
    assert "履歴から確認できません" in text
    assert "0 件" not in text


def test_render_apply_result_when_not_in_use() -> None:
    """適用されないことを示す（正常系）。"""
    from voice_paste.features.correction.markdown import render_apply_result
    from voice_paste.features.correction.types import ApplyResult

    # 準備
    result = ApplyResult(
        glossary="会議",
        applies_to_next_transcription=False,
        changes=[make_outcome(None, ("アジェンだ", "agenda", True))],
    )

    # 実行
    text = render_apply_result(result)

    # 検証
    assert "会議" in text
    assert "アジェンだ" in text
    assert "使用中でない" in text
    assert "適用されません" in text
