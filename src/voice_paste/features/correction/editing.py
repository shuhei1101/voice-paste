"""用語集の変更の検査・影響の確認・書き込みと、設定画面との排他・確認の控え。"""

from __future__ import annotations

import logging
import secrets
import threading
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, assert_never

from voice_paste.features.correction.query import find_glossary, read_snapshot
from voice_paste.features.correction.service import (
    list_preset_glossaries,
    pick_glossary_preset,
    replace_glossary,
    resolve_glossaries,
    save_glossary,
    split_speaker_label,
)
from voice_paste.features.correction.types import (
    CHANGES_PER_REQUEST_LIMIT,
    CHECK_HISTORY_LIMIT,
    CHECK_ID_BYTES,
    CHECKS_KEPT,
    ENTRY_TEXT_MAX_CHARS,
    EXAMPLE_CONTEXT_CHARS,
    EXAMPLE_LIMIT,
    SHORT_WRONG_MAX_CHARS,
    WARNING_MESSAGE_MAX_CHARS,
    AddChange,
    ApplyResult,
    ChangeOutcome,
    ChangeWarning,
    CheckedChange,
    CheckedHistory,
    CheckResult,
    DeleteChange,
    EditingState,
    HistoryExample,
    PlacedEntry,
    PreparedEdit,
    RelatedEntry,
    SkippedGlossary,
    UpdateChange,
)
from voice_paste.shared.errors import GlossaryEditError
from voice_paste.shared.types import GlossaryEntry

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from voice_paste.features.correction.types import (
        ChangeOp,
        EntryTarget,
        GlossaryToolDeps,
        HistoryCheck,
        WarningKind,
    )
    from voice_paste.shared.types import HistoryText, RecentTexts

logger = logging.getLogger(__name__)

ELLIPSIS: str = "…"
"""長い文字を切ったことを示す末尾の文字。"""

GLOSSARY_NAME_MAX_CHARS: int = 20
"""警告の文に入れる用語集の名前の字数の上限。勧めの文が切れないようにする。"""


class GlossaryEditGate:
    """設定画面を開いているかを持ち、書き込みの間に設定画面が開かないようにする。

    設定画面は開いたときに読み込んだ変換を保存で丸ごと書き込むため、設定画面を開く処理と書き込みを 1 つずつにする。
    """

    def __init__(self) -> None:
        """設定画面を閉じた状態で始める。"""
        self._lock = threading.Lock()
        self._is_settings_open = False

    def open_settings(self) -> None:
        """書き込みの終わりを待ってから、設定画面を開いている状態にする。"""
        with self._lock:
            self._is_settings_open = True

    def close_settings(self) -> None:
        """設定画面を閉じた状態にする。"""
        with self._lock:
            self._is_settings_open = False

    @contextmanager
    def hold(self) -> Generator[bool]:
        """排他を取ったまま処理を行う。設定画面を開いているかを引き渡す。"""
        with self._lock:
            yield self._is_settings_open


class GlossaryCheckStore:
    """確認の ID ごとに、書き込む内容を控える。"""

    def __init__(self) -> None:
        """控えの無い状態で始める。"""
        self._edits: OrderedDict[str, PreparedEdit] = OrderedDict()
        self._lock = threading.Lock()

    def add(self, edit: PreparedEdit) -> str:
        """書き込む内容を控え、確認の ID を返却する。上限を超えたら最も古い控えを捨てる。"""
        check_id = secrets.token_urlsafe(CHECK_ID_BYTES)
        with self._lock:
            self._edits[check_id] = edit
            if len(self._edits) > CHECKS_KEPT:
                self._edits.popitem(last=False)
        return check_id

    def get(self, check_id: str) -> PreparedEdit | None:
        """控えを返却する。控えは残す。"""
        with self._lock:
            return self._edits.get(check_id)

    def discard(self, check_id: str) -> None:
        """控えを捨てる。無ければ何もしない。"""
        with self._lock:
            self._edits.pop(check_id, None)


