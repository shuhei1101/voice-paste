"""用語集を Claude Code から参照・編集するときに渡す型と、上限の定数。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime  # noqa: TC003 pydantic の TypeAdapter が、結果の型の注釈を実行時に解決する
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from voice_paste.features.correction.editing import GlossaryCheckStore, GlossaryEditGate
    from voice_paste.shared.settings import Settings
    from voice_paste.shared.types import GlossaryEntry, RecentTexts

CHANGES_PER_REQUEST_LIMIT: int = 6
"""影響の確認が受け付ける変更の件数の上限。"""

CHECK_HISTORY_LIMIT: int = 1000
"""影響の確認で参照する、新しい順の履歴の件数の上限。"""

EXAMPLE_LIMIT: int = 3
"""変更ごとに返却する、置き換わる箇所の例の件数の上限。"""

EXAMPLE_CONTEXT_CHARS: int = 20
"""置き換わる箇所の例に含める、前と後ろのそれぞれの字数。"""

CHECKS_KEPT: int = 100
"""影響の確認を控える件数の上限。"""

CHECK_ID_BYTES: int = 16
"""確認の ID の乱数のバイト数（128 bit）。"""

SHORT_WRONG_MAX_CHARS: int = 4
"""この字数以下の誤変換に警告を付ける。"""

ENTRY_TEXT_MAX_CHARS: int = 50
"""Claude Code から追加・修正する誤変換と正しい表記の、それぞれの字数の上限。"""

WARNING_MESSAGE_MAX_CHARS: int = 80
"""警告の文の字数の上限。"""

SEARCH_LIMIT_DEFAULT: int = 20
"""変換の検索で、件数の上限を省いた場合の件数。"""

SEARCH_LIMIT_MAX: int = 100
"""変換の検索の、件数の上限に指定できる最大。"""

SEARCH_RESULT_MAX_CHARS: int = 20000
"""変換の検索の、1 回の結果の字数の上限。"""

type OutputFormat = Literal["markdown", "json"]
"""ツールの結果の形式。markdown は text だけ、json は structuredContent と text に同じ内容を入れる。"""

type ChangeOp = Literal["add", "update", "delete"]
"""変更の種類。"""

type HistoryCheck = Literal["checked", "partial", "unavailable"]
"""変更の影響を履歴から確認できたか。

checked は追加とオフからオンへの変更、partial はオンの変換の誤変換を変える変更（新しい誤変換だけを確認した）、
unavailable はそれ以外の変更か、確認した履歴が 0 件。
"""

type WarningKind = Literal[
    "short_wrong",
    "duplicate",
    "replaces_result",
    "result_replaced",
    "shadowed",
    "shadows_other",
    "deletes_text",
    "not_in_use",
]
"""影響の確認の警告の種類。

short_wrong は短い変換元、duplicate は同じ誤変換の変換、replaces_result は先に適用される変換の結果を置き換える、
result_replaced は結果を後に適用される変換が置き換える、shadowed は先に並ぶ変換のため適用されない、
shadows_other は後に並ぶ変換が適用されなくなる、deletes_text は誤変換を文字から削除する、not_in_use は使用中でない用語集。
"""


@dataclass(frozen=True, slots=True, kw_only=True)
class GlossarySummary:
    """用語集の一覧の 1 件。"""

    name: str
    in_use: bool
    """選んでいるプリセットが使用するか。"""

    presets: list[str]
    """この用語集を使用するプリセットの名前。"""

    entry_count: int | None
    """変換の件数（オフを含む）。読み込めなければ None。"""

    enabled_count: int | None
    """オンの変換の件数。読み込めなければ None。"""

    error: str | None
    """読み込めない理由。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class GlossaryOverview:
    """用語集の一覧。"""

    active_preset: str
    """選んでいるプリセットの名前。"""

    glossaries: list[GlossarySummary]
    """設定の並びの用語集。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class SkippedGlossary:
    """読み込めずに飛ばした用語集。"""

    name: str
    reason: str


@dataclass(frozen=True, slots=True, kw_only=True)
class FoundEntry:
    """検索した変換の 1 件。"""

    glossary: str
    position: int
    """用語集の中の行の順番（1 から）。"""

    wrong: str
    right: str
    enabled: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class SearchPage:
    """変換の検索の結果。"""

    entries: list[FoundEntry]
    total: int
    """該当した総数。"""

    next_cursor: str | None
    """続きの位置。無ければ None。"""

    skipped_glossaries: list[SkippedGlossary]


@dataclass(frozen=True, slots=True, kw_only=True)
class EntryTarget:
    """修正・削除する変換の指定。"""

    wrong: str
    """今の誤変換。"""

    position: int | None = None
    """行の順番（1 から）。同じ誤変換の変換が 1 つだけなら省ける。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class AddChange:
    """変換を末尾へ追加する変更。"""

    wrong: str
    right: str
    enabled: bool = True


