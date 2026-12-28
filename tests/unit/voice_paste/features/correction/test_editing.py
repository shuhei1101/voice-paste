"""features/correction/editing.py（GlossaryEditGate・GlossaryCheckStore・read_editing_state・plan_changes・check_history・list_warnings・check_changes・apply_changes）の単体テスト。"""

from __future__ import annotations

import dataclasses
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Literal
from unittest.mock import MagicMock

import pytest

from tests.unit.voice_paste.features.correction.helpers import (
    make_entries,
    make_env,
    make_outcome,
    make_state,
    make_texts,
    warn,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from tests.unit.voice_paste.features.correction.helpers import GlossaryEnv, Row
    from voice_paste.features.correction.types import (
        AddChange,
        DeleteChange,
        PreparedEdit,
        UpdateChange,
    )

    Change = AddChange | UpdateChange | DeleteChange

WAIT_SEC = 10.0
"""別のスレッドの合図を待つ上限。"""

SETTLE_SEC = 0.2
"""起きてはいけないことが起きないのを確かめる時間。"""


def _add(wrong: str, right: str, *, enabled: bool = True) -> AddChange:
    """追加の変更を作る。"""
    from voice_paste.features.correction.types import AddChange

    return AddChange(wrong=wrong, right=right, enabled=enabled)


def _update(
    target: str,
    *,
    wrong: str | None = None,
    right: str | None = None,
    enabled: bool | None = None,
    position: int | None = None,
) -> UpdateChange:
    """修正の変更を作る。"""
    from voice_paste.features.correction.types import EntryTarget, UpdateChange

    return UpdateChange(
        target=EntryTarget(wrong=target, position=position),
        wrong=wrong,
        right=right,
        enabled=enabled,
    )


def _delete(target: str, *, position: int | None = None) -> DeleteChange:
    """削除の変更を作る。"""
    from voice_paste.features.correction.types import DeleteChange, EntryTarget

    return DeleteChange(target=EntryTarget(wrong=target, position=position))


def _make_edit(name: str) -> PreparedEdit:
    """用語集の名前だけが違う、書き込む内容の控えを作る。"""
    from voice_paste.features.correction.types import PreparedEdit

    return PreparedEdit(state=make_state(name, {name: []}), rows=(), changes=())


# === GlossaryEditGate ===


def test_open_settings_when_writing() -> None:
    """書き込みの間は待つ（正常系）。"""
    from voice_paste.features.correction.editing import GlossaryEditGate

    # 準備
    gate = GlossaryEditGate()
    opened = threading.Event()

    def open_settings() -> None:
        """設定画面を開いたことを伝え、戻ったら合図する。"""
        gate.open_settings()
        opened.set()

    thread = threading.Thread(target=open_settings, daemon=True)

    # 実行: 書き込みの排他の中にいる間に、別のスレッドで設定画面を開く
    with gate.hold() as open_while_writing:
        thread.start()
        returned_while_writing = opened.wait(SETTLE_SEC)
    returned_after_writing = opened.wait(WAIT_SEC)
    with gate.hold() as open_after_writing:
        pass

    # 検証
    assert open_while_writing is False
    assert returned_while_writing is False
    assert returned_after_writing is True
    assert open_after_writing is True


def test_close_settings() -> None:
    """閉じた後は書き込める（正常系）。"""
    from voice_paste.features.correction.editing import GlossaryEditGate

    # 準備
    gate = GlossaryEditGate()

    # 実行
    gate.open_settings()
    gate.close_settings()

    # 検証
    with gate.hold() as is_settings_open:
        assert is_settings_open is False


def test_hold_when_error() -> None:
    """例外で抜けても排他を放す（正常系）。"""
    from voice_paste.features.correction.editing import GlossaryEditGate

    # 準備
    gate = GlossaryEditGate()
    with pytest.raises(ValueError, match="書き込みの失敗"), gate.hold():
        raise ValueError("書き込みの失敗")  # noqa: EM101 テストの中で送出する固定の文

    def enter() -> bool:
        """もう一度排他を取る。"""
        with gate.hold() as is_settings_open:
            return is_settings_open

    # 実行: 排他が残っていれば止まるため、別のスレッドで上限を付けて待つ
    result: list[bool] = []
    thread = threading.Thread(target=lambda: result.append(enter()), daemon=True)
    thread.start()
    thread.join(WAIT_SEC)

    # 検証
    assert result == [False]


# === GlossaryCheckStore ===


def test_add_when_full() -> None:
    """上限を超えたら古い順に捨てる（正常系）。"""
    from voice_paste.features.correction.editing import GlossaryCheckStore

    # 準備
    store = GlossaryCheckStore()

    # 実行: 上限の 100 件より 1 件多く控える
    ids = [store.add(_make_edit(str(number))) for number in range(101)]

    # 検証
    assert store.get(ids[0]) is None
    assert store.get(ids[1]) == _make_edit("1")
    assert store.get(ids[100]) == _make_edit("100")


def test_discard() -> None:
    """捨てた控えは取り出せない（正常系）。"""
    from voice_paste.features.correction.editing import GlossaryCheckStore

    # 準備
    store = GlossaryCheckStore()
    check_id = store.add(_make_edit("共通"))

    # 実行
    store.discard(check_id)

    # 検証
    assert store.get(check_id) is None


# === read_editing_state ===


def test_read_editing_state_when_not_found(tmp_path: Path) -> None:
    """無い用語集を断る（異常系）。"""
    from voice_paste.features.correction.editing import read_editing_state
    from voice_paste.shared.errors import GlossaryEditError

    # 準備
    env = make_env(tmp_path, {"共通": [], "会議": []})

    # 実行・検証
    with pytest.raises(GlossaryEditError, match=r"無い用語集.*共通.*会議"):
        read_editing_state(env.deps, "無い用語集")


# === plan_changes ===


def test_plan_changes() -> None:
    """まとめた変更を適用する（正常系）。"""
    from voice_paste.features.correction.editing import plan_changes
    from voice_paste.features.correction.types import ChangeOutcome, PlacedEntry

    # 準備
    rows = make_entries([("くろーど", "Claude"), ("浅いな", "assignee", False), ("ぎっと", "Git")])
    changes = [
        _update("くろーど", right="Claude Code"),
        _delete("浅いな", position=2),
        _add(" デブの位置 ", "dev1"),
        _add("エリアス", "alias", enabled=False),
    ]

    # 実行
    planned, outcomes = plan_changes(rows, changes)

    # 検証
    assert planned == make_entries(
        [
            ("くろーど", "Claude Code"),
            ("ぎっと", "Git"),
            ("デブの位置", "dev1"),
            ("エリアス", "alias", False),
        ]
    )
    assert outcomes == [
        ChangeOutcome(
            op="update",
            before=PlacedEntry(position=1, wrong="くろーど", right="Claude", enabled=True),
            after=PlacedEntry(position=1, wrong="くろーど", right="Claude Code", enabled=True),
        ),
        ChangeOutcome(
            op="delete",
            before=PlacedEntry(position=2, wrong="浅いな", right="assignee", enabled=False),
            after=None,
        ),
        ChangeOutcome(
            op="add",
            before=None,
            after=PlacedEntry(position=3, wrong="デブの位置", right="dev1", enabled=True),
        ),
        ChangeOutcome(
            op="add",
            before=None,
            after=PlacedEntry(position=4, wrong="エリアス", right="alias", enabled=False),
        ),
    ]


def test_plan_changes_when_ambiguous() -> None:
    """1 つに特定できない対象を断る（異常系）。"""
    from voice_paste.features.correction.editing import plan_changes
    from voice_paste.shared.errors import GlossaryEditError

    # 準備
    rows = make_entries([("くろーど", "Claude"), ("ぎっと", "Git"), ("くろーど", "クロード")])

    # 実行・検証
    with pytest.raises(GlossaryEditError, match=r"changes\[0\].*1.*Claude.*3.*クロード"):
        plan_changes(rows, [_delete("くろーど")])


def test_plan_changes_when_position_mismatch() -> None:
    """順番と誤変換が一致しない対象を断る（異常系）。"""
    from voice_paste.features.correction.editing import plan_changes
    from voice_paste.shared.errors import GlossaryEditError

    # 準備
    rows = make_entries([("くろーど", "Claude"), ("ぎっと", "Git")])

    # 実行・検証
    with pytest.raises(GlossaryEditError, match=r"changes\[0\]"):
        plan_changes(rows, [_delete("くろーど", position=2)])


@pytest.mark.parametrize(
    ("make_changes", "message"),
    [
        pytest.param(lambda: [_add(" ", "dev1")], r"changes\[0\]", id="blank_wrong"),
        pytest.param(lambda: [_add("デブ\nの位置", "dev1")], r"changes\[0\]", id="line_break"),
        pytest.param(lambda: [_add("あ" * 51, "dev1")], r"changes\[0\].*50", id="too_long"),
        pytest.param(lambda: [_add("dev1", "dev1")], r"changes\[0\]", id="same_as_right"),
        pytest.param(
            lambda: [_update("くろーど", right="Claude")], r"changes\[0\]", id="nothing_changed"
        ),
        pytest.param(
            lambda: [_update("くろーど", right="Claude Code"), _delete("くろーど")],
            r"changes\[1\]",
            id="same_row_twice",
        ),
    ],
)
def test_plan_changes_when_invalid(make_changes: Callable[[], list[Change]], message: str) -> None:
    """正しくない値を断る（異常系）。"""
    from voice_paste.features.correction.editing import plan_changes
    from voice_paste.shared.errors import GlossaryEditError

    # 準備
    rows = make_entries([("くろーど", "Claude")])
    changes = make_changes()

    # 実行・検証
    with pytest.raises(GlossaryEditError, match=message):
        plan_changes(rows, changes)


@pytest.mark.parametrize("count", [pytest.param(0, id="empty"), pytest.param(7, id="too_many")])
def test_plan_changes_when_count_out_of_range(count: int) -> None:
    """件数の範囲の外を断る（異常系）。"""
    from voice_paste.features.correction.editing import plan_changes
    from voice_paste.shared.errors import GlossaryEditError

    # 準備
    changes = [_add(f"誤変換その{number}", "dev1") for number in range(count)]

    # 実行・検証
    with pytest.raises(GlossaryEditError, match="6 件まで"):
        plan_changes([], changes)


# === check_history ===


def test_check_history() -> None:
    """置き換わる件数と例を返却する（正常系）。"""
    from voice_paste.features.correction.editing import check_history

    # 準備
    texts = make_texts("今日は晴れ", "デブの位置を確認して", "はい\n次はデブの位置です")

    # 実行
    checked = check_history(make_outcome(None, ("デブの位置", "dev1", True)), texts)

    # 検証
    assert checked.history_check == "checked"
    assert checked.affected_count == 2
    assert [example.recorded_at for example in checked.examples] == [
        texts[1].recorded_at,
        texts[2].recorded_at,
    ]
    assert [example.before for example in checked.examples] == [
        "デブの位置を確認して",
        "次はデブの位置です",
    ]
    assert [example.after for example in checked.examples] == ["dev1を確認して", "次はdev1です"]


def test_check_history_when_speaker_label() -> None:
    """話者のラベルを数えない（正常系）。"""
    from voice_paste.features.correction.editing import check_history

    # 実行
    checked = check_history(make_outcome(None, ("話者A", "司会", True)), make_texts("話者A: 返事"))

    # 検証
    assert checked.history_check == "checked"
    assert checked.affected_count == 0
    assert checked.examples == []


def test_check_history_when_many() -> None:
    """例を上限までにする（正常系）。"""
    from voice_paste.features.correction.editing import check_history

    # 準備
    texts = make_texts("くろーど 1", "くろーど 2", "くろーど 3", "くろーど 4")

    # 実行
    checked = check_history(make_outcome(None, ("くろーど", "Claude", True)), texts)

    # 検証
    assert checked.affected_count == 4
    assert [example.after for example in checked.examples] == ["Claude 1", "Claude 2", "Claude 3"]


@pytest.mark.parametrize(
    ("before", "after", "texts"),
    [
        pytest.param(
            ("くろーど", "Claude", True),
            ("くろーど", "Claude Code", True),
            ["くろーど"],
            id="right_changed",
        ),
        pytest.param(
            ("くろーど", "Claude", True), ("くろーど", "Claude", False), ["くろーど"], id="disabled"
        ),
        pytest.param(("くろーど", "Claude", True), None, ["くろーど"], id="deleted"),
        pytest.param(None, ("くろーど", "Claude", False), ["くろーど"], id="added_disabled"),
        pytest.param(None, ("くろーど", "Claude", True), [], id="no_history"),
    ],
)
def test_check_history_when_not_checkable(
    before: tuple[str, str, bool] | None, after: tuple[str, str, bool] | None, texts: list[str]
) -> None:
    """確認できない変更を分ける（正常系）。"""
    from voice_paste.features.correction.editing import check_history

    # 実行
    checked = check_history(make_outcome(before, after), make_texts(*texts))

    # 検証
    assert checked.history_check == "unavailable"
    assert checked.affected_count is None
    assert checked.examples == []


def test_check_history_when_wrong_changed() -> None:
    """新しい誤変換だけを確認する（正常系）。"""
    from voice_paste.features.correction.editing import check_history

    # 準備
    change = make_outcome(("くろーど", "Claude", True), ("くろうど", "Claude", True))

    # 実行
    checked = check_history(change, make_texts("くろうどに聞く", "くろーどに聞く"))

    # 検証
    assert checked.history_check == "partial"
    assert checked.affected_count == 1


# === list_warnings ===

RELATION_KINDS = {"duplicate", "replaces_result", "result_replaced", "shadowed", "shadows_other"}
"""ほかの変換との関係の警告の種類。"""


@pytest.mark.parametrize(
    ("wrong", "right", "kind", "related", "is_effective", "final_text"),
    [
        pytest.param(
            "アジェンだ", "議題", "duplicate", ("会議", "アジェンだ"), True, None, id="duplicate"
        ),
        pytest.param(
            "クロード",
            "Claude",
            "replaces_result",
            ("共通", "くろーど"),
            None,
            "Claude",
            id="replaces_result",
        ),
        pytest.param(
            "あじぇんだ",
            "アジェンだ",
            "result_replaced",
            ("会議", "アジェンだ"),
            None,
            "agenda",
            id="result_replaced",
        ),
    ],
)
def test_list_warnings_when_related(
    wrong: str,
    right: str,
    kind: str,
    related: tuple[str, str],
    is_effective: bool | None,  # noqa: FBT001 parametrize が名前で渡す
    final_text: str | None,
) -> None:
    """重複と連鎖を区別する（正常系）。"""
    # 準備
    state = make_state(
        "共通", {"共通": [("くろーど", "クロード")], "会議": [("アジェンだ", "agenda")]}
    )

    # 実行
    warnings = warn(state, [_add(wrong, right)])

    # 検証
    [warning] = [item for item in warnings if item.kind in RELATION_KINDS]
    assert warning.kind == kind
    assert warning.change_index == 0
    assert warning.related is not None
    assert (warning.related.glossary, warning.related.wrong) == related
    assert warning.related.position == 1
    assert warning.related_count == 1
    assert warning.is_effective is is_effective
    assert warning.final_text == final_text


@pytest.mark.parametrize(
    ("glossaries", "make_changes", "expected"),
    [
        pytest.param(
            {"共通": [("デブ", "dev")], "会議": []},
            lambda: [_add("デブの位置", "dev1")],
            [("shadowed", "デブ", "devの位置", "後に追加")],
            id="shorter_precedes",
        ),
        pytest.param(
            {"共通": [], "会議": [("浅いなの一覧", "assignee の一覧")]},
            lambda: [_add("浅いな", "assignee")],
            [("shadows_other", "浅いなの一覧", "assigneeの一覧", "適用されなく")],
            id="shorter_added",
        ),
        pytest.param(
            {"共通": [("デブ", "dev")], "会議": []},
            lambda: [_delete("デブ"), _add("デブの位置", "dev1"), _add("デブ", "dev")],
            [],
            id="reordered",
        ),
        pytest.param(
            {"会議": [("デブ", "dev")], "共通": []},
            lambda: [_add("デブの位置", "dev1")],
            [("shadowed", "デブ", "devの位置", "会議.*修正か削除")],
            id="shorter_in_other_glossary",
        ),
    ],
)
def test_list_warnings_when_shadowed(
    glossaries: dict[str, list[Row]],
    make_changes: Callable[[], list[Change]],
    expected: list[tuple[str, str, str, str]],
) -> None:
    """並びの順で適用されない変換を示す（正常系）。"""
    # 準備
    state = make_state("共通", glossaries)

    # 実行
    warnings = warn(state, make_changes())

    # 検証
    found = [item for item in warnings if item.kind in RELATION_KINDS]
    assert [
        (item.kind, item.related.wrong if item.related else None, item.final_text) for item in found
    ] == [(kind, wrong, final_text) for kind, wrong, final_text, _message in expected]
    assert all(
        re.search(message, item.message)
        for (*_rest, message), item in zip(expected, found, strict=True)
    )


@pytest.mark.parametrize(
    ("make_changes", "expected"),
    [
        pytest.param(
            lambda: [_delete("くろーど"), _add("くろーど", "Claude")], [], id="delete_and_add"
        ),
        pytest.param(lambda: [_update("くろーど", right="Claude")], [], id="right_changed"),
        pytest.param(
            lambda: [_add("あじぇんだ", "アジェンだ"), _add("アジェンだ", "agenda")],
            [
                (0, "result_replaced", "アジェンだ", "agenda"),
                (1, "replaces_result", "あじぇんだ", "agenda"),
            ],
            id="chained_additions",
        ),
    ],
)
def test_list_warnings_when_same_request(
    make_changes: Callable[[], list[Change]], expected: list[tuple[int, str, str, str]]
) -> None:
    """同じ依頼の変更どうしを、適用した後の並びで判定する（正常系）。"""
    # 準備
    state = make_state("共通", {"共通": [("くろーど", "クロード")]})

    # 実行
    warnings = warn(state, make_changes())

    # 検証
    assert [
        (
            item.change_index,
            item.kind,
            item.related.wrong if item.related else None,
            item.final_text,
        )
        for item in warnings
        if item.kind in RELATION_KINDS
    ] == expected


def test_list_warnings_when_short() -> None:
    """短い変換元の境界（正常系）。"""
    # 準備
    state = make_state("共通", {"共通": []})

    # 実行: 4 字と 5 字の追加
    warnings = warn(state, [_add("浅いなあ", "assignee"), _add("デブの位置", "dev1")])

    # 検証
    [warning] = warnings
    assert warning.kind == "short_wrong"
    assert warning.change_index == 0
    assert "長い言い回し" in warning.message


def test_list_warnings_when_not_in_use() -> None:
    """使用中でない用語集を示す（正常系）。"""
    # 準備
    state = make_state("会議", {"共通": [("デブの位置", "dev1")], "会議": []}, active=["共通"])

    # 実行
    warnings = warn(state, [_add("デブの位置", "dev2")])

    # 検証
    [warning] = warnings
    assert warning.kind == "not_in_use"
    assert warning.change_index is None
    assert "共通" in warning.message


def test_list_warnings_when_disabled() -> None:
    """オフの変換に付けない（正常系）。"""
    # 準備
    state = make_state("共通", {"共通": []})

    # 実行
    warnings = warn(state, [_add("デブ", "", enabled=False)])

    # 検証
    assert warnings == []


# === check_changes ===


def test_check_changes(tmp_path: Path) -> None:
    """影響と確認の ID を返却し、書き込まない（正常系）。"""
    from voice_paste.features.correction.editing import check_changes

    # 準備
    texts = make_texts("デブの位置を確認して", "今日は晴れ")
    env = make_env(tmp_path, {"共通": [("くろーど", "Claude")]}, texts=texts)
    before = env.path("共通").read_bytes()

    # 実行
    result = check_changes(env.deps, "共通", [_add("デブの位置", "dev1")])

    # 検証
    assert env.deps.checks.get(result.check_id) is not None
    assert result.glossary == "共通"
    assert result.applies_to_next_transcription is True
    assert [change.affected_count for change in result.changes] == [1]
    assert result.history.checked_count == 2
    assert result.history.newest_at == texts[0].recorded_at
    assert result.history.oldest_at == texts[1].recorded_at
    assert result.history.truncated is False
    assert result.warnings == []
    assert result.skipped_glossaries == []
    assert env.path("共通").read_bytes() == before


def test_check_changes_when_long_existing_entry(tmp_path: Path) -> None:
    """設定画面で登録した長い値を切る（正常系）。"""
    from voice_paste.features.correction.editing import check_changes

    # 準備
    env = make_env(tmp_path, {"共通": [("くろーど", "x" * 60)]})

    # 実行
    result = check_changes(env.deps, "共通", [_delete("くろーど")])

    # 検証
    [change] = result.changes
    assert change.before is not None
    assert change.before.right == "x" * 49 + "…"


def test_check_changes_when_long_entry_enabled(tmp_path: Path) -> None:
    """オンにした長い変換は、変更の後と例も切る（正常系）。"""
    from voice_paste.features.correction.editing import check_changes

    # 準備
    env = make_env(
        tmp_path, {"共通": [("あ" * 60, "x" * 60, False)]}, texts=make_texts("あ" * 60 + "です")
    )

    # 実行
    result = check_changes(env.deps, "共通", [_update("あ" * 60, enabled=True)])

    # 検証
    [change] = result.changes
    assert change.after is not None
    assert (change.after.wrong, change.after.right) == ("あ" * 49 + "…", "x" * 49 + "…")
    [example] = change.examples
    assert (example.before, example.after) == ("あ" * 49 + "…です", "x" * 49 + "…です")
    edit = env.deps.checks.get(result.check_id)
    assert edit is not None
    assert edit.rows[0].right == "x" * 60


def test_check_changes_when_unreadable(tmp_path: Path) -> None:
    """書き込む用語集を読み込めなければ断る（異常系）。"""
    from voice_paste.features.correction.editing import check_changes
    from voice_paste.shared.errors import GlossaryEditError

    # 準備: 控えが増えないことを、控えの追加を記録して確かめる
    env = make_env(tmp_path, {"壊れた表": None})
    add = MagicMock()
    deps = dataclasses.replace(env.deps, checks=MagicMock(add=add))

    # 実行・検証
    with pytest.raises(GlossaryEditError, match=r"壊れた表.*列がありません"):
        check_changes(deps, "壊れた表", [_add("デブの位置", "dev1")])
    add.assert_not_called()


# === apply_changes ===


def _check(env: GlossaryEnv) -> str:
    """「共通」への「デブの位置」→「dev1」の追加を確認し、確認の ID を返す。"""
    from voice_paste.features.correction.editing import check_changes

    return check_changes(env.deps, "共通", [_add("デブの位置", "dev1")]).check_id


def _make_two_preset_env(tmp_path: Path) -> GlossaryEnv:
    """「共通」と「会議」を使用する「既定」を選び、「共通」だけを使用する「会議用」もある環境を作る。"""
    return make_env(
        tmp_path,
        {"共通": [("くろーど", "Claude")], "会議": []},
        presets={"既定": ["共通", "会議"], "会議用": ["共通"]},
    )


def _keep(_env: GlossaryEnv) -> None:
    """確認の後に何も変えない。"""


def _open_settings(env: GlossaryEnv) -> None:
    """設定画面を開く。"""
    env.deps.edit_gate.open_settings()


def _change_rows(env: GlossaryEnv) -> None:
    """書き込む用語集の変換を変える。"""
    env.write("共通", [("くろーど", "クロード")])


def _change_preset(env: GlossaryEnv) -> None:
    """選んでいるプリセットを変える。"""
    env.use_preset("会議用")


def test_apply_changes(tmp_path: Path) -> None:
    """控えた行を書き込み、控えを捨てる（正常系）。"""
    from voice_paste.features.correction.editing import apply_changes
    from voice_paste.shared.errors import GlossaryEditError

    # 準備
    env = _make_two_preset_env(tmp_path)
    check_id = _check(env)

    # 実行
    result = apply_changes(env.deps, check_id, user_confirmed=True)

    # 検証
    assert result.glossary == "共通"
    assert result.applies_to_next_transcription is True
    assert [change.op for change in result.changes] == ["add"]
    assert env.read("共通") == make_entries([("くろーど", "Claude"), ("デブの位置", "dev1")])
    with pytest.raises(GlossaryEditError, match="影響の確認からやり直"):
        apply_changes(env.deps, check_id, user_confirmed=True)


def test_apply_changes_when_long_existing_entry(tmp_path: Path) -> None:
    """長い値は切って返却し、CSV には切らずに書き込む（正常系）。"""
    from voice_paste.features.correction.editing import apply_changes, check_changes

    # 準備
    env = make_env(tmp_path, {"共通": [("くろーど", "x" * 60)]})
    check_id = check_changes(env.deps, "共通", [_update("くろーど", enabled=False)]).check_id

    # 実行
    result = apply_changes(env.deps, check_id, user_confirmed=True)

    # 検証
    [change] = result.changes
    assert change.before is not None
    assert change.after is not None
    assert (change.before.right, change.after.right) == ("x" * 49 + "…", "x" * 49 + "…")
    assert env.read("共通") == make_entries([("くろーど", "x" * 60, False)])


@pytest.mark.parametrize(
    ("prepare", "check_id", "user_confirmed", "message"),
    [
        pytest.param(_keep, None, False, "ユーザー", id="not_confirmed"),
        pytest.param(_keep, "unknown", True, "影響の確認からやり直", id="unknown_id"),
        pytest.param(
            _open_settings,
            None,
            True,
            "設定画面を閉じ",
            id="settings_open",
        ),
        pytest.param(
            _change_rows,
            None,
            True,
            "変わった.*影響の確認からやり直",
            id="rows_changed",
        ),
        pytest.param(
            _change_preset,
            None,
            True,
            "変わった.*影響の確認からやり直",
            id="preset_changed",
        ),
    ],
)
def test_apply_changes_when_rejected(
    tmp_path: Path,
    prepare: Callable[[GlossaryEnv], None],
    check_id: str | None,
    user_confirmed: bool,  # noqa: FBT001 parametrize が名前で渡す
    message: str,
) -> None:
    """断る場合は書き込まない（異常系）。"""
    from voice_paste.features.correction.editing import apply_changes
    from voice_paste.shared.errors import GlossaryEditError

    # 準備
    env = _make_two_preset_env(tmp_path)
    issued_id = _check(env)
    prepare(env)
    before = env.path("共通").read_bytes()

    # 実行・検証
    with pytest.raises(GlossaryEditError, match=message):
        apply_changes(env.deps, check_id or issued_id, user_confirmed=user_confirmed)
    assert env.path("共通").read_bytes() == before


def test_apply_changes_when_retry_after_settings_closed(tmp_path: Path) -> None:
    """設定画面を閉じた後に同じ ID で書き込める（正常系）。"""
    from voice_paste.features.correction.editing import apply_changes
    from voice_paste.shared.errors import GlossaryEditError

    # 準備: 設定画面を開いている間に断られる
    env = _make_two_preset_env(tmp_path)
    check_id = _check(env)
    env.deps.edit_gate.open_settings()
    with pytest.raises(GlossaryEditError, match="設定画面を閉じ"):
        apply_changes(env.deps, check_id, user_confirmed=True)

    # 実行
    env.deps.edit_gate.close_settings()
    apply_changes(env.deps, check_id, user_confirmed=True)

    # 検証
    assert env.read("共通") == make_entries([("くろーど", "Claude"), ("デブの位置", "dev1")])


def test_apply_changes_when_write_failed(tmp_path: Path) -> None:
    """書き込めない場合は控えを残す（異常系）。"""
    from voice_paste.features.correction.editing import apply_changes
    from voice_paste.shared.errors import GlossaryEditError

    # 準備
    env = _make_two_preset_env(tmp_path)
    check_id = _check(env)

    # 実行・検証: 置き換えに失敗する
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(os, "replace", MagicMock(side_effect=OSError("アクセスが拒否されました")))
        with pytest.raises(GlossaryEditError, match="アクセスが拒否されました"):
            apply_changes(env.deps, check_id, user_confirmed=True)

    # 検証: 差し替えを戻すと、同じ ID で書き込める
    assert env.read("共通") == make_entries([("くろーど", "Claude")])
    apply_changes(env.deps, check_id, user_confirmed=True)
    assert env.read("共通") == make_entries([("くろーど", "Claude"), ("デブの位置", "dev1")])


def test_apply_changes_when_concurrent(tmp_path: Path) -> None:
    """同じ ID の同時の書き込みは 1 回だけ成功する（正常系）。"""
    from voice_paste.features.correction.editing import apply_changes
    from voice_paste.shared.errors import GlossaryEditError

    # 準備
    env = _make_two_preset_env(tmp_path)
    check_id = _check(env)
    barrier = threading.Barrier(2)

    def write(_index: int) -> Literal["applied", "rejected"]:
        """2 つのスレッドがそろってから書き込む。"""
        barrier.wait(WAIT_SEC)
        try:
            apply_changes(env.deps, check_id, user_confirmed=True)
        except GlossaryEditError:
            return "rejected"
        return "applied"

    # 実行
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(write, range(2)))

    # 検証
    assert sorted(results) == ["applied", "rejected"]
    assert env.read("共通") == make_entries([("くろーど", "Claude"), ("デブの位置", "dev1")])