def read_editing_state(deps: GlossaryToolDeps, glossary: str) -> EditingState:
    """書き込む用語集と、選んでいるプリセットの用語集を読み込む。"""
    # 1. 今の設定から、用語集の一覧と選んでいるプリセットを取得する
    settings = deps.get_settings()
    glossaries = resolve_glossaries(settings, deps.settings_dir)
    preset = pick_glossary_preset(settings, deps.settings_dir)

    # 2. 書き込む用語集を選び、3. 読み込む（同じ用語集は 1 回だけ読み込む）
    target = read_snapshot(find_glossary(glossaries, glossary))
    active = tuple(
        target if item.name == target.name else read_snapshot(item)
        for item in list_preset_glossaries(preset, glossaries)
    )
    return EditingState(preset_name=preset.name, target=target, active=active)


# === 変更の適用 ===


def plan_changes(
    rows: Sequence[GlossaryEntry], changes: Sequence[AddChange | UpdateChange | DeleteChange]
) -> tuple[list[GlossaryEntry], list[ChangeOutcome]]:
    """変更を検査して適用し、適用した後の行と、変更ごとの前と後を返却する。ファイルは書き換えない。"""
    # 1. 件数を確認する
    if not 1 <= len(changes) <= CHANGES_PER_REQUEST_LIMIT:
        msg = f"変更は 1 件から {CHANGES_PER_REQUEST_LIMIT} 件までで指定してください（{len(changes)} 件）"
        raise GlossaryEditError(msg)

    # 2. 対象を今の行から探し、3. 値を検査して、4. 行の位置ごとの新しい値と、末尾へ加える行に分ける
    replaced: dict[int, GlossaryEntry | None] = {}
    added: list[GlossaryEntry] = []
    row_indexes: list[int | None] = []
    for number, change in enumerate(changes):
        label = f"changes[{number}]"
        if isinstance(change, AddChange):
            added.append(_make_added(change, label))
            row_indexes.append(None)
            continue
        index = _find_target(rows, change.target, label)
        if index in replaced:
            msg = f"{label}: 同じ変換への変更が 2 つあります。1 つにまとめてください"
            raise GlossaryEditError(msg)
        replaced[index] = _make_replaced(rows[index], change, label)
        row_indexes.append(index)

    # 5. 適用した後の行を作り、変更ごとに前の順番と後の順番を付ける
    kept = [
        (index, entry)
        for index, row in enumerate(rows)
        if (entry := replaced.get(index, row)) is not None
    ]
    new_positions = {index: position for position, (index, _entry) in enumerate(kept, start=1)}
    planned = [entry for _index, entry in kept] + added
    added_position = len(kept)
    outcomes: list[ChangeOutcome] = []
    for change, index in zip(changes, row_indexes, strict=True):
        if index is None:
            added_position += 1
            before_position, after_position = None, added_position
        else:
            before_position, after_position = index + 1, new_positions.get(index)
        outcomes.append(
            ChangeOutcome(
                op=_op_of(change),
                before=_place(rows, before_position),
                after=_place(planned, after_position),
            )
        )
    return planned, outcomes


def _op_of(change: AddChange | UpdateChange | DeleteChange) -> ChangeOp:
    """変更の種類の名前を返す。"""
    match change:
        case AddChange():
            return "add"
        case UpdateChange():
            return "update"
        case DeleteChange():
            return "delete"
        case _:
            assert_never(change)


def _place(rows: Sequence[GlossaryEntry], position: int | None) -> PlacedEntry | None:
    """行の順番の変換を、順番つきで返す。順番が無ければ None。"""
    if position is None:
        return None
    row = rows[position - 1]
    return PlacedEntry(position=position, wrong=row.wrong, right=row.right, enabled=row.enabled)


def _find_target(rows: Sequence[GlossaryEntry], target: EntryTarget, label: str) -> int:
    """修正・削除の対象の行の添字を返す。無い・1 つに特定できなければ GlossaryEditError にする。"""
    # 順番の指定がある: その行の誤変換が一致することを確認する
    if target.position is not None:
        index = target.position - 1
        if 0 <= index < len(rows) and rows[index].wrong == target.wrong:
            return index
        msg = f"{label}: {target.position} 行目の誤変換は「{target.wrong}」ではありません。変換を検索し直してください"
        raise GlossaryEditError(msg)

    # 順番の指定が無い: 誤変換が一致する行を探す
    found = [index for index, row in enumerate(rows) if row.wrong == target.wrong]
    if not found:
        msg = f"{label}: 誤変換が「{target.wrong}」の変換がありません。変換を検索し直してください"
        raise GlossaryEditError(msg)
    if len(found) > 1:
        candidates = "、".join(
            f"position {index + 1}（正しい表記「{_clip(rows[index].right)}」）" for index in found
        )
        msg = f"{label}: 誤変換が「{target.wrong}」の変換が {len(found)} 件あります。position を指定してください: {candidates}"
        raise GlossaryEditError(msg)
    return found[0]