@dataclass(frozen=True, slots=True, kw_only=True)
class UpdateChange:
    """変換の項目を変える変更。None の項目は変えない。"""

    target: EntryTarget
    wrong: str | None = None
    right: str | None = None
    enabled: bool | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class DeleteChange:
    """変換を削除する変更。"""

    target: EntryTarget


@dataclass(frozen=True, slots=True, kw_only=True)
class PlacedEntry:
    """変更の前か後の、位置つきの変換。"""

    position: int
    """用語集の中の行の順番（1 から）。"""

    wrong: str
    right: str
    enabled: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class RelatedEntry:
    """警告の対象と関係する変換。"""

    glossary: str
    position: int
    """全ての変更を適用した後の、用語集の中の行の順番（1 から）。"""

    wrong: str
    right: str


@dataclass(frozen=True, slots=True, kw_only=True)
class HistoryExample:
    """履歴で置き換わる箇所の例。"""

    recorded_at: datetime
    before: str
    """置き換わる前の、誤変換と前後の文字。"""

    after: str
    """置き換わった後の、正しい表記と前後の文字。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class ChangeOutcome:
    """変更の前と後。"""

    op: ChangeOp
    before: PlacedEntry | None
    """変更の前。追加は None。"""

    after: PlacedEntry | None
    """変更の後（順番は全ての変更を適用した後）。削除は None。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class CheckedChange:
    """変更の前と後と、履歴への影響。"""

    op: ChangeOp
    before: PlacedEntry | None
    after: PlacedEntry | None
    history_check: HistoryCheck
    affected_count: int | None
    """置き換わる箇所がある履歴の件数。確認できなければ None。"""

    examples: list[HistoryExample]


@dataclass(frozen=True, slots=True, kw_only=True)
class CheckedHistory:
    """確認した履歴の件数と期間。"""

    checked_count: int
    oldest_at: datetime | None
    newest_at: datetime | None
    truncated: bool
    """上限を超えて、古い履歴を確認していないか。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class ChangeWarning:
    """影響の確認の警告。"""

    kind: WarningKind
    change_index: int | None
    """対象の変更の順番（0 から）。変更に紐づかなければ None。"""

    message: str
    """理由と勧めの文。"""

    related: RelatedEntry | None = None
    """関係する変換のうち、適用される順で最初の 1 件。"""

    related_count: int = 0
    is_effective: bool | None = None
    """重複で、対象の変換が適用されるか。"""

    final_text: str | None = None
    """連鎖と、適用されない変換の警告で、全ての変換を適用した後の表記。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class CheckResult:
    """影響の確認の結果。"""

    check_id: str
    glossary: str
    applies_to_next_transcription: bool
    """次の文字起こしから適用されるか（使用中の用語集か）。"""

    changes: list[CheckedChange]
    history: CheckedHistory
    warnings: list[ChangeWarning]
    skipped_glossaries: list[SkippedGlossary]


@dataclass(frozen=True, slots=True, kw_only=True)
class ApplyResult:
    """書き込みの結果。"""

    glossary: str
    applies_to_next_transcription: bool
    changes: list[ChangeOutcome]


@dataclass(frozen=True, slots=True, kw_only=True)
class GlossarySnapshot:
    """用語集 1 つの中身。確認と書き込みの間の変化を、等しいかで比べる。"""

    name: str
    path: Path
    rows: tuple[GlossaryEntry, ...]
    """行。読み込めなければ空。"""

    error: str | None
    """読み込めない理由。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class EditingState:
    """確認に使用した用語集とプリセットの状態。確認と書き込みの間の変化を、等しいかで比べる。"""

    preset_name: str
    target: GlossarySnapshot
    """書き込む用語集。"""

    active: tuple[GlossarySnapshot, ...]
    """選んでいるプリセットの用語集（並びの順。target を含むことがある）。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class PreparedEdit:
    """確認の ID で取り出す、書き込みに必要な内容。"""

    state: EditingState
    rows: tuple[GlossaryEntry, ...]
    """全ての変更を適用した後の行。"""

    changes: tuple[ChangeOutcome, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class GlossaryToolDeps:
    """用語集のツールが使用する関数と長期の状態の束。main.py が組み立てる。"""

    get_settings: Callable[[], Settings]
    """保存した最新の設定（SettingsStore.latest）。"""

    settings_dir: Path
    """settings.yaml のフォルダ。"""

    read_history: Callable[[int], RecentTexts]
    """新しい順の履歴の文を、指定した件数まで読み込む。"""

    edit_gate: GlossaryEditGate
    """設定画面との排他。"""

    checks: GlossaryCheckStore
    """影響の確認の控え。"""
