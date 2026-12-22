"""用語集を Claude Code から編集する単体テスト用の組み立て。一時フォルダの用語集と設定で、ツールの依存と確認した状態を作る。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from voice_paste.features.correction.types import (
        AddChange,
        ChangeOutcome,
        ChangeWarning,
        DeleteChange,
        EditingState,
        GlossaryToolDeps,
        UpdateChange,
    )
    from voice_paste.shared.settings import Settings
    from voice_paste.shared.types import GlossaryEntry, HistoryText, RecentTexts

    Row = tuple[str, str] | tuple[str, str, bool]
    """用語集の行（誤変換・正しい表記・オンか。オンは省ける）。"""

NEWEST_AT = datetime(2026, 12, 22, 14, 5, 9)  # noqa: DTZ001 履歴の日時は端末の時刻で、タイムゾーンを持たない
"""最も新しい履歴の日時。"""

BROKEN_CSV = "見出し\nくろーど\n"
"""見出しに誤変換と正しい表記の列が無い CSV の中身。"""


def make_entries(rows: Sequence[Row]) -> list[GlossaryEntry]:
    """行の並びから GlossaryEntry の一覧を作る。"""
    from voice_paste.shared.types import GlossaryEntry

    return [
        GlossaryEntry(wrong=wrong, right=right, enabled=all(enabled))
        for wrong, right, *enabled in rows
    ]


def make_texts(*texts: str) -> list[HistoryText]:
    """新しい順の文から、1 分ずつ古くなる履歴の文を作る。"""
    from voice_paste.shared.types import HistoryText

    return [
        HistoryText(recorded_at=NEWEST_AT - timedelta(minutes=index), text=text)
        for index, text in enumerate(texts)
    ]


@dataclass
class GlossaryEnv:
    """一時フォルダの用語集と、設定を差し替えられるツールの依存。"""

    directory: Path
    settings: Settings
    texts: list[HistoryText]
    deps: GlossaryToolDeps

    def path(self, name: str) -> Path:
        """用語集の CSV の場所を返す。"""
        return self.directory / f"{name}.csv"

    def write(self, name: str, rows: Sequence[Row]) -> None:
        """用語集の CSV を書く。"""
        from voice_paste.features.correction.service import save_glossary

        save_glossary(self.path(name), make_entries(rows))

    def read(self, name: str) -> list[GlossaryEntry]:
        """用語集の CSV の行を読む。"""
        from voice_paste.features.correction.service import read_glossary_rows

        return read_glossary_rows(self.path(name))

    def use_preset(self, name: str) -> None:
        """選んでいるプリセットを変える。"""
        self.settings = self.settings.model_copy(update={"active_glossary_preset": name})


def make_env(
    directory: Path,
    glossaries: Mapping[str, Sequence[Row] | None],
    *,
    presets: Mapping[str, Sequence[str]] | None = None,
    texts: Sequence[HistoryText] = (),
) -> GlossaryEnv:
    """用語集の CSV を書き、1 つ目のプリセットを選んだ設定の依存を作る。行が None の用語集は読み込めない CSV にする。

    presets を省くと、「既定」が全ての用語集を並びの順に使用する。
    """
    from tests.unit.voice_paste.settings_helpers import make_test_settings
    from voice_paste.features.correction.editing import GlossaryCheckStore, GlossaryEditGate
    from voice_paste.features.correction.types import GlossaryToolDeps
    from voice_paste.shared.types import RecentTexts

    used = presets or {"既定": list(glossaries)}
    settings = make_test_settings(
        {
            "glossaries": [
                {"name": name, "path": str(directory / f"{name}.csv")} for name in glossaries
            ],
            "glossary_presets": [
                {"name": name, "glossaries": list(names)} for name, names in used.items()
            ],
            "active_glossary_preset": next(iter(used)),
        }
    )

    def read_history(limit: int) -> RecentTexts:
        """env の履歴の文を、新しい順に limit 件まで返す。"""
        return RecentTexts(texts=tuple(env.texts[:limit]), truncated=len(env.texts) > limit)

    env = GlossaryEnv(
        directory=directory,
        settings=settings,
        texts=list(texts),
        deps=GlossaryToolDeps(
            get_settings=lambda: env.settings,
            settings_dir=directory,
            read_history=read_history,
            edit_gate=GlossaryEditGate(),
            checks=GlossaryCheckStore(),
        ),
    )
    for name, rows in glossaries.items():
        # 行が無い用語集は、読み込めない CSV にする
        if rows is None:
            env.path(name).write_text(BROKEN_CSV, encoding="utf-8")
        else:
            env.write(name, rows)
    return env


def make_state(
    target: str, glossaries: Mapping[str, Sequence[Row]], *, active: Sequence[str] | None = None
) -> EditingState:
    """用語集の行から、確認した状態を作る。active は選んでいるプリセットの用語集の並び（省くと全て）。"""
    from voice_paste.features.correction.types import EditingState, GlossarySnapshot

    snapshots = {
        name: GlossarySnapshot(
            name=name, path=Path(f"{name}.csv"), rows=tuple(make_entries(rows)), error=None
        )
        for name, rows in glossaries.items()
    }
    used = list(glossaries) if active is None else active
    return EditingState(
        preset_name="既定",
        target=snapshots[target],
        active=tuple(snapshots[name] for name in used),
    )


def warn(
    state: EditingState, changes: Sequence[AddChange | UpdateChange | DeleteChange]
) -> list[ChangeWarning]:
    """変更を適用した後の行と、変更の前と後を作って、警告を並べる。"""
    from voice_paste.features.correction.editing import list_warnings, plan_changes

    rows, outcomes = plan_changes(state.target.rows, changes)
    return list_warnings(state, rows, outcomes)


def make_outcome(
    before: tuple[str, str, bool] | None, after: tuple[str, str, bool] | None
) -> ChangeOutcome:
    """変更の前と後（誤変換・正しい表記・オンか）から、1 行目の変更を作る。"""
    from voice_paste.features.correction.types import ChangeOutcome, PlacedEntry

    def place(entry: tuple[str, str, bool] | None) -> PlacedEntry | None:
        """1 行目の変換にする。"""
        if entry is None:
            return None
        wrong, right, enabled = entry
        return PlacedEntry(position=1, wrong=wrong, right=right, enabled=enabled)

    op = "add" if before is None else "delete" if after is None else "update"
    return ChangeOutcome(op=op, before=place(before), after=place(after))