def _make_added(change: AddChange, label: str) -> GlossaryEntry:
    """追加する行を検査して作る。"""
    entry = GlossaryEntry(
        wrong=_check_text(change.wrong, f"{label}: 誤変換"),
        right=_check_text(change.right, f"{label}: 正しい表記"),
        enabled=change.enabled,
    )
    _check_entry(entry, label)
    return entry


def _make_replaced(
    row: GlossaryEntry, change: UpdateChange | DeleteChange, label: str
) -> GlossaryEntry | None:
    """修正した行を検査して作る。削除なら None を返す。"""
    if isinstance(change, DeleteChange):
        return None
    entry = GlossaryEntry(
        wrong=row.wrong if change.wrong is None else _check_text(change.wrong, f"{label}: 誤変換"),
        right=row.right
        if change.right is None
        else _check_text(change.right, f"{label}: 正しい表記"),
        enabled=row.enabled if change.enabled is None else change.enabled,
    )
    if entry == row:
        msg = f"{label}: 変わる項目がありません"
        raise GlossaryEditError(msg)
    _check_entry(entry, label)
    return entry


def _check_text(value: str, label: str) -> str:
    """指定した値の前後の空白を除き、改行と長さを検査する。"""
    text = value.strip()
    if len(text.splitlines()) > 1:
        msg = f"{label}に改行を含められません"
        raise GlossaryEditError(msg)
    if len(text) > ENTRY_TEXT_MAX_CHARS:
        msg = f"{label}は {ENTRY_TEXT_MAX_CHARS} 字までにしてください（{len(text)} 字）"
        raise GlossaryEditError(msg)
    return text


def _check_entry(entry: GlossaryEntry, label: str) -> None:
    """適用した後の変換を検査する。"""
    if not entry.wrong:
        msg = f"{label}: 誤変換が空です"
        raise GlossaryEditError(msg)
    if entry.wrong == entry.right:
        msg = f"{label}: 誤変換と正しい表記が同じです"
        raise GlossaryEditError(msg)


# === 履歴への影響 ===


def check_history(change: ChangeOutcome, texts: Sequence[HistoryText]) -> CheckedChange:
    """変更 1 件が履歴の文を置き換える件数と例を返却する。"""
    # 1. 履歴から確認できるかを決める
    history_check = _resolve_history_check(change, has_history=bool(texts))
    if change.after is None or history_check == "unavailable":
        return CheckedChange(
            op=change.op,
            before=change.before,
            after=change.after,
            history_check="unavailable",
            affected_count=None,
            examples=[],
        )

    # 2. 誤変換を含む履歴を数え、3. 新しい順に例を作る
    affected_count = 0
    examples: list[HistoryExample] = []
    for item in texts:
        excerpt = _find_excerpt(item.text, change.after.wrong)
        if excerpt is None:
            continue
        affected_count += 1
        if len(examples) < EXAMPLE_LIMIT:
            examples.append(
                HistoryExample(
                    recorded_at=item.recorded_at,
                    # 設定画面で登録した長い値は切る
                    before=excerpt.replace(change.after.wrong, _clip(change.after.wrong)),
                    after=excerpt.replace(change.after.wrong, _clip(change.after.right)),
                )
            )
    return CheckedChange(
        op=change.op,
        before=change.before,
        after=change.after,
        history_check=history_check,
        affected_count=affected_count,
        examples=examples,
    )


def _resolve_history_check(change: ChangeOutcome, *, has_history: bool) -> HistoryCheck:
    """変更の影響を履歴から確認できるかを返す。"""
    before, after = change.before, change.after
    # 後が無い・オフ・履歴が無い: 置き換わる箇所を確認できない
    if after is None or not after.enabled or not has_history:
        return "unavailable"
    # 今は適用されていない変換（追加・オフからオン）: 履歴に誤変換が残っている
    if before is None or not before.enabled:
        return "checked"
    # 適用中の変換: 今の誤変換は補正で消えているため、新しい誤変換だけを確認できる
    return "unavailable" if before.wrong == after.wrong else "partial"


