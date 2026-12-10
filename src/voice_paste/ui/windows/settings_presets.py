"""設定画面の種類ごとのタブに置く、カスタムプリセットの一覧。"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from typing_extensions import TypedDict

from voice_paste.shared.settings import PRESETS_FIELD_NAME, PresetBase
from voice_paste.ui.windows.settings_fields import connect_changed, set_invalid
from voice_paste.ui.windows.window_parts import IconButton, without_arguments

if TYPE_CHECKING:
    from collections.abc import Sequence


class PresetValues(TypedDict, extra_items=str | bool):
    """一覧の 1 件のプリセットの、設定の検証の前の値（presets[] の 1 件と同じ構造）。

    種類ごとに違う欄（PresetBase に無い項目）は、PEP 728 の extra_items で受ける。
    """

    kind: str
    """プリセットの種類（この一覧の kind）。"""

    enabled: bool
    """有効の切り替えの値。"""

    title: str
    """タイトルの欄の値。"""

    url: str
    """URL の欄の値。"""

    hotkey: str
    """確定のホットキー（parse_hotkey で pynput の書式に戻した値。空は空文字）。"""


COMMON_ATTRIBUTES: tuple[str, ...] = tuple(PresetBase.model_fields)
"""どの種類のプリセットも持つ項目（種類ごとに違う欄はこれ以外の項目）。"""

PRESET_FIELD_LABELS: dict[str, str] = {
    "enabled": "有効の切り替え",
    "title": "タイトル",
    "url": "URL",
    "hotkey": "確定のホットキー",
    "send_enter": "Enter まで送信",
    "authorization": "Authorization",
}
"""プリセットの項目ごとの、画面の欄の名前（エラーの一覧にも出す）。"""

TITLE_PLACEHOLDER: str = "録音の画面のボタンに出す名前"
"""タイトルの欄のプレースホルダ。"""

UNTITLED_TEXT: str = "（タイトル未入力）"
"""タイトルが空のときに、まとまりの頭に出す表示。"""

ENABLED_TEXT: str = "有効"
DISABLED_TEXT: str = "無効"
"""有効の切り替えの右に出す、今の状態の文字。"""


def _preset_name(position: int, title: str) -> str:
    """読み上げとエラーの一覧に使うプリセットの呼び方（タイトルが空ならそのタブの中の何件目か）。"""
    return title or f"プリセット {position + 1} 件目"


class _PresetRow:
    """プリセット 1 件の欄の部品と、欄の下のエラーの文。"""

    def __init__(self, container: QWidget, widgets: dict[str, QWidget]) -> None:
        self.container = container
        self.widgets = widgets
        self.error_labels: dict[str, QLabel] = {}


class PresetListPanel(QWidget):
    """設定画面の 1 つの種類のタブに置く、プリセットのまとまりの縦の並びと「プリセット追加」。"""

    changed = Signal()
    """追加・削除・並べ替え・欄の入力で値が変わった（設定画面が変えた欄の数えに使う）。"""

    capturing = Signal(bool)
    """確定のホットキーの欄が入力待ちに入った（True）・抜けた（False）。"""

    def __init__(
        self, kind: str, model: type[PresetBase], title: str, parent: QWidget | None = None
    ) -> None:
        """この一覧が受け持つプリセットの種類・その種類の設定のモデル・種類の名前で、空の一覧を作る。"""
        super().__init__(parent)
        self.kind = kind
        self._model = model
        self._rows: list[_PresetRow] = []
        self._ids: list[int] = []
        self._baseline_count = 0
        self._next_id = 0
        self.setObjectName(f"preset_list_{kind}")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        heading = QLabel("カスタムプリセット")
        heading.setProperty("role", "heading")
        outer.addWidget(heading)

        self._empty_label = QLabel(
            f"{title}のプリセットはまだありません。"
            "追加すると、録音の画面の「カスタムプリセット」にボタンが出ます。"
        )
        self._empty_label.setObjectName(f"preset_empty_{kind}")
        self._empty_label.setWordWrap(True)
        outer.addWidget(self._empty_label)

        self._rows_layout = QVBoxLayout()
        outer.addLayout(self._rows_layout)

        add_button = QPushButton("プリセット追加")
        add_button.setObjectName(f"add_preset_button_{kind}")
        add_button.clicked.connect(self.add_preset)
        outer.addWidget(add_button, alignment=Qt.AlignmentFlag.AlignLeft)

    # --- 値の出し入れ ---

    def set_presets(self, presets: Sequence[PresetBase]) -> None:
        """渡したプリセット（この種類のものだけ）で一覧を作り直す。空なら空の案内を出す。"""
        self._rebuild(
            [self._values_of(preset) for preset in presets], self._number_saved(len(presets))
        )

    def collect(self) -> list[PresetValues]:
        """今の並びのプリセットを、設定と同じ構造の dict の並びにする（kind を含める）。"""
        collected: list[PresetValues] = []
        for row in self._rows:
            widgets = row.widgets
            item = PresetValues(
                kind=self.kind,
                enabled=_checked(widgets["enabled"]),
                title=_text(widgets["title"]),
                url=_text(widgets["url"]),
                hotkey=_hotkey(widgets["hotkey"]),
            )
            # 種類ごとに違う欄（真偽値はチェックボックス、文字は伏せ字の欄）
            for attribute in self._extra_attributes():
                widget = widgets[attribute]
                item[attribute] = (
                    _checked(widget) if isinstance(widget, QCheckBox) else _text(widget)
                )
            collected.append(item)
        return collected

    def add_preset(self) -> None:
        """末尾に空のプリセット（有効。ブラウザ添付は Enter まで送信するがオン）を追加し、タイトルの欄へフォーカスを移して changed を emit する。"""
        values = self.collect()
        values.append(self._empty_preset())
        # 追加したプリセットには、振ったどの番号より大きい番号を振る
        added_id = self._next_id
        self._next_id += 1
        self._rebuild(values, [*self._ids, added_id])
        self._rows[-1].widgets["title"].setFocus()
        self.changed.emit()

    def change_values(self) -> dict[str, object]:
        """変えた欄の数えに使う値を、プリセット 1 つ = 1 キーと、並べ替えの 1 キーで返す。"""
        values: dict[str, object] = {
            f"{PRESETS_FIELD_NAME}.{self.kind}[{preset_id}]": preset
            for preset_id, preset in zip(self._ids, self.collect(), strict=True)
        }
        # 開いたとき・保存したときからあって今も残っているプリセットだけで、番号の小さい順に並んでいるか（追加したプリセットは見ない）
        kept = [preset_id for preset_id in self._ids if preset_id < self._baseline_count]
        values[f"{PRESETS_FIELD_NAME}.{self.kind}.order"] = kept == sorted(kept)
        return values

    def mark_saved(self) -> None:
        """プリセットの番号を、今の並びの順に 0 から振り直す（追加したプリセットも保存したプリセットとして扱う）。保存が書けた後に呼ぶ。"""
        self._ids = self._number_saved(len(self._rows))

    def focus_field(self, position: int, field: str) -> None:
        """この一覧の中の何件目かと項目の名前で欄を探し、フォーカスを移す。"""
        if 0 <= position < len(self._rows) and field in self._rows[position].widgets:
            self._rows[position].widgets[field].setFocus()

    # --- エラーの表示 ---

    def show_error(self, position: int, field: str, message: str) -> None:
        """何件目の項目の欄の下にエラーを出し、欄を赤くする（同じ欄の失敗は重ねて出す）。"""
        row = self._rows[position]
        widget = row.widgets[field]
        label = row.error_labels[field]
        label.setText(f"{label.text()}\n{message}" if label.text() else message)
        label.show()
        set_invalid(widget, invalid=True)

    def clear_errors(self) -> None:
        """前の保存で出したエラーを全て削除する。"""
        for row in self._rows:
            for field, label in row.error_labels.items():
                label.clear()
                label.hide()
                set_invalid(row.widgets[field], invalid=False)

    # --- 組み立て ---

    def _extra_attributes(self) -> list[str]:
        """この種類のモデルの、どの種類も持つ項目でない項目（種類ごとに違う欄）の名前を並びのまま返す。"""
        return [name for name in self._model.model_fields if name not in COMMON_ATTRIBUTES]

    def _empty_preset(self) -> PresetValues:
        """追加するときの空のプリセット（有効。種類ごとに違う欄はモデルの既定）を dict で返す。"""
        values = PresetValues(kind=self.kind, enabled=True, title="", url="", hotkey="")
        for attribute in self._extra_attributes():
            values[attribute] = self._model.model_fields[attribute].get_default()
        return values

    def _values_of(self, preset: PresetBase) -> PresetValues:
        """設定のプリセットを、一覧の 1 件の値にする（種類ごとに違う欄はプリセットの値）。"""
        values = PresetValues(
            kind=preset.kind,
            enabled=preset.enabled,
            title=preset.title,
            url=preset.url,
            hotkey=preset.hotkey,
        )
        for attribute in self._extra_attributes():
            values[attribute] = getattr(preset, attribute)
        return values

    def _number_saved(self, count: int) -> list[int]:
        """保存した件数のプリセットに 0 から番号を振り直し（追加する番号はその次から）、その番号の並びを返す。"""
        self._baseline_count = count
        self._next_id = count
        return list(range(count))

    def _rebuild(self, values: list[PresetValues], ids: list[int]) -> None:
        """プリセットの値の並びと番号の並びで、まとまりを全て作り直す。"""
        self._ids = ids
        while self._rows_layout.count():
            item = self._rows_layout.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._rows = []
        for position, value in enumerate(values):
            self._add_row(position, value, last=position == len(values) - 1)
        self._empty_label.setVisible(not values)

    def _move(self, position: int, offset: int) -> None:
        """プリセットを offset だけ動かす（同じ種類の中だけ）。"""
        values = self.collect()
        target = position + offset
        values[position], values[target] = values[target], values[position]
        ids = list(self._ids)
        ids[position], ids[target] = ids[target], ids[position]
        self._rebuild(values, ids)
        self.changed.emit()

    def _remove(self, position: int) -> None:
        """プリセットを一覧から削除する。"""
        values = self.collect()
        del values[position]
        ids = list(self._ids)
        del ids[position]
        self._rebuild(values, ids)
        self.changed.emit()

    def _add_row(self, position: int, value: PresetValues, *, last: bool) -> None:
        """プリセット 1 件のまとまり（頭に有効・タイトル・上へ・下へ・削除、下に URL・種類ごとの欄・確定のホットキー）を追加する。"""
        # 設定画面と相互に import するため、ホットキーの欄はここで引く
        from voice_paste.ui.windows.settings_window import HotkeyEdit

        title = value["title"]
        frame = QFrame()
        frame.setProperty("role", "surface")
        column = QVBoxLayout(frame)

        # 頭: 有効の切り替えと今の状態の文字・入れたタイトルの表示・上へ・下へ・削除
        head = QHBoxLayout()
        enabled = QCheckBox(ENABLED_TEXT if value["enabled"] else DISABLED_TEXT)
        enabled.setChecked(value["enabled"])

        def on_enabled_toggled(checked: bool) -> None:
            """有効の切り替え: 今の状態の文字を替える。"""
            enabled.setText(ENABLED_TEXT if checked else DISABLED_TEXT)

        enabled.toggled.connect(on_enabled_toggled)
        heading = QLabel()
        heading.setObjectName(f"preset_heading_{position}")
        heading.setProperty("role", "heading")
        up_button = IconButton(f"preset_up_{position}", "arrow_up", "")
        up_button.setEnabled(position > 0)
        up_button.clicked.connect(lambda: self._move(position, -1))
        down_button = IconButton(f"preset_down_{position}", "arrow_down", "")
        down_button.setEnabled(not last)
        down_button.clicked.connect(lambda: self._move(position, 1))
        remove_button = IconButton(f"preset_remove_{position}", "trash", "")
        remove_button.clicked.connect(lambda: self._remove(position))
        head.addWidget(enabled)
        head.addWidget(heading, 1)
        for button in (up_button, down_button, remove_button):
            head.addWidget(button)
        column.addLayout(head)

        # 欄: タイトル・URL・種類ごとに違う欄・確定のホットキー（どれも名前を見せる）
        title_edit = QLineEdit(title)
        title_edit.setPlaceholderText(TITLE_PLACEHOLDER)
        widgets: dict[str, QWidget] = {"enabled": enabled, "title": title_edit}
        row = _PresetRow(frame, widgets)
        url_edit = QLineEdit(value["url"])
        url_edit.setPlaceholderText("https://")
        widgets["url"] = url_edit
        for attribute in self._extra_attributes():
            # basedpyright は extra_items の値を str のキーで引いた型を出さないため、extra_items の型にする
            extra = cast("str | bool", value[attribute])
            widgets[attribute] = self._extra_widget(attribute, extra)
        hotkey_edit = HotkeyEdit(value["hotkey"])
        hotkey_edit.capturing.connect(self.capturing)
        widgets["hotkey"] = hotkey_edit
        clear_button = QPushButton("空にする")
        clear_button.setObjectName(f"preset_hotkey_clear_{position}")
        clear_button.clicked.connect(hotkey_edit.clear_hotkey)

        self._add_field(column, row, "title", title_edit, ())
        for attribute in ("url", *self._extra_attributes(), "hotkey"):
            extras = (clear_button,) if attribute == "hotkey" else ()
            self._add_field(column, row, attribute, widgets[attribute], extras)

        def sync_names() -> None:
            """入れたタイトルで、頭の表示と、操作の読み上げの名前を合わせる（空なら何件目か）。"""
            current = title_edit.text().strip()
            name = _preset_name(position, current)
            heading.setText(current or UNTITLED_TEXT)
            enabled.setAccessibleName(f"{name}を有効にする")
            up_button.set_label(f"{name}を上へ")
            down_button.set_label(f"{name}を下へ")
            remove_button.set_label(f"{name}を削除")
            clear_button.setAccessibleName(f"{name}のホットキーを空にする")

        def sync_clear_button() -> None:
            """ホットキーの欄が空でないときだけ「空にする」を押せるようにする。"""
            clear_button.setEnabled(bool(hotkey_edit.hotkey))

        title_edit.textChanged.connect(without_arguments(sync_names))
        hotkey_edit.textChanged.connect(without_arguments(sync_clear_button))
        sync_names()
        sync_clear_button()

        for attribute, widget in widgets.items():
            widget.setObjectName(f"preset_{attribute}_{position}")
            connect_changed(widget, self.changed.emit)
        self._rows.append(row)
        self._rows_layout.addWidget(frame)

    @staticmethod
    def _extra_widget(attribute: str, value: str | bool) -> QWidget:
        """種類ごとに違う項目の欄を、値の型から作る（真偽値はチェックボックス、文字は伏せ字の欄）。"""
        if isinstance(value, bool):
            check_box = QCheckBox(PRESET_FIELD_LABELS[attribute])
            check_box.setChecked(value)
            return check_box
        line = QLineEdit(str(value))
        line.setEchoMode(QLineEdit.EchoMode.Password)
        return line

    @staticmethod
    def _add_field(
        column: QVBoxLayout,
        row: _PresetRow,
        attribute: str,
        widget: QWidget,
        extras: tuple[QWidget, ...],
    ) -> None:
        """欄 1 つ（名前・部品・欄の下のエラー）をまとまりへ追加する。"""
        # チェックボックスは名前を自分の文字に持つ
        if not isinstance(widget, QCheckBox):
            label = QLabel(PRESET_FIELD_LABELS[attribute])
            label.setProperty("role", "heading")
            label.setBuddy(widget)
            column.addWidget(label)
        control = QHBoxLayout()
        control.addWidget(widget, 1)
        for extra in extras:
            control.addWidget(extra)
        column.addLayout(control)
        PresetListPanel._add_error_label(column, row, attribute)

    @staticmethod
    def _add_error_label(column: QVBoxLayout, row: _PresetRow, attribute: str) -> None:
        """欄の下に出すエラーの文（初めは隠す）を追加する。"""
        error_label = QLabel()
        error_label.setTextFormat(Qt.TextFormat.PlainText)
        error_label.setProperty("role", "error")
        error_label.setWordWrap(True)
        error_label.hide()
        column.addWidget(error_label)
        row.error_labels[attribute] = error_label


def _checked(widget: QWidget) -> bool:
    """チェックボックスの今の状態を返す。"""
    assert isinstance(widget, QCheckBox)  # noqa: S101 真偽値の欄はチェックボックスで作る
    return widget.isChecked()


def _text(widget: QWidget) -> str:
    """文字の欄の今の値（前後の空白を除く）を返す。"""
    assert isinstance(widget, QLineEdit)  # noqa: S101 文字の欄は QLineEdit で作る
    return widget.text().strip()


def _hotkey(widget: QWidget) -> str:
    """ホットキーの欄の今の値（pynput の書式。空は空文字）を返す。"""
    hotkey = getattr(widget, "hotkey", None)
    assert isinstance(hotkey, str)  # noqa: S101 ホットキーの欄は HotkeyEdit で作る
    return hotkey