def _find_excerpt(text: str, wrong: str) -> str | None:
    """最初に誤変換を含む行の、誤変換と前後の文字を返す。無ければ None。行の頭の話者のラベルは除く。"""
    for line in text.split("\n"):
        _label, body = split_speaker_label(line)
        index = body.find(wrong)
        if index >= 0:
            start = max(0, index - EXAMPLE_CONTEXT_CHARS)
            return body[start : index + len(wrong) + EXAMPLE_CONTEXT_CHARS]
    return None


# === 警告 ===


@dataclass(frozen=True, slots=True, kw_only=True)
class _OrderedEntry:
    """補正に適用される順に並べた、オンの変換 1 件。"""

    glossary: str
    position: int
    entry: GlossaryEntry


def list_warnings(
    state: EditingState, rows: Sequence[GlossaryEntry], changes: Sequence[ChangeOutcome]
) -> list[ChangeWarning]:
    """変更を全て適用した後の変換から、警告を変更の順に並べる。"""
    warnings: list[ChangeWarning] = []

    # 1. 補正に適用される順の、オンの変換の並びを作る（使用中でなければ、書き込む用語集だけ）
    target_name = state.target.name
    if _is_in_use(state):
        glossaries = [
            (snapshot.name, rows if snapshot.name == target_name else snapshot.rows)
            for snapshot in state.active
        ]
    else:
        # 2. 使用中でないことを、使用中の用語集の名前とともに知らせる
        glossaries = [(target_name, rows)]
        names = "、".join(snapshot.name for snapshot in state.active)
        warnings.append(
            _make_warning(
                "not_in_use",
                None,
                f"使用中でない用語集のため、補正に適用されません。使用中の用語集: {names}",
            )
        )
    ordered = [
        _OrderedEntry(glossary=name, position=position, entry=entry)
        for name, entries in glossaries
        for position, entry in enumerate(entries, start=1)
        if entry.enabled and entry.wrong
    ]

    # 3. 後がオンの追加・修正ごとに調べる
    for index, change in enumerate(changes):
        after = change.after
        if after is None or not after.enabled:
            continue
        place = next(
            place
            for place, item in enumerate(ordered)
            if item.glossary == target_name and item.position == after.position
        )
        warnings += _list_entry_warnings(ordered, place, index)
    return warnings


def _is_in_use(state: EditingState) -> bool:
    """書き込む用語集を、選んでいるプリセットが使用するか。"""
    return any(snapshot.name == state.target.name for snapshot in state.active)


def _make_warning(
    kind: WarningKind,
    change_index: int | None,
    message: str,
    *,
    related: Sequence[_OrderedEntry] = (),
    is_effective: bool | None = None,
    final_text: str | None = None,
) -> ChangeWarning:
    """警告を作る。関係する変換は、並びの順で最初の 1 件と総数を入れる。"""
    first = related[0] if related else None
    return ChangeWarning(
        kind=kind,
        change_index=change_index,
        message=_clip(message, WARNING_MESSAGE_MAX_CHARS),
        related=None
        if first is None
        else RelatedEntry(
            glossary=first.glossary,
            position=first.position,
            wrong=first.entry.wrong,
            right=first.entry.right,
        ),
        related_count=len(related),
        is_effective=is_effective,
        final_text=final_text,
    )


def _final_text(text: str, entries: Sequence[GlossaryEntry]) -> str:
    """文字に、並びの変換を全て適用した後の表記を返す。"""
    final, _applied = replace_glossary(text, entries)
    return final


def _list_entry_warnings(
    ordered: Sequence[_OrderedEntry], place: int, change_index: int
) -> list[ChangeWarning]:
    """並びの place 番目の変換 1 件の警告を並べる。"""
    target = ordered[place]
    wrong, right = target.entry.wrong, target.entry.right
    warnings: list[ChangeWarning] = []
    if len(wrong) <= SHORT_WRONG_MAX_CHARS:
        warnings.append(
            _make_warning(
                "short_wrong",
                change_index,
                "短い誤変換は、普段の言葉まで置き換えるおそれがあります。前後の言葉を含めた長い言い回しでの登録を勧めます",
            )
        )
    if not right:
        warnings.append(
            _make_warning(
                "deletes_text",
                change_index,
                "正しい表記が空のため、誤変換を文字から削除します",
            )
        )
    same = [item for item in ordered if item is not target and item.entry.wrong == wrong]
    if same:
        is_effective = all(item.entry.wrong != wrong for item in ordered[:place])
        warnings.append(
            _make_warning(
                "duplicate",
                change_index,
                "同じ誤変換の変換があります。この変換が先に並ぶため、関係する変換は適用されなくなります"
                if is_effective
                else "同じ誤変換の変換が先に並ぶため、この変換は適用されません。関係する変換の修正を勧めます",
                related=same,
                is_effective=is_effective,
            )
        )
    return warnings + _list_order_warnings(ordered, place, change_index)


def _list_order_warnings(
    ordered: Sequence[_OrderedEntry], place: int, change_index: int
) -> list[ChangeWarning]:
    """並びの place 番目の変換 1 件の、適用の順による警告（連鎖と、適用されない変換）を並べる。"""
    target = ordered[place]
    wrong, right = target.entry.wrong, target.entry.right
    earlier, later = ordered[:place], ordered[place + 1 :]
    entries = [item.entry for item in ordered]
    warnings: list[ChangeWarning] = []

    # 先に並ぶ変換の結果を置き換える
    if related := [item for item in earlier if wrong in item.entry.right]:
        warnings.append(
            _make_warning(
                "replaces_result",
                change_index,
                "先に適用される変換の結果を、この変換がさらに置き換えます。最終の表記を確認してください",
                related=related,
                final_text=_final_text(related[0].entry.wrong, entries),
            )
        )
    # 結果を後に並ぶ変換が置き換える
    if related := [item for item in later if item.entry.wrong in right]:
        warnings.append(
            _make_warning(
                "result_replaced",
                change_index,
                "この変換の結果を、後に適用される変換がさらに置き換えます。最終の表記を確認してください",
                related=related,
                final_text=_final_text(wrong, entries),
            )
        )
    # 先に並ぶ短い変換が、誤変換の一部を置き換える
    if related := [
        item for item in earlier if item.entry.wrong in wrong and item.entry.wrong != wrong
    ]:
        first = related[0]
        warnings.append(
            _make_warning(
                "shadowed",
                change_index,
                "先に並ぶ短い変換のため適用されません。その変換を削除し、この変換より後に追加し直す変更を同じ依頼に加えてください"
                if first.glossary == target.glossary
                else f"先に並ぶ用語集「{_clip(first.glossary, GLOSSARY_NAME_MAX_CHARS)}」の短い変換のため適用されません。その変換の修正か削除を勧めます",
                related=related,
                final_text=_final_text(wrong, entries),
            )
        )
    # 後に並ぶ長い変換の、誤変換の一部を先に置き換える
    if related := [
        item for item in later if wrong in item.entry.wrong and item.entry.wrong != wrong
    ]:
        warnings.append(
            _make_warning(
                "shadows_other",
                change_index,
                "後に並ぶ長い変換の誤変換の一部を先に置き換えるため、その変換が適用されなくなります",
                related=related,
                final_text=_final_text(related[0].entry.wrong, entries),
            )
        )
    return warnings


# === 影響の確認と書き込み ===


def check_changes(
    deps: GlossaryToolDeps,
    glossary: str,
    changes: Sequence[AddChange | UpdateChange | DeleteChange],
) -> CheckResult:
    """変更を書き込まずに検査し、影響と確認の ID を返却する。"""
    # 1. 状態を読み込む
    state = read_editing_state(deps, glossary)
    if state.target.error is not None:
        msg = f"用語集「{glossary}」を読み込めないため、変更できません（{state.target.error}）"
        raise GlossaryEditError(msg)

    # 2. 変更を適用した後の行を作り、3. 履歴への影響と、4. 警告を求める
    rows, outcomes = plan_changes(state.target.rows, changes)
    history = deps.read_history(CHECK_HISTORY_LIMIT)
    checked = [check_history(outcome, history.texts) for outcome in outcomes]
    warnings = list_warnings(state, rows, outcomes)

    # 5. 書き込む内容を控える
    check_id = deps.checks.add(PreparedEdit(state=state, rows=tuple(rows), changes=tuple(outcomes)))

    # 6. 設定画面で登録した長い値を切って返却する（控える内容は切らない）
    return CheckResult(
        check_id=check_id,
        glossary=glossary,
        applies_to_next_transcription=_is_in_use(state),
        changes=[
            replace(change, before=_clip_placed(change.before), after=_clip_placed(change.after))
            for change in checked
        ],
        history=_summarize_history(history),
        warnings=[_clip_warning(warning) for warning in warnings],
        skipped_glossaries=[
            SkippedGlossary(name=snapshot.name, reason=snapshot.error)
            for snapshot in state.active
            if snapshot.error is not None
        ],
    )


def _summarize_history(history: RecentTexts) -> CheckedHistory:
    """確認した履歴の件数と期間をまとめる。"""
    texts = history.texts
    return CheckedHistory(
        checked_count=len(texts),
        oldest_at=texts[-1].recorded_at if texts else None,
        newest_at=texts[0].recorded_at if texts else None,
        truncated=history.truncated,
    )


def _clip(text: str, limit: int = ENTRY_TEXT_MAX_CHARS) -> str:
    """上限を超える文字を切り、末尾を「…」にする。"""
    return text if len(text) <= limit else text[: limit - len(ELLIPSIS)] + ELLIPSIS


def _clip_placed(entry: PlacedEntry | None) -> PlacedEntry | None:
    """変換の長い値を切る。"""
    if entry is None:
        return None
    return replace(entry, wrong=_clip(entry.wrong), right=_clip(entry.right))


def _clip_warning(warning: ChangeWarning) -> ChangeWarning:
    """警告の、関係する変換と最終の表記の長い値を切る。"""
    related = warning.related
    return replace(
        warning,
        related=None
        if related is None
        else replace(related, wrong=_clip(related.wrong), right=_clip(related.right)),
        final_text=None if warning.final_text is None else _clip(warning.final_text),
    )


def apply_changes(deps: GlossaryToolDeps, check_id: str, *, user_confirmed: bool) -> ApplyResult:
    """確認した変更を用語集へ書き込む。"""
    # 1. ユーザーの確認を取った申告が無ければ断る
    if not user_confirmed:
        msg = "影響の確認結果をユーザーに示し、書き込んでよいと確認を取ってから、user_confirmed を true にして呼び直してください"
        raise GlossaryEditError(msg)

    # 2. 設定画面を開く処理・ほかの書き込みと 1 つずつにする
    with deps.edit_gate.hold() as is_settings_open:
        # 3. 控えを取り出す
        edit = deps.checks.get(check_id)
        if edit is None:
            msg = "check_id が無効です（使用済みか、常駐アプリの再起動などで捨てられた）。影響の確認からやり直してください"
            raise GlossaryEditError(msg)

        # 4. 設定画面を開いていれば断る（控えは残す）
        if is_settings_open:
            msg = "voice-paste の設定画面を開いている間は書き込めません。設定画面を閉じてから、同じ check_id で呼び直してください"
            raise GlossaryEditError(msg)

        # 5. 確認したときの状態と比べる
        name = edit.state.target.name
        if _has_changed(deps, edit.state):
            msg = f"確認の後に用語集「{name}」か、使用中の用語集・プリセットが変わったため、書き込みませんでした。影響の確認からやり直してください"
            raise GlossaryEditError(msg)

        # 6. 控えた行を書き込む
        try:
            save_glossary(edit.state.target.path, edit.rows)
        except OSError as error:
            # 書き込めない: 控えを残し、原因を除いた後に同じ ID で書き込めるようにする
            logger.exception("Claude Code からの用語集の書き込みに失敗した（%s）", name)
            msg = f"用語集「{name}」へ書き込めませんでした（{error}）。原因を除いてから、同じ check_id で呼び直してください"
            raise GlossaryEditError(msg) from error

        # 7. 控えを捨てる
        deps.checks.discard(check_id)
    logger.info("Claude Code から用語集を書き込んだ（%s・%s 件）", name, len(edit.changes))
    return ApplyResult(
        glossary=name,
        applies_to_next_transcription=_is_in_use(edit.state),
        # 影響の確認と同じく、設定画面で登録した長い値を切って返却する
        changes=[
            replace(change, before=_clip_placed(change.before), after=_clip_placed(change.after))
            for change in edit.changes
        ],
    )


def _has_changed(deps: GlossaryToolDeps, checked: EditingState) -> bool:
    """確認したときから、用語集かプリセットが変わったか。"""
    try:
        return read_editing_state(deps, checked.target.name) != checked
    except GlossaryEditError:
        # 書き込む用語集が一覧から無くなった
        return True
