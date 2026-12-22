"""設定画面（トレイの「設定…」から開く）と、設定画面のホットキーの欄・確認ダイアログ・欄のエラーの文言。"""

from __future__ import annotations

import html
import logging
import re
from functools import partial, reduce
from typing import TYPE_CHECKING, Literal, TypeAliasType, cast, get_args, get_origin

from pydantic import BaseModel, ValidationError
from PySide6.QtCore import QEvent, QKeyCombination, QObject, Qt, Signal
from PySide6.QtGui import (
    QAccessible,
    QAccessibleAnnouncementEvent,
    QCloseEvent,
    QFocusEvent,
    QKeyEvent,
    QMouseEvent,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTabBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from voice_paste.shared.errors import HotkeyError, SettingsError
from voice_paste.shared.os_kind import CURRENT_OS, OsKind
from voice_paste.shared.settings import (
    EDGE_PHRASE_WILDCARD_ONLY_ERROR_TYPE,
    EDGE_PHRASES_FIELD_NAME,
    GLOSSARIES_FIELD_NAME,
    GLOSSARY_NAME_OVERLAP_ERROR_TYPE,
    GLOSSARY_PRESET_HOTKEYS_FIELD_NAME,
    GLOSSARY_PRESET_MISSING_ERROR_TYPE,
    GLOSSARY_PRESET_NAME_OVERLAP_ERROR_TYPE,
    GLOSSARY_PRESETS_FIELD_NAME,
    HINT_MAX_BYTES,
    HINT_PRESET_NAME_OVERLAP_ERROR_TYPE,
    HINT_PRESETS_FIELD_NAME,
    HINT_READING_CONFLICT_ERROR_TYPE,
    HINT_READING_NOT_KANA_ERROR_TYPE,
    HINT_READINGS_LENGTH_ERROR_TYPE,
    HINT_TOO_LONG_ERROR_TYPE,
    HINT_WORD_EMPTY_ERROR_TYPE,
    HINT_WORD_SEPARATOR_ERROR_TYPE,
    HOTKEY_OVERLAP_ERROR_TYPE,
    OUTPUTS_FIELD_NAME,
    PRESET_OPTIONS_FIELD_NAME,
    PRESETS_FIELD_NAME,
    RELOAD_RESTART,
    WEB_ORIGIN_FORM_ERROR_TYPE,
    OutputSettingsBase,
    Settings,
    field_extra,
    format_error_location,
    list_engine_file_errors,
)
from voice_paste.ui.windows.settings_edge_phrases import EdgePhrasePanel
from voice_paste.ui.windows.settings_fields import (
    WHISPER_MODEL_CHOICES,
    Field,
    checked_choices,
    choice_labels,
    connect_changed,
    key_tokens,
    make_check_box,
    make_check_box_group,
    make_combo,
    make_line_edit,
    make_plain_text,
    make_radio_group,
    make_slider,
    plain_text_lines,
    reload_of,
    selected_combo,
    selected_radio,
    set_nested,
    value_at,
)
from voice_paste.ui.windows.settings_glossaries import (
    ROW_ERROR_MESSAGES,
    GlossaryField,
    GlossaryPanel,
)
from voice_paste.ui.windows.settings_hints import HintPresetPanel
from voice_paste.ui.windows.settings_presets import (
    PRESET_FIELD_LABELS,
    PresetListPanel,
    PresetValues,
)
from voice_paste.ui.windows.settings_shortcuts import ShortcutField, ShortcutPanel

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from pydantic.fields import FieldInfo
    from pydantic_core import ErrorDetails

    from voice_paste.ui.controller import UiDeps

logger = logging.getLogger(__name__)

WINDOW_TITLE: str = "voice-paste の設定"
"""設定画面と確認ダイアログの窓のタイトル。"""

MIN_WIDTH_PX: int = 720
"""設定画面の最小の幅（欄の名前と設定のキーが語の途中で折り返さない幅）。"""

GROUP_MENU_MIN_WIDTH_PX: int = 160
"""まとまりのメニューの幅の下限（px）。Windows の項目は縦のスクロールバーが出ていなければこの幅に収まる。"""

GROUP_MENU_MARGIN_PX: int = 4
"""まとまりのメニューの最も長い項目の幅に加える余白（px）。項目の末尾が枠に触れないようにする。"""

ENGINE_TABS_FIELD_NAME: str = "engine_tabs"
"""FIELD_LAYOUT「文字起こし」の並びで、エンジンのタブを配置する位置を示す名前（_populate が _add_engine_tabs を呼ぶ）。"""

ENGINE_KEY: str = "transcription.engine"
"""文字起こしのエンジンの選択の欄の設定のキー。"""

SHORTCUT_GROUP: str = "ショートカット"
"""用語集のプリセットを切り替えるショートカットのまとまりの名前。"""

DEFAULT_GROUP: str = "出力先"
"""設定画面を開いたときに選ぶまとまり。"""

GROUP_NAMES: tuple[str, ...] = (
    SHORTCUT_GROUP,
    DEFAULT_GROUP,
    "ホットキー",
    "録音",
    "文字起こし",
    "表記のヒント",
    "用語集",
    "ハルシネーション",
    "画面",
    "履歴とログ",
    "API",
)
"""まとまりのメニューの並び（開いたときは DEFAULT_GROUP を選ぶ）。プリセットの種類のまとまりは、DEFAULT_GROUP のすぐ下に UiDeps.preset_kind_titles の並びで差し込む。"""

FIELD_LAYOUT: dict[str, tuple[str, ...]] = {
    SHORTCUT_GROUP: (GLOSSARY_PRESET_HOTKEYS_FIELD_NAME,),
    DEFAULT_GROUP: (OUTPUTS_FIELD_NAME,),
    "ホットキー": ("hotkeys.start", "hotkeys.pause", "hotkeys.cancel", "keyboard.paste_key"),
    "録音": (
        "recording.keep_display_on",
        "recording.lower_volume",
        "recording.hide_window",
        "recording.volume_percent",
        "recording.fade_sec",
        "recording.cancel_grace_sec",
    ),
    "文字起こし": (ENGINE_KEY, ENGINE_TABS_FIELD_NAME),
    "表記のヒント": (HINT_PRESETS_FIELD_NAME,),
    "用語集": (GLOSSARIES_FIELD_NAME,),
    "ハルシネーション": (EDGE_PHRASES_FIELD_NAME,),
    "画面": (
        "ui.theme",
        "ui.topmost",
        "ui.follow_cursor",
        "ui.position",
        "ui.wave_gain",
        "ui.show_hotkeys",
        "ui.transcribing_show_hotkeys",
    ),
    "履歴とログ": (
        "history.enabled",
        "history.retention_days",
        "logging.retention_days",
        "logging.level",
    ),
    "API": (
        "api.port",
        "api.allowed_callback_hosts",
        "api.allowed_web_origins",
        "api.continuous.min_silence_sec",
        "api.continuous.session_limit_sec",
        "diarization.idle_stop_minutes",
        "line_breaks.min_silence_sec",
    ),
}
"""まとまりごとの欄の並び。型から決まる部品はそのまま使い、型から決まらない部品は下の集合で決める。"""

HOTKEY_KEYS: frozenset[str] = frozenset(
    {"hotkeys.start", "hotkeys.pause", "hotkeys.cancel", "keyboard.paste_key"}
)
"""ホットキーの欄にするキー（出力先・プリセットの hotkey は出力先・プリセットの欄が同じ部品にする）。"""

SLIDER_KEYS: frozenset[str] = frozenset({"recording.volume_percent"})
"""つまみにするキー。"""

COMBO_KEYS: frozenset[str] = frozenset(
    {"transcription.engine", "transcription.local_whisper.model"}
)
"""選択の欄にするキー。"""

OUTPUT_COMMON_FIELD_NAMES: frozenset[str] = frozenset(OutputSettingsBase.model_fields)
"""全ての出力先が持つ項目（id・enabled・hotkey）。出力先の欄はこれ以外の項目を、型から決めた部品で並べる。"""

OUTPUT_NOTE_KEY: str = "note"
"""項目の json_schema_extra で、欄の下に出す補助文を持つキー。"""

SCALAR_TYPES: tuple[object, ...] = (int, float, str)
"""1 行の入力欄で入れる項目の型。"""

CHOICE_LABELS_KEY: str = "choice_labels"
"""項目の json_schema_extra のうち、リテラルの列挙の一覧のチェックボックスの名前（値 → 名前）を持つキー。"""

MODIFIER_NAMES_BY_OS: dict[OsKind, dict[str, str]] = {
    OsKind.WINDOWS: {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "cmd": "Win"},
    OsKind.LINUX: {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "cmd": "Super"},
}
"""OS ごとの、pynput の修飾キーの名前ごとの画面の名前。Ubuntu（GNOME）は Windows キーを Super と表す。"""

IGNORED_KEYS: frozenset[Qt.Key] = frozenset(
    {
        Qt.Key.Key_Control,
        Qt.Key.Key_Shift,
        Qt.Key.Key_Alt,
        Qt.Key.Key_Meta,
        Qt.Key.Key_AltGr,
        Qt.Key.Key_Tab,
        Qt.Key.Key_Backtab,
        Qt.Key.Key_Escape,
    }
)
"""ホットキーの組み合わせに入れないキー（修飾キーだけ・欄の移動の Tab・画面の取り消しの Esc）。"""

SPECIAL_KEY_NAMES: dict[Qt.Key, str] = {
    Qt.Key.Key_Space: "<space>",
    Qt.Key.Key_Return: "<enter>",
    Qt.Key.Key_Enter: "<enter>",
    Qt.Key.Key_Backspace: "<backspace>",
    Qt.Key.Key_Delete: "<delete>",
    Qt.Key.Key_Insert: "<insert>",
    Qt.Key.Key_Home: "<home>",
    Qt.Key.Key_End: "<end>",
    Qt.Key.Key_PageUp: "<page_up>",
    Qt.Key.Key_PageDown: "<page_down>",
    Qt.Key.Key_Up: "<up>",
    Qt.Key.Key_Down: "<down>",
    Qt.Key.Key_Left: "<left>",
    Qt.Key.Key_Right: "<right>",
}
"""文字でないキーの、pynput の書式での名前（F キーは別に扱う）。"""

FUNCTION_KEY_LAST: int = 24
"""ホットキーに使える F キーの最後の番号（F1〜F24）。"""

ASCII_PRINTABLE_FIRST: int = 0x21
ASCII_PRINTABLE_LAST: int = 0x7E
"""ホットキーに使う文字のキーの範囲（空白を除く ASCII の印字できる文字）。"""

HOTKEY_SEPARATOR: str = "+"
"""pynput の書式で、キーの組み合わせを区切る文字。"""

NUMBER_ERROR_TYPES: frozenset[str] = frozenset({"float_parsing", "int_parsing", "int_from_float"})
"""数値でない文字が入ったときの失敗の種類。"""

RANGE_ERROR_TYPES: frozenset[str] = frozenset(
    {"greater_than_equal", "less_than_equal", "greater_than", "less_than"}
)
"""数値が範囲の外のときの失敗の種類。"""

SHORTCUT_KEY_PATTERN: re.Pattern[str] = re.compile(
    rf"^{GLOSSARY_PRESET_HOTKEYS_FIELD_NAME}\[(\d+)\]\.(hotkey|preset)$"
)
"""ショートカットの欄の失敗のキー（`glossary_preset_hotkeys[1].hotkey`）を、何行目かと項目に分ける。"""

SHORTCUT_FIELD_LABELS: dict[ShortcutField, str] = {
    "hotkey": "キーの組み合わせ",
    "preset": "切り替える用語集のプリセット",
}
"""ショートカットの欄の名前（エラーの一覧に出す）。"""

PRESET_KEY_PATTERN: re.Pattern[str] = re.compile(rf"^{PRESETS_FIELD_NAME}\[(\d+)\]\.(\w+)$")
"""プリセットの欄の失敗のキー（`presets[2].url`）を、設定の全体の中の添字と項目の名前に分ける。"""

GLOSSARY_KEY_PATTERN: re.Pattern[str] = re.compile(
    rf"^{GLOSSARIES_FIELD_NAME}\[(\d+)\]\.(?:(name)|rows\[(\d+)\]\.(wrong|right))$"
)
"""用語集の欄の失敗のキー（`glossaries[2].name`・`glossaries[2].rows[1].wrong`）を、何件目か・項目・何行目かに分ける。"""

GLOSSARY_PRESET_KEY_PATTERN: re.Pattern[str] = re.compile(
    rf"^{GLOSSARY_PRESETS_FIELD_NAME}\[(\d+)\]\.name$"
)
"""用語集のプリセットの欄の失敗のキー（`glossary_presets[2].name`）を、何件目かに分ける。"""

GLOSSARY_FIELD_LABELS: dict[str, str] = {"name": "名前", "wrong": "誤変換", "right": "正しい表記"}
"""用語集の欄の名前（エラーの一覧に出す）。"""

GLOSSARY_NAME_HINT: str = "別の名前にしてください。"
"""名前が重なるときの欄の下の文言の末尾（エラーの一覧には出さない）。"""

HINT_KEY_PATTERN: re.Pattern[str] = re.compile(
    rf"^{HINT_PRESETS_FIELD_NAME}(?:\[(\d+)\]\.(?:(name)|(words|readings)\[(\d+)\]))?$"
)
"""表記のヒントの欄の失敗のキー（`hint_presets`・`hint_presets[1].name`・`hint_presets[1].words[3]`・`hint_presets[1].readings[3]`）を、何件目か・項目・何つ目の単語かに分ける。"""

EDGE_KEY_PATTERN: re.Pattern[str] = re.compile(rf"^{EDGE_PHRASES_FIELD_NAME}\[(\d+)\]\.text$")
"""文頭・文末から削除する文言の欄の失敗のキー（`edge_phrases[1].text`）を、何行目かに分ける。"""

EDGE_WILDCARD_ONLY_MESSAGE: str = (
    "* だけの文言は、文頭・文末の行を丸ごと削除します。削除したい文言を入れてください。"
)
"""文言が `*` だけのときの欄の下とエラーの一覧の文言。"""

HINT_LENGTH_LABEL: str = "有効なヒントの長さ"
"""有効なヒントの長さの失敗を、エラーの一覧に出す呼び方。"""

PRESET_URL_EXAMPLE: str = "https://example.com/hook"
"""プリセットの URL が空のときの文言に出す例。"""

OPTION_NOTES: dict[str, str] = {
    "recording.cancel_grace_sec": (
        "録音を始めてからこの秒数の間に取り消すと、録音の画面をすぐ閉じ、録音はこの秒数が経ってから捨てる。0 にすると、取り消したその場で捨てる。"
    ),
    "recording.keep_display_on": (
        "オンにすると、録音を始めてから終えるまで、PC の画面が自動で暗くならず、スクリーンセーバーも動かない。"
        "録音を終えると OS の設定どおりに戻る。"
    ),
    "preset_options.browser.open_delay_sec": "貼り付けてから Enter を送信するまでの秒数は「出力先」の値を使う。",
    "preset_options.endpoint.timeout_sec": (
        "既定は 1.5 秒で、10 秒まで入れられる。この秒数で届かなければ、再送せずにトレイで通知する。"
    ),
}
"""欄の下に出す補助文（欄のキーごと）。"""


# === まとまりのメニュー ===


def group_menu_width(menu: QListWidget) -> int:
    """まとまりのメニューの幅を、下限を守りつつ最も長い項目が横のスクロールバーなしで収まる幅にする。"""
    # 1. スタイルシート（項目の余白）を当ててから、最も長い項目の幅を測る
    menu.ensurePolished()
    width = menu.sizeHintForColumn(0) + menu.frameWidth() * 2 + GROUP_MENU_MARGIN_PX

    # 2. 縦のスクロールバーが出ていれば、その幅も加える
    scroll_bar = menu.verticalScrollBar()
    if scroll_bar.maximum() > 0:
        width += scroll_bar.sizeHint().width()

    # 3. 下限より狭ければ下限にする
    return max(width, GROUP_MENU_MIN_WIDTH_PX)


# === ホットキーの表示・読み取り ===


def format_hotkey(hotkey: str, *, os_kind: OsKind = CURRENT_OS) -> str:
    """pynput の書式（`<ctrl>+<alt>+d`）を画面の表記（`Ctrl+Alt+D`）にする。修飾キーの名前は os_kind の OS のもの。"""
    modifier_names = MODIFIER_NAMES_BY_OS[os_kind]
    parts: list[str] = []
    for part in hotkey.split(HOTKEY_SEPARATOR):
        # `<...>` は修飾キーか名前のあるキー、そうでなければ文字のキー
        if part.startswith("<") and part.endswith(">"):
            name = part[1:-1]
            parts.append(
                modifier_names.get(name) or "".join(word.capitalize() for word in name.split("_"))
            )
        else:
            parts.append(part.upper())
    return HOTKEY_SEPARATOR.join(parts)


def parse_hotkey(combination: QKeyCombination) -> str | None:
    """ホットキーの欄で押されたキーの組み合わせを pynput の書式にする。修飾キーだけ・Tab・Esc は None。"""
    key = combination.key()
    # 修飾キーだけ・Tab・Esc は、組み合わせに入れない
    if key in IGNORED_KEYS:
        return None

    # 1. キーの名前を決める（F キー・名前のあるキー・文字のキー）
    function_number = key.value - Qt.Key.Key_F1.value + 1
    if 1 <= function_number <= FUNCTION_KEY_LAST:
        key_name = f"<f{function_number}>"
    elif key in SPECIAL_KEY_NAMES:
        key_name = SPECIAL_KEY_NAMES[key]
    elif (
        ASCII_PRINTABLE_FIRST <= key.value <= ASCII_PRINTABLE_LAST
        and chr(key.value) != HOTKEY_SEPARATOR
    ):
        key_name = chr(key.value).lower()
    else:
        return None

    # 2. 修飾キーを ctrl・alt・shift・cmd の順に前へ付ける
    modifiers = combination.keyboardModifiers()
    names = [
        name
        for name, modifier in (
            ("<ctrl>", Qt.KeyboardModifier.ControlModifier),
            ("<alt>", Qt.KeyboardModifier.AltModifier),
            ("<shift>", Qt.KeyboardModifier.ShiftModifier),
            ("<cmd>", Qt.KeyboardModifier.MetaModifier),
        )
        if modifiers & modifier
    ]
    return HOTKEY_SEPARATOR.join([*names, key_name])


# === 欄のエラーの文言 ===


def _field_info_at(
    location: tuple[int | str, ...], settings_model: type[Settings]
) -> FieldInfo | None:
    """pydantic の失敗の場所に当たる、settings_model の項目を引く（判別子の値から出力先・プリセットのモデルを選ぶ）。"""
    model: object = settings_model
    info: FieldInfo | None = None
    list_name: str | None = None
    previous: int | str | None = None
    for part in location:
        # 添字は何もせず、次の名前へ進む
        if isinstance(part, int):
            previous = part
            continue
        # 一覧の添字の次の名前が判別子の値なら、出力先・プリセットのモデルに替える
        if isinstance(previous, int):
            discriminated: Mapping[str, type[BaseModel]] = (
                settings_model.output_models
                if list_name == OUTPUTS_FIELD_NAME
                else settings_model.preset_models
            )
            if part in discriminated:
                model = discriminated[part]
                previous = part
                continue
        # 一覧の項目なら、要素のモデルに替える
        if get_origin(model) is list:
            model = get_args(model)[0]
        fields = cast("dict[str, FieldInfo] | None", getattr(model, "model_fields", None))
        if fields is None or part not in fields:
            return None
        info = fields[part]
        model = info.annotation
        list_name = part
        previous = part
    return info


def _range_text(info: FieldInfo) -> str:
    """項目の最小・最大の制限から、範囲の文言を作る。"""
    lower: object = None
    upper: object = None
    exclusive_lower = False
    for constraint in info.metadata:
        if hasattr(constraint, "ge"):
            lower = constraint.ge
        elif hasattr(constraint, "gt"):
            lower = constraint.gt
            exclusive_lower = True
        elif hasattr(constraint, "le"):
            upper = constraint.le
    if lower is not None and upper is not None:
        return f"{lower}〜{upper} の値を入れてください。"
    if lower is not None and exclusive_lower:
        return f"{lower} より大きい値を入れてください。"
    if lower is not None:
        return f"{lower} 以上の値を入れてください。"
    return f"{upper} 以下の値を入れてください。"


def _number_example(info: FieldInfo, location: tuple[int | str, ...], defaults: Settings) -> object:
    """数値の欄の例にする値を返す。項目が既定値を持てばその値、持たなければ defaults の同じキーの値。"""
    # 一覧の要素のモデルの項目: 項目の既定値
    if not info.is_required():
        return info.get_default(call_default_factory=True)
    # 表のまとまりのモデルの項目: 既定の設定の同じキーの値
    value: object = defaults
    for part in location:
        value = getattr(value, str(part))
    return value


_FIXED_MESSAGES: dict[str, str] = {
    HINT_WORD_EMPTY_ERROR_TYPE: "単語を入れるか、この欄を削除してください。",
    HINT_WORD_SEPARATOR_ERROR_TYPE: "読点（、）・句点（。）・改行は入れられません。単語を分けて追加してください。",
    HINT_READING_NOT_KANA_ERROR_TYPE: "読みはひらがなかカタカナで入れてください。",
    HINT_READING_CONFLICT_ERROR_TYPE: "同じ単語に違う読みが入っています。読みを揃えるか、単語を削除してください。",
    HINT_READINGS_LENGTH_ERROR_TYPE: "読みの数が単語の数と合いません。settings.yaml の readings を修正してください。",
    EDGE_PHRASE_WILDCARD_ONLY_ERROR_TYPE: EDGE_WILDCARD_ONLY_MESSAGE,
}
"""独自の失敗の種類 → 文言に値を入れない入力チェックの文言。"""

_CONTEXT_MESSAGES: dict[str, Callable[[Mapping[str, object]], str]] = {
    GLOSSARY_NAME_OVERLAP_ERROR_TYPE: lambda ctx: (
        f"用語集「{ctx['name']}」と同じ名前です。{GLOSSARY_NAME_HINT}"
    ),
    GLOSSARY_PRESET_MISSING_ERROR_TYPE: lambda ctx: (
        f"用語集のプリセット「{ctx['name']}」がありません。別のプリセットを選んでください。"
    ),
    GLOSSARY_PRESET_NAME_OVERLAP_ERROR_TYPE: lambda ctx: (
        f"用語集のプリセット「{ctx['name']}」と同じ名前です。{GLOSSARY_NAME_HINT}"
    ),
    HINT_TOO_LONG_ERROR_TYPE: lambda ctx: (
        f"有効なヒントが長すぎます（{ctx['length']} / {HINT_MAX_BYTES} バイト）。"
        "単語を減らすか、プリセットを無効にしてください。"
    ),
    HINT_PRESET_NAME_OVERLAP_ERROR_TYPE: lambda ctx: (
        f"プリセット「{ctx['name']}」と同じ名前です。{GLOSSARY_NAME_HINT}"
    ),
    WEB_ORIGIN_FORM_ERROR_TYPE: lambda ctx: (
        f"形式の違うオリジンがあります（{'、'.join(cast('tuple[str, ...]', ctx['invalid']))}）。"
        "https://example.com のように、http:// か https:// で始め、"
        "末尾の / とパスを付けずに入れてください。"
    ),
}
"""独自の失敗の種類 → ctx の値を入れた入力チェックの文言を作る関数。"""


def to_field_message(
    error: ErrorDetails,
    *,
    model: type[Settings],
    defaults: Settings,
    name_of: Callable[[str], str] = lambda key: key,
) -> str:
    """pydantic の失敗 1 件を、画面設計「設定画面」の入力チェックの文言にする。

    model は失敗の場所から項目（既定値・範囲）を引く設定のモデル。
    defaults は既定の設定で、既定値を持たない項目の数値の例をここから引く。
    name_of は設定のキーから欄の名前を引く関数（ホットキーが重なった欄の名前を出すのに使う）。
    """
    error_type = error["type"]
    # 独自の失敗（用語集の名前の重なり・ホットキーの重なりなど）は、文言に入れる値を ctx に持つ
    ctx: Mapping[str, object] = error.get("ctx", {})
    info = _field_info_at(tuple(error["loc"]), model)
    if error_type in NUMBER_ERROR_TYPES and info is not None:
        return (
            f"数値を入れてください（例: {_number_example(info, tuple(error['loc']), defaults)}）。"
        )
    if error_type in RANGE_ERROR_TYPES and info is not None:
        return _range_text(info)
    if error_type == "string_too_short":
        return _empty_text_message(tuple(error["loc"]))
    if error_type in _FIXED_MESSAGES:
        return _FIXED_MESSAGES[error_type]
    if error_type in _CONTEXT_MESSAGES:
        return _CONTEXT_MESSAGES[error_type](ctx)
    if error_type == "string_pattern_mismatch":
        return _url_message(error, info)
    if error_type == HOTKEY_OVERLAP_ERROR_TYPE:
        return _hotkey_overlap_message(str(ctx["other"]), name_of)
    return str(error["msg"])


def _empty_text_message(location: tuple[int | str, ...]) -> str:
    """空の欄の入力チェックの文言（欄が何を入れるところかで変える）。"""
    # ショートカットのキーの空はキーを押してもらう
    if location[:1] == (GLOSSARY_PRESET_HOTKEYS_FIELD_NAME,):
        return "キーの組み合わせを押してください。"
    # 用語集の名前の空は名前を、プリセットのタイトルの空はタイトルを入れてもらう
    if location[:1] in (
        (GLOSSARIES_FIELD_NAME,),
        (GLOSSARY_PRESETS_FIELD_NAME,),
        (HINT_PRESETS_FIELD_NAME,),
    ):
        return "名前を入れてください。"
    return "タイトルを入れてください。"


def _url_message(error: ErrorDetails, info: FieldInfo | None) -> str:
    """URL の欄の入力チェックの文言。空なら入れてもらい、空でなければ形式を修正してもらう。"""
    if not error.get("input"):
        # 既定値を持つ項目（エンジンの API の URL）はその値を例にし、持たない項目（プリセットの URL）は例の URL を示す
        if info is not None and not info.is_required():
            return f"API の URL を入れてください（例: {info.get_default()}）。"
        return f"URL を入れてください（例: {PRESET_URL_EXAMPLE}）。"
    return "http:// か https:// で始まる URL を入れてください。"


def _hotkey_overlap_message(other: str, name_of: Callable[[str], str]) -> str:
    """ホットキーが重なった欄の入力チェックの文言（重なった先の呼び方で変える）。"""
    # 重なった先がプリセットなら、プリセットの呼び方で示す
    if other.startswith(f"{PRESETS_FIELD_NAME}["):
        return f"{name_of(other)}と同じキーです。別のキーにしてください。"
    # 重なった先がショートカットの行なら、何行目かで示す
    if other.startswith(f"{GLOSSARY_PRESET_HOTKEYS_FIELD_NAME}["):
        return f"{name_of(other)}と同じホットキーです。別のキーにしてください。"
    return f"「{name_of(other)}」と同じホットキーです。別のキーにしてください。"


# === 確認ダイアログ ===


def _confirm(
    parent: QWidget,
    *,
    dialog_name: str,
    heading: str,
    body: str,
    accept_text: str,
    accept_name: str,
) -> bool:
    """見出しと本文の確認ダイアログを出し、受け入れる側のボタンが押されたかを返す。最初のフォーカスと Esc は戻る側。"""
    box = QMessageBox(parent)
    box.setObjectName(dialog_name)
    box.setWindowTitle(WINDOW_TITLE)
    box.setIcon(QMessageBox.Icon.NoIcon)
    box.setText(heading)
    box.setInformativeText(body)
    accept = box.addButton(accept_text, QMessageBox.ButtonRole.AcceptRole)
    accept.setObjectName(accept_name)
    back = box.addButton("設定画面へ戻る", QMessageBox.ButtonRole.RejectRole)
    back.setObjectName("back_button")
    box.setDefaultButton(back)
    box.setEscapeButton(back)
    box.exec()
    return box.clickedButton() is accept


def confirm_discard(parent: QWidget, changed_count: int) -> bool:
    """変えた値を捨てて閉じるかを確かめる。捨てて閉じるなら True。"""
    return _confirm(
        parent,
        dialog_name="discard_dialog",
        heading="変更を破棄して閉じますか",
        body=f"保存していない変更が {changed_count} 件あります。閉じると、変更は保存されません。",
        accept_text="破棄して閉じる",
        accept_name="discard_button",
    )


def confirm_reset(parent: QWidget) -> bool:
    """全ての設定を既定に戻すかを確かめる。戻すなら True。"""
    return _confirm(
        parent,
        dialog_name="reset_dialog",
        heading="全ての設定を既定に戻しますか",
        body=(
            "出力先・ホットキーを含む全ての設定が既定の値になり、カスタムプリセットは全て削除されます。"
            "元に戻せません。"
            "「再起動で反映」の設定は、再起動するまで今の値で動きます。"
        ),
        accept_text="既定に戻す",
        accept_name="reset_button",
    )


# === ホットキーの欄 ===


def field_object_name(key: str, widget: QWidget) -> str:
    """欄の部品の objectName（画面設計の項目 ID。ホットキーの欄は `hotkey_{キー}`、それ以外は `field_{キー}`）を返す。"""
    return f"{'hotkey' if isinstance(widget, HotkeyEdit) else 'field'}_{key}"


class HotkeyEdit(QLineEdit):
    """押すと入力待ちになり、次に押したキーの組み合わせが入るホットキーの欄。

    画面では `Ctrl+Alt+D` の表記で出し、値は pynput の書式で持つ。Tab と Esc は欄の移動と画面の取り消しに残す。
    フォーカスを受けるか押すと入力待ちに入り、組み合わせが入るかフォーカスを失うと抜ける。入る・抜けるたびに capturing を emit する。
    """

    capturing = Signal(bool)
    """入力待ちに入った（True）・抜けた（False）。"""

    def __init__(self, hotkey: str) -> None:
        """今のホットキー（pynput の書式）で欄を作る。"""
        super().__init__()
        self.setReadOnly(True)
        self.setPlaceholderText("キーを押してください")
        self._hotkey = hotkey
        self._capturing = False
        self.setText(format_hotkey(hotkey) if hotkey else "")

    def _set_capturing(self, capturing: bool) -> None:
        """入力待ちを切り替え、変わったときだけ capturing を emit する。"""
        if capturing == self._capturing:
            return
        self._capturing = capturing
        self.capturing.emit(capturing)

    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802 Qt の名前
        """フォーカスを受けたら入力待ちに入る。"""
        super().focusInEvent(event)
        self._set_capturing(True)

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802 Qt の名前
        """フォーカスを失ったら入力待ちを抜ける。"""
        super().focusOutEvent(event)
        self._set_capturing(False)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 Qt の名前
        """押したら入力待ちに入る（組み合わせを入れた後にもう一度押したときも入る）。"""
        super().mousePressEvent(event)
        self._set_capturing(True)

    @property
    def hotkey(self) -> str:
        """今のホットキー（pynput の書式）。"""
        return self._hotkey

    def clear_hotkey(self) -> None:
        """ホットキーを空にする（空のホットキーは登録しない）。"""
        self._hotkey = ""
        self.setText("")

    def event(self, event: QEvent) -> bool:
        """Ctrl などを含む組み合わせが画面のショートカットに取られないよう、欄で受ける。"""
        if event.type() == QEvent.Type.ShortcutOverride:
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 Qt の名前
        """押された組み合わせを欄に入れる。組み合わせにならないキー（修飾キーだけ・Tab・Esc）は受けない。"""
        hotkey = parse_hotkey(event.keyCombination())
        if hotkey is None:
            event.ignore()
            return
        self._hotkey = hotkey
        self.setText(format_hotkey(hotkey))
        event.accept()
        self._set_capturing(False)


# === 設定画面 ===


def _literal_choices(annotation: object) -> tuple[str, ...] | None:
    """リテラルの列挙（`type` 文の別名を含む）の値を並びのまま返す。リテラルでなければ None。"""
    if isinstance(annotation, TypeAliasType):
        annotation = annotation.__value__
    if get_origin(annotation) is Literal:
        return tuple(get_args(annotation))
    return None


def _group_names(preset_kind_titles: Mapping[str, str]) -> tuple[str, ...]:
    """まとまりのメニューの並び（GROUP_NAMES の DEFAULT_GROUP のすぐ下に、プリセットの種類の名前を並べる）を返却する。"""
    position = GROUP_NAMES.index(DEFAULT_GROUP) + 1
    return (*GROUP_NAMES[:position], *preset_kind_titles.values(), *GROUP_NAMES[position:])


def _field_layout(
    settings_model: type[Settings], preset_kind_titles: Mapping[str, str]
) -> dict[str, tuple[str, ...]]:
    """まとまりごとの欄の並び（FIELD_LAYOUT に、プリセットの種類ごとの一覧とオプションの欄を加える）を返却する。"""
    options_fields = settings_model.model_fields[PRESET_OPTIONS_FIELD_NAME].annotation
    option_models = getattr(options_fields, "model_fields", {})
    layout = dict(FIELD_LAYOUT)
    for kind, title in preset_kind_titles.items():
        # オプションのモデルを持つ種類だけ、その項目の欄を一覧の下に並べる
        option_model = option_models[kind].annotation if kind in option_models else None
        option_keys = tuple(
            f"{PRESET_OPTIONS_FIELD_NAME}.{kind}.{name}"
            for name in getattr(option_model, "model_fields", {})
        )
        layout[title] = (PRESETS_FIELD_NAME, *option_keys)
    return layout


def _engine_labels(settings_model: type[Settings]) -> dict[str, str]:
    """`transcription.engine` の choice_labels（エンジンの名前 → 画面の名前。登録の並び）を返却する。"""
    transcription = settings_model.model_fields["transcription"].annotation
    engine_field = getattr(transcription, "model_fields", {})["engine"]
    return choice_labels(engine_field, CHOICE_LABELS_KEY) or {}


def _engine_keys(settings_model: type[Settings], engine: str) -> tuple[str, ...]:
    """エンジンの欄のキー（`transcription.{エンジン}.{項目}`。並びはエンジンの設定のモデルの項目の並び）を返却する。"""
    transcription = settings_model.model_fields["transcription"].annotation
    engine_model = getattr(transcription, "model_fields", {})[engine].annotation
    return tuple(f"transcription.{engine}.{name}" for name in engine_model.model_fields)


class SettingsWindow(QWidget):
    """Settings のモデルから欄を組み立て、まとまりに並べ、保存で確かめてから書く設定画面。

    欄の名前は各項目の description、「再起動で反映」のマーカーは json_schema_extra の reload から出す。
    まとまりと型から決まらない部品は FIELD_LAYOUT・UiDeps.preset_kind_titles と各キーの集合で決める。
    """

    saved = Signal()
    """保存した（UiController.on_settings_saved へ）。"""

    restart_requested = Signal()
    """「保存して再起動」「今すぐ再起動」。"""

    closed = Signal()
    """窓が閉じた（保存・取り消し・窓の閉じるのどの経路でも。UiController.on_settings_closed へ）。"""

    hotkey_capturing = Signal(bool)
    """ホットキーの欄が入力待ちに入った（True）・出た（False）。UiDeps.set_hotkey_capturing へ。"""

    def __init__(self, deps: UiDeps) -> None:
        """今の設定で欄を組み立てて窓を作る。"""
        super().__init__()
        self._deps = deps
        self._original = deps.get_settings()
        self._settings_model = type(self._original)
        # プリセットの種類のまとまりは、「出力先」のすぐ下に種類の並びで差し込む
        self._group_names = _group_names(deps.preset_kind_titles)
        self._field_layout = _field_layout(self._settings_model, deps.preset_kind_titles)
        self._fields: list[Field] = []
        self._static: dict[str, object] = {}
        self._hidden_values: dict[str, object] = {}
        self._panels: dict[str, PresetListPanel] = {}
        self._panel_groups: dict[str, int] = {}
        self._glossary_panel: GlossaryPanel | None = None
        self._glossary_group = self._group_names.index("用語集")
        self._shortcut_panel: ShortcutPanel | None = None
        self._shortcut_group = self._group_names.index(SHORTCUT_GROUP)
        self._hint_panel: HintPresetPanel | None = None
        self._hint_group = self._group_names.index("表記のヒント")
        self._edge_panel: EdgePhrasePanel | None = None
        self._edge_group = self._group_names.index("ハルシネーション")
        self._engine_tabs: QTabWidget | None = None
        self._engine_tab_engines: list[str] = []
        self._engine_tab_of_key: dict[str, int] = {}
        self._engine_in_use_labels: dict[str, QLabel] = {}
        self._engine_error_labels: dict[str, QLabel] = {}
        self._baseline: dict[str, object] = {}
        self._restart_baseline: dict[str, object] = {}
        self._force_close = False
        self.setObjectName("settings_window")
        self.setWindowTitle(WINDOW_TITLE)
        self.setMinimumWidth(MIN_WIDTH_PX)
        self._build_frame()
        self._populate(self._original)
        # 開いたときの値を「再起動で反映」の変更の基準にして、知らせを数え直す
        self._restart_baseline = dict(self._baseline)
        self._refresh_notices()

    # --- 窓の枠 ---

    def _fit_group_menu(self, *_range: int) -> None:
        """まとまりのメニューの幅を、項目と縦のスクロールバーに合わせて決める。"""
        self._group_menu.setFixedWidth(group_menu_width(self._group_menu))

    def _build_frame(self) -> None:
        """まとまりのメニュー・エラーの一覧・欄の置き場・フッターを並べる（欄は _populate が入れる）。"""
        root = QVBoxLayout(self)
        body = QHBoxLayout()
        root.addLayout(body, 1)

        self._group_menu = QListWidget()
        self._group_menu.setObjectName("group_menu")
        self._group_menu.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._group_menu.addItems(self._group_names)
        self._group_menu.setCurrentRow(self._group_names.index(DEFAULT_GROUP))
        self._fit_group_menu()
        # 窓の高さで縦のスクロールバーが出る・消えるのに合わせて幅を決め直す
        self._group_menu.verticalScrollBar().rangeChanged.connect(self._fit_group_menu)
        body.addWidget(self._group_menu)

        right = QVBoxLayout()
        body.addLayout(right, 1)

        self._error_summary = QFrame()
        self._error_summary.setObjectName("error_summary")
        self._error_summary.setProperty("role", "alert")
        self._error_summary.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._error_summary_layout = QVBoxLayout(self._error_summary)
        self._error_summary.hide()
        right.addWidget(self._error_summary)

        self._stack = QStackedWidget()
        right.addWidget(self._stack, 1)
        self._group_menu.currentRowChanged.connect(self._stack.setCurrentIndex)

        # 欄の変更・保存で出す知らせ（再起動で反映・既定に戻した・保存した）
        self._restart_notice = QLabel()
        self._restart_notice.setObjectName("restart_notice")
        self._restart_notice.setProperty("role", "notice")
        self._restart_notice.setWordWrap(True)
        self._restart_notice.hide()
        self._reset_notice = QLabel()
        self._reset_notice.setObjectName("reset_notice")
        self._reset_notice.setProperty("role", "notice")
        self._reset_notice.setWordWrap(True)
        self._reset_notice.hide()
        self._saved_notice = QLabel()
        self._saved_notice.setObjectName("saved_notice")
        self._saved_notice.setProperty("role", "notice")
        self._saved_notice.setWordWrap(True)
        self._saved_notice.hide()
        self._restart_now_button = QPushButton("今すぐ再起動")
        self._restart_now_button.setObjectName("restart_now_button")
        self._restart_now_button.hide()
        self._restart_now_button.clicked.connect(self._restart_now)
        notices = QHBoxLayout()
        notices.addWidget(self._restart_notice, 1)
        notices.addWidget(self._reset_notice, 1)
        notices.addWidget(self._saved_notice, 1)
        notices.addWidget(self._restart_now_button)
        root.addLayout(notices)

        # フッター: 左に既定に戻す、右にキャンセル・保存して再起動・保存
        footer = QHBoxLayout()
        reset_button = QPushButton("既定に戻す")
        reset_button.setObjectName("reset_button")
        reset_button.clicked.connect(self.reset_to_defaults)
        cancel_button = QPushButton("キャンセル")
        cancel_button.setObjectName("cancel_button")
        cancel_button.clicked.connect(self.try_close)
        self._save_and_restart_button = QPushButton("保存して再起動")
        self._save_and_restart_button.setObjectName("save_and_restart_button")
        self._save_and_restart_button.clicked.connect(lambda: self.save(restart=True))
        self._save_and_restart_button.hide()
        save_button = QPushButton("保存")
        save_button.setObjectName("save_button")
        save_button.setProperty("primary", True)
        save_button.clicked.connect(lambda: self.save(restart=False))
        footer.addWidget(reset_button)
        footer.addStretch(1)
        footer.addWidget(cancel_button)
        footer.addWidget(self._save_and_restart_button)
        footer.addWidget(save_button)
        root.addLayout(footer)

    # --- 欄の組み立て ---

    def _populate(self, settings: Settings) -> None:
        """設定の値で、まとまりごとの欄を組み立て直す。"""
        # 1. 前の欄を捨てる
        while self._stack.count():
            page = self._stack.widget(0)
            # 欄のページが無ければ数え終わり
            if page is None:
                break
            self._stack.removeWidget(page)
            page.deleteLater()
        self._fields = []
        self._static = {}
        self._panels = {}
        self._panel_groups = {}
        self._glossary_panel = None
        self._shortcut_panel = None
        self._hint_panel = None
        self._edge_panel = None
        self._engine_tabs = None
        self._engine_tab_engines = []
        self._engine_tab_of_key = {}
        self._engine_in_use_labels = {}
        self._engine_error_labels = {}
        # この OS で出さない設定は欄を置かず、渡された設定の値を collect でそのまま返す
        self._hidden_values = {
            key: reduce(getattr, key.split("."), settings) for key in self._deps.hidden_setting_keys
        }

        # 2. まとまりごとの頁に、並びのとおり欄を追加する
        for group, name in enumerate(self._group_names):
            layout = QVBoxLayout()
            layout.setSpacing(12)
            for key in self._field_layout[name]:
                if key in self._hidden_values:
                    # 出さない設定: 欄を置かない
                    continue
                self._add_field(layout, settings, key, name, group)
            layout.addStretch(1)
            content = QWidget()
            content.setLayout(layout)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(content)
            self._stack.addWidget(scroll)

        # 3. ショートカットの行を入れる（用語集のプリセットの一覧を受けた後に、名前で識別子を参照する）
        if self._shortcut_panel is not None:
            self._shortcut_panel.set_rows(settings.glossary_preset_hotkeys)

        # 4. 今の値を基準にして、知らせを更新する
        self._group_menu.setCurrentRow(max(self._group_menu.currentRow(), 0))
        self._stack.setCurrentIndex(self._group_menu.currentRow())
        self._baseline = self._flat_values()
        self._refresh_notices()

    def _add_field(
        self, layout: QVBoxLayout, settings: Settings, key: str, name: str, group: int
    ) -> None:
        """設定のキー 1 つの欄（一覧・パネル・タブを含む）を、キーに合った部品で layout に追加する。"""
        if key == OUTPUTS_FIELD_NAME:
            self._add_outputs(layout, settings, group)
        elif key == PRESETS_FIELD_NAME:
            self._add_presets(layout, settings, name, group)
        elif key == GLOSSARY_PRESET_HOTKEYS_FIELD_NAME:
            self._add_shortcuts(layout)
        elif key == GLOSSARIES_FIELD_NAME:
            self._add_glossaries(layout, settings)
        elif key == HINT_PRESETS_FIELD_NAME:
            self._add_hints(layout, settings)
        elif key == EDGE_PHRASES_FIELD_NAME:
            self._add_edge_phrases(layout, settings)
        elif key == ENGINE_TABS_FIELD_NAME:
            self._add_engine_tabs(layout, settings, group)
        else:
            self._add_model_field(layout, settings, key, group)

    def _register(
        self,
        layout: QVBoxLayout,
        *,
        key: str,
        label: str,
        widget: QWidget,
        get: Callable[[], object],
        group: int,
        extras: tuple[QWidget, ...] = (),
    ) -> Field:
        """欄 1 つ（名前・再起動で反映のマーカー・設定のキー・部品・欄の下のエラー）を layout に追加して登録する。"""
        reload = reload_of(key, self._settings_model)
        widget.setObjectName(field_object_name(key, widget))
        row = QWidget()
        column = QVBoxLayout(row)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)

        header = QHBoxLayout()
        name_label = QLabel(label)
        name_label.setProperty("role", "heading")
        header.addWidget(name_label)
        if reload == RELOAD_RESTART:
            badge = QLabel("再起動で反映")
            badge.setObjectName(f"restart_badge_{key}")
            badge.setProperty("role", "notice")
            header.addWidget(badge)
        header.addStretch(1)
        key_label = QLabel(key)
        key_label.setProperty("role", "mono")
        header.addWidget(key_label)
        column.addLayout(header)

        control = QHBoxLayout()
        if isinstance(widget, QCheckBox):
            # チェックボックスは行の幅に伸ばさず、フォーカスの枠をマーカーと名前の幅に収める
            control.addWidget(widget)
            control.addStretch(1)
        else:
            control.addWidget(widget, 1)
        for extra in extras:
            control.addWidget(extra)
        column.addLayout(control)

        error_label = QLabel()
        error_label.setTextFormat(Qt.TextFormat.PlainText)
        error_label.setObjectName(f"error_{key}")
        error_label.setProperty("role", "error")
        error_label.setWordWrap(True)
        error_label.hide()
        column.addWidget(error_label)

        layout.addWidget(row)
        field = Field(
            key=key,
            label=label,
            reload=reload,
            widget=widget,
            get=get,
            group=group,
            error_label=error_label,
        )
        self._fields.append(field)
        connect_changed(widget, self._on_field_changed)
        if isinstance(widget, HotkeyEdit):
            widget.capturing.connect(self.hotkey_capturing)
        return field

    def _add_model_field(
        self, layout: QVBoxLayout, settings: Settings, key: str, group: int
    ) -> None:
        """設定のモデルの項目 1 つの欄を、項目の型から決めた部品で追加する。"""
        info = self._model_field_info(key)
        value = value_at(settings, key)
        label = (info.description or key).split("。")[0]
        widget, get, extras = self._widget_for(key, info, value)
        self._register(
            layout, key=key, label=label, widget=widget, get=get, group=group, extras=extras
        )
        # 補助文は OPTION_NOTES、無ければ項目の json_schema_extra の note
        note = field_extra(info).get(OUTPUT_NOTE_KEY)
        self._add_note(layout, OPTION_NOTES.get(key, note if isinstance(note, str) else None))

    @staticmethod
    def _add_note(layout: QVBoxLayout, note: str | None) -> None:
        """欄の下に補助文を出す（補助文が無ければ何もしない）。"""
        if note is None:
            return
        label = QLabel(note)
        label.setProperty("role", "muted")
        label.setWordWrap(True)
        layout.addWidget(label)

    def _model_field_info(self, key: str) -> FieldInfo:
        """設定のキーに当たる、設定のモデルの項目を引く。"""
        info = _field_info_at(tuple(key_tokens(key)), self._settings_model)
        if info is None:
            msg = f"設定のモデルに無いキーです（{key}）"
            raise KeyError(msg)
        return info

    @staticmethod
    def _widget_for(
        key: str, info: FieldInfo, value: object
    ) -> tuple[QWidget, Callable[[], object], tuple[QWidget, ...]]:
        """項目の型（と、型から決まらない部品のキー）から、部品・値を読む関数・部品の横に置くものを決める。

        value は設定のモデルの項目の値で、型は項目の注釈で決まるため、部品ごとに注釈の型にする。
        """
        annotation = info.annotation
        if key in HOTKEY_KEYS:
            hotkey_edit = HotkeyEdit(cast("str", value))
            return hotkey_edit, lambda: hotkey_edit.hotkey, ()
        if key in SLIDER_KEYS:
            slider = make_slider(cast("float", value))
            percent = QLabel(f"{slider.value()} %")

            def on_slider_changed(number: int) -> None:
                """スライダーを動かした: 割合の文字を替える。"""
                percent.setText(f"{number} %")

            slider.valueChanged.connect(on_slider_changed)
            return slider, slider.value, (percent,)
        if key in COMBO_KEYS:
            labels = choice_labels(info, CHOICE_LABELS_KEY)
            choices = (
                WHISPER_MODEL_CHOICES if key.endswith("model") else tuple(get_args(annotation))
            )
            combo = make_combo(
                choices, cast("str", value), editable=key.endswith("model"), labels=labels
            )
            return combo, lambda: selected_combo(combo), ()
        if annotation is bool:
            check_box = make_check_box("オン", cast("bool", value))
            return check_box, check_box.isChecked, ()
        if get_origin(annotation) is Literal:
            labels = choice_labels(info, CHOICE_LABELS_KEY)
            radios = make_radio_group(
                tuple(get_args(annotation)), cast("str", value), labels=labels
            )
            return radios, lambda: selected_radio(radios), ()
        if get_origin(annotation) is list and (
            choices := _literal_choices(get_args(annotation)[0])
        ):
            # リテラルの列挙の一覧は、値ごとのチェックボックスを横に並べる
            labels = choice_labels(info, CHOICE_LABELS_KEY) or {}
            check_boxes = make_check_box_group(key, choices, labels, cast("list[str]", value))
            return check_boxes, lambda: checked_choices(check_boxes), ()
        if annotation in SCALAR_TYPES:
            line = make_line_edit(str(value))
            return line, lambda: line.text().strip(), ()
        if annotation == list[str]:
            plain = make_plain_text(cast("list[str]", value))
            return plain, lambda: plain_text_lines(plain), ()
        msg = f"欄の部品を決められない型です（{key}: {annotation}）"
        raise TypeError(msg)

    def _add_engine_tabs(self, layout: QVBoxLayout, settings: Settings, group: int) -> None:
        """「文字起こし」のまとまりに、エンジンごとの欄を並べたタブ（engine_tabs）を追加する。"""
        tabs = QTabWidget()
        tabs.setObjectName(ENGINE_TABS_FIELD_NAME)
        for engine, title in _engine_labels(self._settings_model).items():
            keys = _engine_keys(self._settings_model, engine)
            shown_keys = [key for key in keys if key not in self._hidden_values]
            # 動いている OS で全ての欄を出さないエンジン（Linux の Haas）: タブを置かない
            if not shown_keys:
                continue
            # 1. エンジンの欄を並べたタブを追加し、欄のキー → タブの番号を記録する
            page_layout = QVBoxLayout()
            page_layout.setSpacing(12)
            for key in shown_keys:
                self._add_model_field(page_layout, settings, key, group)
            page_layout.addStretch(1)
            page = QWidget()
            page.setLayout(page_layout)
            index = tabs.addTab(page, title)
            self._engine_tab_engines.append(engine)
            for key in shown_keys:
                self._engine_tab_of_key[key] = index
            # 2. タブの名前の右に「使用中」と「エラー {件数} 件」のラベルを配置する（件数は隠したまま）
            in_use = QLabel("使用中")
            in_use.setObjectName(f"engine_in_use_{engine}")
            in_use.setProperty("role", "notice")
            error_count = QLabel()
            error_count.setObjectName(f"engine_error_count_{engine}")
            error_count.setProperty("role", "error")
            error_count.hide()
            markers = QWidget()
            markers_layout = QHBoxLayout(markers)
            markers_layout.setContentsMargins(0, 0, 0, 0)
            markers_layout.addWidget(in_use)
            markers_layout.addWidget(error_count)
            tabs.tabBar().setTabButton(index, QTabBar.ButtonPosition.RightSide, markers)
            self._engine_in_use_labels[engine] = in_use
            self._engine_error_labels[engine] = error_count
        # 3. 設定のエンジンのタブを出し（そのタブが無ければ先頭）、Home・End をタブの並びで受ける
        current = settings.transcription.engine
        if current in self._engine_tab_engines:
            tabs.setCurrentIndex(self._engine_tab_engines.index(current))
        tabs.tabBar().installEventFilter(self)
        layout.addWidget(tabs)
        self._engine_tabs = tabs
        # 4. 「使用中」を出し、エンジンの選択の欄を変えたら「使用中」だけを移す（出しているタブは替えない）
        self._refresh_engine_in_use()
        for field in self._fields:
            if field.key == ENGINE_KEY:
                self._drop_engine_choices_without_tab(field.widget, current)
                connect_changed(field.widget, self._refresh_engine_in_use)

    def _drop_engine_choices_without_tab(self, widget: QWidget, current: str) -> None:
        """エンジンの選択の欄から、タブを配置しないエンジンの選択肢を除く（今の値のエンジンは残す）。"""
        # 選択の欄でなければ何もしない
        if not isinstance(widget, QComboBox):
            return
        for index in reversed(range(widget.count())):
            engine = widget.itemData(index)
            if engine not in self._engine_tab_engines and engine != current:
                widget.removeItem(index)

    def _refresh_engine_in_use(self) -> None:
        """エンジンの選択の欄で選んでいるエンジンのタブにだけ「使用中」を出す。"""
        engine = next((field.get() for field in self._fields if field.key == ENGINE_KEY), None)
        for tab_engine, label in self._engine_in_use_labels.items():
            label.setVisible(tab_engine == engine)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 Qt の名前
        """エンジンのタブの並びで Home・End を受け、先頭・末尾のタブを選ぶ（←→ は QTabBar の既定の処理に任せる）。"""
        tabs = self._engine_tabs
        # エンジンのタブの並びで押したキーか
        if tabs is not None and watched is tabs.tabBar() and event.type() == QEvent.Type.KeyPress:
            key = event.key() if isinstance(event, QKeyEvent) else None
            # Home: 先頭のタブを選ぶ
            if key == Qt.Key.Key_Home:
                tabs.setCurrentIndex(0)
                return True
            # End: 末尾のタブを選ぶ
            if key == Qt.Key.Key_End:
                tabs.setCurrentIndex(tabs.count() - 1)
                return True
        return super().eventFilter(watched, event)

    def _add_glossaries(self, layout: QVBoxLayout, settings: Settings) -> None:
        """用語集のプリセットの一覧と使う用語集の表、用語集の一覧と、選んだ用語集の名前の欄・行の表を追加する。補正に使うプリセットは設定の active_glossary_preset（無い・一覧に無ければ 1 件目）。"""
        glossaries = self._deps.list_glossaries()
        presets = self._deps.list_glossary_presets()
        preset_names = [preset.name for preset in presets]
        active = (
            settings.active_glossary_preset
            if settings.active_glossary_preset in preset_names
            else preset_names[0]
        )
        panel = GlossaryPanel(self._deps.read_glossary, self._deps.new_glossary_path)
        # ショートカットの選択欄に、画面の今のプリセットの一覧を出す（set_glossaries の前につなぎ、開いたときの一覧も受ける）
        if self._shortcut_panel is not None:
            panel.presets_changed.connect(self._shortcut_panel.set_presets)
        panel.set_glossaries(glossaries, presets, active)
        panel.changed.connect(self._on_field_changed)
        self._glossary_panel = panel
        layout.addWidget(panel)

    def _add_shortcuts(self, layout: QVBoxLayout) -> None:
        """用語集のプリセットを切り替えるショートカットの見出しの行と一覧を追加する（行は _populate が用語集の後に入れる）。"""
        panel = ShortcutPanel(CURRENT_OS, self._other_hotkeys)
        panel.changed.connect(self._on_field_changed)
        panel.capturing.connect(self.hotkey_capturing)
        self._shortcut_panel = panel
        layout.addWidget(panel)

    def _other_hotkeys(self) -> list[str]:
        """ショートカットのほかに受け付けるホットキー（ホットキーの欄と、プリセットの確定のホットキー）の今の値を返す。"""
        hotkeys = [
            field.widget.hotkey for field in self._fields if isinstance(field.widget, HotkeyEdit)
        ]
        hotkeys += [item["hotkey"] for _kind, _position, item in self._preset_values()]
        return [hotkey for hotkey in hotkeys if hotkey]

    def _add_hints(self, layout: QVBoxLayout, settings: Settings) -> None:
        """表記のヒントの長さとプリセットの一覧を追加する。"""
        panel = HintPresetPanel()
        panel.set_presets(settings.hint_presets)
        panel.changed.connect(self._on_field_changed)
        self._hint_panel = panel
        layout.addWidget(panel)

    def _add_edge_phrases(self, layout: QVBoxLayout, settings: Settings) -> None:
        """文頭・文末から削除する文言の一覧を追加する。"""
        panel = EdgePhrasePanel()
        panel.set_phrases(settings.edge_phrases)
        panel.changed.connect(self._on_field_changed)
        self._edge_panel = panel
        layout.addWidget(panel)

    def _add_outputs(self, layout: QVBoxLayout, settings: Settings, group: int) -> None:
        """出力先ごとの欄（オン・確定のホットキーと、その出力先のモデルが持つ固有の項目）を追加する。"""
        for index, output in enumerate(settings.outputs):
            prefix = f"{OUTPUTS_FIELD_NAME}[{index}]"
            name = self._deps.output_titles[output.id]
            self._static[f"{prefix}.id"] = output.id

            frame = QFrame()
            frame.setProperty("role", "surface")
            inner = QVBoxLayout(frame)

            enabled = make_check_box("オン", output.enabled)
            self._register(
                inner,
                key=f"{prefix}.enabled",
                label=name,
                widget=enabled,
                get=enabled.isChecked,
                group=group,
            )
            # 出力先ごとの確定のホットキー
            hotkey_edit = HotkeyEdit(output.hotkey)
            self._register(
                inner,
                key=f"{prefix}.hotkey",
                label=f"{name}のホットキー",
                widget=hotkey_edit,
                get=lambda edit=hotkey_edit: edit.hotkey,
                group=group,
            )
            # その出力先のモデルだけが持つ項目（貼り付けて送信の送信するまでの間など）
            for field_name, info in type(output).model_fields.items():
                if field_name not in OUTPUT_COMMON_FIELD_NAMES:
                    self._add_output_field(inner, prefix, field_name, info, output, group)
            layout.addWidget(frame)

    def _add_output_field(
        self,
        layout: QVBoxLayout,
        prefix: str,
        name: str,
        info: FieldInfo,
        output: OutputSettingsBase,
        group: int,
    ) -> None:
        """出力先に固有の項目 1 つの欄を、項目の型から決めた部品で追加する（補助文があれば欄の下に出す）。"""
        key = f"{prefix}.{name}"
        widget, get, extras = self._widget_for(key, info, getattr(output, name))
        self._register(
            layout,
            key=key,
            label=(info.description or name).split("。")[0],
            widget=widget,
            get=get,
            group=group,
            extras=extras,
        )
        note = field_extra(info).get(OUTPUT_NOTE_KEY)
        self._add_note(layout, note if isinstance(note, str) else None)

    def _add_presets(
        self, layout: QVBoxLayout, settings: Settings, group_name: str, group: int
    ) -> None:
        """タブの種類のカスタムプリセットの一覧（追加・削除・並べ替え）を追加する。"""
        kind = next(
            kind for kind, title in self._deps.preset_kind_titles.items() if title == group_name
        )
        panel = PresetListPanel(kind, self._settings_model.preset_models[kind], group_name)
        panel.set_presets([preset for preset in settings.presets if preset.kind == kind])
        panel.changed.connect(self._on_field_changed)
        panel.capturing.connect(self.hotkey_capturing)
        self._panels[kind] = panel
        self._panel_groups[kind] = group
        layout.addWidget(panel)

    # --- 値の収集 ---

    @property
    def _glossaries_panel(self) -> GlossaryPanel:
        """用語集のまとまりの部品を返す（欄を組み立てた後に使う）。"""
        if self._glossary_panel is None:
            msg = "用語集の部品がまだ無い"
            raise RuntimeError(msg)
        return self._glossary_panel

    @property
    def _shortcuts_panel(self) -> ShortcutPanel:
        """ショートカットのまとまりの部品を返す（欄を組み立てた後に使用する）。"""
        if self._shortcut_panel is None:
            msg = "ショートカットの部品がまだ無い"
            raise RuntimeError(msg)
        return self._shortcut_panel

    @property
    def _hints_panel(self) -> HintPresetPanel:
        """表記のヒントのまとまりの部品を返す（欄を組み立てた後に使う）。"""
        if self._hint_panel is None:
            msg = "表記のヒントの部品がまだ無い"
            raise RuntimeError(msg)
        return self._hint_panel

    @property
    def _edges_panel(self) -> EdgePhrasePanel:
        """文頭・文末から削除する文言のまとまりの部品を返す（欄を組み立てた後に使う）。"""
        if self._edge_panel is None:
            msg = "文頭・文末から削除する文言の部品がまだ無い"
            raise RuntimeError(msg)
        return self._edge_panel

    def _all_fields(self) -> list[Field]:
        """プリセットの一覧を除く全ての欄を、並びの順に返す。"""
        return list(self._fields)

    def _preset_values(self) -> list[tuple[str, int, PresetValues]]:
        """全てのプリセットを（種類, そのタブの中の何件目か, 値）で、設定の presets の並び（種類の並びの順）で返す。"""
        return [
            (kind, position, item)
            for kind in self._deps.preset_kind_titles
            if kind in self._panels
            for position, item in enumerate(self._panels[kind].collect())
        ]

    def _flat_values(self) -> dict[str, object]:
        """全ての欄の値を、設定のキーごとに返す（プリセットは種類ごとの変えた件数を数える値）。"""
        values = {field.key: field.get() for field in self._all_fields()}
        values.update({key: value for key, value in self._static.items() if key.endswith(".id")})
        # 用語集は、変えた用語集 1 つを 1 件、補正に使う用語集の切り替えを 1 件として数える
        if self._glossary_panel is not None:
            values.update(self._glossary_panel.change_values())
        # 表記のヒントは、変えたプリセット 1 つを 1 件、残っているプリセットどうしの並べ替えを別に 1 件として数える
        if self._hint_panel is not None:
            values.update(self._hint_panel.change_values())
        # 文頭・文末から削除する文言は、変えた行 1 つを 1 件、残っている行どうしの並べ替えを別に 1 件として数える
        if self._edge_panel is not None:
            values.update(self._edge_panel.change_values())
        # 出力先のプリセットは、変えたプリセット 1 つを 1 件、残っているプリセットどうしの並べ替えを種類のタブごとに別に 1 件として数える
        for panel in self._panels.values():
            values.update(panel.change_values())
        return values

    def collect(self) -> dict[str, object]:
        """全ての欄の値を 設定と同じ構造の dict にする（model_validate へ渡す検証の前の値）。"""
        data: dict[str, object] = {}
        # 一覧の要素は添字の順に作るため、出力先の ID と空の送信先の一覧を先に置く
        for key, value in self._static.items():
            set_nested(data, key, value)
        for field in self._all_fields():
            set_nested(data, field.key, field.get())
        # 出さない設定は、開いたときの値をそのまま入れる（設定の値を保つ）
        for key, value in self._hidden_values.items():
            set_nested(data, key, value)
        # プリセットは、種類のタブの並びの順に 1 つの一覧にする
        data[PRESETS_FIELD_NAME] = [item for _kind, _position, item in self._preset_values()]
        # 用語集は、一覧と用語集のプリセットと補正に使うプリセットを入れる（glossary_path と active_glossary は None にし、保存でキーを外す）
        data["glossary_path"] = None
        data["active_glossary"] = None
        data[GLOSSARIES_FIELD_NAME] = self._glossaries_panel.collect()
        data[GLOSSARY_PRESETS_FIELD_NAME] = self._glossaries_panel.collect_presets()
        data["active_glossary_preset"] = self._glossaries_panel.active_preset_name()
        # ショートカットは、行の並びのまま入れる（プリセットはそのときの名前）
        data[GLOSSARY_PRESET_HOTKEYS_FIELD_NAME] = self._shortcuts_panel.collect()
        # 表記のヒントは、プリセットの一覧を入れる
        data[HINT_PRESETS_FIELD_NAME] = self._hints_panel.collect()
        # 文頭・文末から削除する文言は、一覧の並びのまま入れる
        data[EDGE_PHRASES_FIELD_NAME] = self._edges_panel.collect()
        return data

    def changed_count(self) -> int:
        """保存していない変更の件数（開いたとき・保存したときの値から変えた欄の数）。"""
        current = self._flat_values()
        keys = set(current) | set(self._baseline)
        changed = sum(1 for key in keys if current.get(key) != self._baseline.get(key))
        # ショートカットは、追加・削除・キーかプリセットを変えた行を 1 件ずつ数える
        return changed + self._shortcuts_panel.change_count()

    def _restart_changed_count(self) -> int:
        """「再起動で反映」の欄のうち、開いたときの値から変えた欄の数。"""
        current = self._flat_values()
        return sum(
            1
            for field in self._all_fields()
            if field.reload == RELOAD_RESTART
            and current.get(field.key) != self._restart_baseline.get(field.key)
        )

    def _locate_preset(self, key: str) -> tuple[str, int, str, str] | None:
        """プリセットの欄のキー（`presets[2].url`）を、（種類, そのタブの中の何件目か, 項目の名前, タイトル）にする。プリセットの欄でなければ None。"""
        matched = PRESET_KEY_PATTERN.match(key)
        if matched is None or matched.group(2) not in PRESET_FIELD_LABELS:
            return None
        presets = self._preset_values()
        index = int(matched.group(1))
        if index >= len(presets):
            return None
        kind, position, item = presets[index]
        return kind, position, matched.group(2), str(item["title"])

    @staticmethod
    def _locate_glossary(key: str) -> tuple[int, GlossaryField, int | None] | None:
        """用語集の欄のキー（`glossaries[2].name`・`glossaries[2].rows[1].wrong`）を、（何件目か, 項目, 何行目か）にする。用語集の欄でなければ None。"""
        matched = GLOSSARY_KEY_PATTERN.match(key)
        if matched is None:
            return None
        position = int(matched.group(1))
        if matched.group(2):
            return position, "name", None
        field: GlossaryField = "wrong" if matched.group(4) == "wrong" else "right"
        return position, field, int(matched.group(3))

    @staticmethod
    def _locate_glossary_preset(key: str) -> int | None:
        """用語集のプリセットの欄のキー（`glossary_presets[2].name`）を、何件目かにする。その欄でなければ None。"""
        matched = GLOSSARY_PRESET_KEY_PATTERN.match(key)
        return None if matched is None else int(matched.group(1))

    @staticmethod
    def _locate_hint(key: str) -> tuple[int | str, ...] | None:
        """表記のヒントの欄のキーを、HintPresetPanel の失敗の場所（`()`・`(1, "name")`・`(1, "words", 3)`・`(1, "readings", 3)`）にする。表記のヒントの欄でなければ None。"""
        matched = HINT_KEY_PATTERN.match(key)
        if matched is None:
            return None
        # 場所が hint_presets だけ: 有効なヒントの長さ
        if matched.group(1) is None:
            return ()
        position = int(matched.group(1))
        if matched.group(2):
            return (position, "name")
        return (position, matched.group(3), int(matched.group(4)))

    @staticmethod
    def _locate_shortcut(key: str) -> tuple[int, ShortcutField] | None:
        """ショートカットの欄のキー（`glossary_preset_hotkeys[1].hotkey`）を、（何行目か, hotkey か preset）にする。その欄でなければ None。"""
        matched = SHORTCUT_KEY_PATTERN.match(key)
        if matched is None:
            return None
        index = int(matched.group(1))
        match matched.group(2):
            case "hotkey":
                return (index, "hotkey")
            case "preset":
                return (index, "preset")
            case _:
                # SHORTCUT_KEY_PATTERN は hotkey か preset にだけ一致する
                return None

    @staticmethod
    def _locate_edge(key: str) -> tuple[int | str, ...] | None:
        """文頭・文末から削除する文言の欄のキーを、EdgePhrasePanel の失敗の場所（`(1, "text")`）にする。その欄でなければ None。"""
        matched = EDGE_KEY_PATTERN.match(key)
        if matched is None:
            return None
        return (int(matched.group(1)), "text")

    @staticmethod
    def _edge_label(location: tuple[int | str, ...]) -> str:
        """エラーの一覧に出す文頭・文末から削除する文言の欄の呼び方（「ハルシネーションの 2 行目の文言」）を返す。"""
        return f"ハルシネーションの {int(location[0]) + 1} 行目の文言"

    @staticmethod
    def _hint_label(location: tuple[int | str, ...]) -> str:
        """エラーの一覧に出す表記のヒントの欄の呼び方（「有効なヒントの長さ」「プリセット 1 件目の名前」「プリセット 1 件目の 2 つ目の単語」「プリセット 1 件目の 2 つ目の単語の読み」）を返す。"""
        if not location:
            return HINT_LENGTH_LABEL
        position = int(location[0]) + 1
        if location[1] == "name":
            return f"プリセット {position} 件目の名前"
        name = f"プリセット {position} 件目の {int(location[2]) + 1} つ目の単語"
        return f"{name}の読み" if location[1] == "readings" else name

    @staticmethod
    def _glossary_label(position: int, field: GlossaryField, row: int | None) -> str:
        """エラーの一覧に出す用語集の欄の呼び方（「用語集 3 件目の名前」「用語集 3 件目の 2 行目の誤変換」）を返す。"""
        if row is None:
            return f"用語集 {position + 1} 件目の{GLOSSARY_FIELD_LABELS[field]}"
        return f"用語集 {position + 1} 件目の {row + 1} 行目の{GLOSSARY_FIELD_LABELS[field]}"

    @staticmethod
    def _preset_name(position: int, title: str) -> str:
        """プリセットの呼び方（タイトルがあれば「タイトル」、空ならそのタブの中の何件目か）。"""
        return f"プリセット「{title}」" if title else f"プリセット {position + 1} 件目"

    def _label_of(self, key: str, relative_to: str | None = None) -> str:
        """設定のキーの欄の名前を返す（無ければキーのまま）。プリセットは、relative_to のキーと別の種類なら種類も添える。"""
        shortcut = self._locate_shortcut(key)
        # ショートカットの行: 何行目かで呼ぶ
        if shortcut is not None:
            return f"ショートカット {shortcut[0] + 1} 行目"
        located = self._locate_preset(key)
        if located is not None:
            kind, position, _attribute, title = located
            name = self._preset_name(position, title)
            own = self._locate_preset(relative_to) if relative_to is not None else None
            if own is not None and own[0] != kind:
                return f"「{self._deps.preset_kind_titles[kind]}」の{name}"
            return name
        for field in self._all_fields():
            if field.key == key:
                return field.label
        return key

    # --- 知らせ・エラーの表示 ---

    def _on_field_changed(self) -> None:
        """欄を変えたら、既定に戻したメッセージと保存したメッセージを削除し、再起動のメッセージを数え直す。"""
        self._reset_notice.hide()
        self._saved_notice.hide()
        self._restart_now_button.hide()
        self._refresh_notices()

    def _refresh_notices(self) -> None:
        """再起動のメッセージと「保存して再起動」を、再起動で反映の欄の変更に合わせて出す・隠す。"""
        # 既定に戻したメッセージか保存したメッセージを出している間は、再起動のメッセージを出さない
        notice_shown = not self._reset_notice.isHidden() or not self._saved_notice.isHidden()
        count = 0 if notice_shown else self._restart_changed_count()
        show = count > 0
        if show:
            self._restart_notice.setText(
                f"「再起動で反映」の設定を {count} 件変えました。"
                "「保存して再起動」で保存すると、すぐに効きます。"
            )
        self._restart_notice.setVisible(show)
        self._save_and_restart_button.setVisible(show)

    def _clear_errors(self) -> None:
        """前の保存で出したエラー（一覧・欄の下）を削除する。"""
        while self._error_summary_layout.count():
            item = self._error_summary_layout.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()
        self._error_summary.hide()
        for panel in self._panels.values():
            panel.clear_errors()
        # 組み立てた一覧のパネルだけを消す（その頁を出していなければ None）
        for list_panel in (
            self._glossary_panel,
            self._hint_panel,
            self._edge_panel,
            self._shortcut_panel,
        ):
            if list_panel is not None:
                list_panel.clear_errors()
        for label in self._engine_error_labels.values():
            label.clear()
            label.hide()
        for field in self._all_fields():
            if field.error_label is not None:
                field.error_label.clear()
                field.error_label.hide()
            field.widget.setProperty("invalid", False)
            field.widget.style().unpolish(field.widget)
            field.widget.style().polish(field.widget)

    def _show_errors(self, rows: Sequence[tuple[str | None, str]]) -> None:
        """エラーの一覧（行 = 欄の名前: エラー。欄があれば行は欄へのリンク）を出し、欄の下にもエラーを出す。"""
        self._clear_errors()
        by_key = {field.key: field for field in self._all_fields()}
        field_count = len(
            {
                key
                for key, _message in rows
                if key is not None
                and (
                    key in by_key
                    or self._locate_preset(key) is not None
                    or self._locate_glossary(key) is not None
                    or self._locate_glossary_preset(key) is not None
                    or self._locate_hint(key) is not None
                    or self._locate_edge(key) is not None
                    or self._locate_shortcut(key) is not None
                )
            }
        )
        title = (
            f"保存できませんでした。{field_count} 件の欄を修正してください。"
            if field_count
            else "保存できませんでした。"
        )
        self._error_summary_layout.addWidget(self._plain_label(title))
        for key, message in rows:
            field = by_key.get(key) if key is not None else None
            located = self._locate_preset(key) if key is not None else None
            # プリセットの欄: 一覧の行（欄へのリンク）と、欄の下のエラーを出す
            if located is not None and key is not None:
                kind, position, attribute, title = located
                label = f"{self._preset_name(position, title)}の{PRESET_FIELD_LABELS[attribute]}"
                link = QLabel(f'<a href="{key}">{html.escape(f"{label}: {message}")}</a>')
                link.setTextFormat(Qt.TextFormat.RichText)
                link.linkActivated.connect(self._focus_field)
                self._error_summary_layout.addWidget(link)
                self._panels[kind].show_error(position, attribute, message)
                continue
            glossary_located = self._locate_glossary(key) if key is not None else None
            # 用語集の欄: 一覧の行（欄へのリンク）と、欄の下のエラーを出す
            if glossary_located is not None and key is not None:
                position, glossary_field, glossary_row = glossary_located
                label = self._glossary_label(position, glossary_field, glossary_row)
                # 名前の重なりは、一覧には「別の名前にしてください。」を添えない
                summary = message.removesuffix(f"。{GLOSSARY_NAME_HINT}")
                link = QLabel(f'<a href="{key}">{html.escape(f"{label}: {summary}")}</a>')
                link.setTextFormat(Qt.TextFormat.RichText)
                link.linkActivated.connect(self._focus_field)
                self._error_summary_layout.addWidget(link)
                self._glossaries_panel.show_error(
                    position, glossary_field, message, row=glossary_row
                )
                continue
            preset_located = self._locate_glossary_preset(key) if key is not None else None
            # 用語集のプリセットの名前の欄: 一覧の行（欄へのリンク）と、欄の下のエラーを出す
            if preset_located is not None and key is not None:
                label = f"用語集のプリセット {preset_located + 1} 件目の名前"
                link = QLabel(f'<a href="{key}">{html.escape(f"{label}: {message}")}</a>')
                link.setTextFormat(Qt.TextFormat.RichText)
                link.linkActivated.connect(self._focus_field)
                self._error_summary_layout.addWidget(link)
                self._glossaries_panel.show_preset_error(preset_located, message)
                continue
            hint_located = self._locate_hint(key) if key is not None else None
            # 表記のヒントの欄: 一覧の行（欄へのリンク）と、欄の下のエラーを出す
            if hint_located is not None and key is not None:
                label = self._hint_label(hint_located)
                # 名前の重なりは、一覧には「別の名前にしてください。」を添えない
                summary = message.removesuffix(f"。{GLOSSARY_NAME_HINT}")
                link = QLabel(f'<a href="{key}">{html.escape(f"{label}: {summary}")}</a>')
                link.setTextFormat(Qt.TextFormat.RichText)
                link.linkActivated.connect(self._focus_field)
                self._error_summary_layout.addWidget(link)
                self._hints_panel.show_error(hint_located, message)
                continue
            shortcut_located = self._locate_shortcut(key) if key is not None else None
            # ショートカットの欄: 一覧の行（欄へのリンク）と、欄の下のエラーを出す
            if shortcut_located is not None and key is not None:
                index, shortcut_field = shortcut_located
                label = f"ショートカット {index + 1} 行目の{SHORTCUT_FIELD_LABELS[shortcut_field]}"
                link = QLabel(f'<a href="{key}">{html.escape(f"{label}: {message}")}</a>')
                link.setTextFormat(Qt.TextFormat.RichText)
                link.linkActivated.connect(self._focus_field)
                self._error_summary_layout.addWidget(link)
                self._shortcuts_panel.show_error(index, shortcut_field, message)
                continue
            edge_located = self._locate_edge(key) if key is not None else None
            # 文頭・文末から削除する文言の欄: 一覧の行（欄へのリンク）と、欄の下のエラーを出す
            if edge_located is not None and key is not None:
                label = self._edge_label(edge_located)
                link = QLabel(f'<a href="{key}">{html.escape(f"{label}: {message}")}</a>')
                link.setTextFormat(Qt.TextFormat.RichText)
                link.linkActivated.connect(self._focus_field)
                self._error_summary_layout.addWidget(link)
                self._edges_panel.show_error(edge_located, message)
                continue
            if field is None:
                self._error_summary_layout.addWidget(self._plain_label(message))
                continue
            link = QLabel(f'<a href="{field.key}">{html.escape(f"{field.label}: {message}")}</a>')
            link.setTextFormat(Qt.TextFormat.RichText)
            link.linkActivated.connect(self._focus_field)
            self._error_summary_layout.addWidget(link)
            # 欄の下にも、同じ欄の失敗を重ねて出す
            if field.error_label is not None:
                previous = field.error_label.text()
                field.error_label.setText(f"{previous}\n{message}" if previous else message)
                field.error_label.show()
            field.widget.setProperty("invalid", True)
            field.widget.style().unpolish(field.widget)
            field.widget.style().polish(field.widget)
        self._show_engine_error_counts(rows)
        self._error_summary.show()
        self._error_summary.setFocus()

    def _show_engine_error_counts(self, rows: Sequence[tuple[str | None, str]]) -> None:
        """エンジンのタブごとに、確認に通らなかった欄の件数を「エラー {件数} 件」で出す。"""
        counts: dict[int, set[str]] = {}
        for key, _message in rows:
            # 文字起こしのエンジンの欄の失敗だけを、その欄のタブに数える
            if key is not None and key in self._engine_tab_of_key:
                counts.setdefault(self._engine_tab_of_key[key], set()).add(key)
        for index, keys in counts.items():
            label = self._engine_error_labels[self._engine_tab_engines[index]]
            label.setText(f"エラー {len(keys)} 件")
            label.show()

    @staticmethod
    def _plain_label(text: str) -> QLabel:
        """書式を解釈しない（`<ctrl>` などの山括弧を文字のまま出す）ラベルを作る。"""
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        return label

    def _focus_field(self, key: str) -> None:
        """エラーの一覧の行から、その欄のまとまりへ切り替えて欄へフォーカスを移す。"""
        glossary_located = self._locate_glossary(key)
        # 用語集の欄: 用語集のまとまりへ切り替えて、その用語集の行の表を出して欄へフォーカスを移す
        if glossary_located is not None:
            self._group_menu.setCurrentRow(self._glossary_group)
            position, glossary_field, glossary_row = glossary_located
            self._glossaries_panel.focus_field(position, glossary_field, row=glossary_row)
            return
        preset_located = self._locate_glossary_preset(key)
        # 用語集のプリセットの名前の欄: 用語集のまとまりへ切り替えて、そのプリセットの使う用語集の表を出して名前の欄へフォーカスを移す
        if preset_located is not None:
            self._group_menu.setCurrentRow(self._glossary_group)
            self._glossaries_panel.focus_preset_name(preset_located)
            return
        hint_located = self._locate_hint(key)
        # 表記のヒントの欄: 表記のヒントのまとまりへ切り替えて、欄へフォーカスを移す
        if hint_located is not None:
            self._group_menu.setCurrentRow(self._hint_group)
            self._hints_panel.focus_field(hint_located)
            return
        shortcut_located = self._locate_shortcut(key)
        # ショートカットの欄: ショートカットのまとまりへ切り替えて、欄へフォーカスを移す
        if shortcut_located is not None:
            self._group_menu.setCurrentRow(self._shortcut_group)
            self._shortcuts_panel.focus_field(*shortcut_located)
            return
        edge_located = self._locate_edge(key)
        # 文頭・文末から削除する文言の欄: ハルシネーションのまとまりへ切り替えて、欄へフォーカスを移す
        if edge_located is not None:
            self._group_menu.setCurrentRow(self._edge_group)
            self._edges_panel.focus_field(edge_located)
            return
        located = self._locate_preset(key)
        # プリセットの欄: その種類のタブへ切り替えて、一覧の欄へフォーカスを移す
        if located is not None:
            kind, position, attribute, _title = located
            self._group_menu.setCurrentRow(self._panel_groups[kind])
            self._panels[kind].focus_field(position, attribute)
            return
        for field in self._all_fields():
            if field.key == key:
                self._group_menu.setCurrentRow(field.group)
                # 文字起こしのエンジンの欄: そのエンジンのタブへ切り替える
                if self._engine_tabs is not None and key in self._engine_tab_of_key:
                    self._engine_tabs.setCurrentIndex(self._engine_tab_of_key[key])
                field.widget.setFocus()
                return

    # --- 操作 ---

    def save(self, *, restart: bool) -> bool:
        """欄の値を設定のモデルで確かめ、通れば書いて効かせ、窓を開いたまま保存したメッセージを出す（restart のときだけ閉じる）。通らなければエラーを出す。"""
        # 1. 欄の値を設定のモデルと、用語集の行（正しい表記が入っていて誤変換が空）で確かめる（通らなければ欄ごとのエラーにして、入れた値は削除しない）
        failures: list[tuple[str, str]] = []
        settings: Settings | None = None
        try:
            settings = self._settings_model.model_validate(self.collect())
        except ValidationError as error:
            defaults = self._deps.default_settings()
            failures = [
                (
                    format_error_location(tuple(failure["loc"])),
                    to_field_message(
                        failure,
                        model=self._settings_model,
                        defaults=defaults,
                        name_of=partial(
                            self._label_of, relative_to=format_error_location(tuple(failure["loc"]))
                        ),
                    ),
                )
                for failure in error.errors()
            ]
        failures += [
            (f"{GLOSSARIES_FIELD_NAME}[{position}].rows[{row}].{field}", ROW_ERROR_MESSAGES[field])
            for position, row, field in self._glossaries_panel.row_errors()
        ]
        if settings is None or failures:
            logger.info(
                "設定画面の値が確かめに通らなかった（%s）", ", ".join(key for key, _ in failures)
            )
            self._show_errors(failures)
            return False

        # 2. 変えたエンジンの設定が指すファイルを確認する（使用できなければ、1 と同じく欄ごとのエラーにする）
        file_errors = list_engine_file_errors(settings, self._deps.get_settings())
        if file_errors:
            logger.info(
                "設定画面の値が確認に通らなかった（%s）", ", ".join(key for key, _ in file_errors)
            )
            self._show_errors(file_errors)
            return False

        # 3. 書いて効かせる（ホットキーを受け付けられない・書けないときは、エラーを出して知らせを出さない）
        try:
            self._deps.save_settings(settings, self._glossaries_panel.changed_rows())
        except HotkeyError as error:
            logger.warning("保存するホットキーを受け付けられなかった（%s）", error)
            self._show_errors(
                [
                    (
                        None,
                        f"ホットキーを受け付けられませんでした（{error}）。別のキーにしてください。",
                    )
                ]
            )
            return False
        except OSError as error:
            logger.exception("設定ファイルを書けなかった")
            self._show_errors([(None, f"設定ファイルを書けませんでした（{error}）")])
            return False

        # 4. 前の保存で出したエラー（一覧・欄の下）を削除し、保存した行・値を「変えていない」の基準に置き直す
        self._clear_errors()
        self._glossaries_panel.mark_saved()
        self._hints_panel.mark_saved()
        self._edges_panel.mark_saved()
        self._shortcuts_panel.mark_saved()
        for panel in self._panels.values():
            panel.mark_saved()
        self._baseline = self._flat_values()
        self.saved.emit()

        # 5. 再起動なら頼んで窓を閉じ、そうでなければ窓を開いたまま保存したメッセージを出す
        if restart:
            self.restart_requested.emit()
            self._force_close = True
            self.close()
            return True
        self._show_saved_notice()
        return True

    def _show_saved_notice(self) -> None:
        """保存したメッセージを出す。「再起動で反映」の欄の件数を、変えたときだけ続ける。"""
        text = "保存しました。"
        # 「再起動で反映」の欄が開いたときの値から変わっていれば、件数と今すぐ再起動を出し、再起動のメッセージを隠す
        count = self._restart_changed_count()
        if count > 0:
            text += f"「再起動で反映」の設定 {count} 件は、再起動するまで前の値で動きます。"
        self._restart_now_button.setVisible(count > 0)
        self._saved_notice.setText(text)
        self._saved_notice.show()
        # 画面を見ない利用者にも、同じ文を読み上げで伝える
        QAccessible.updateAccessibility(QAccessibleAnnouncementEvent(self._saved_notice, text))
        self._reset_notice.hide()
        self._refresh_notices()

    def show_group(self, group: str, *, add_shortcut_row: bool = False) -> None:
        """まとまりのメニューで指定のまとまりを選び、add_shortcut_row ならショートカットの行を 1 つ追加してキーの欄へフォーカスを移す。"""
        self._group_menu.setCurrentRow(self._group_names.index(group))
        if add_shortcut_row:
            self._shortcuts_panel.add_row()

    def reset_to_defaults(self) -> None:
        """確かめて、戻すなら環境の値を空にして読み直した設定を欄に入れ、再起動が要る設定が変わっていれば件数と「今すぐ再起動」を出す。"""
        if not confirm_reset(self):
            return
        # 環境の値を空にして読み直す（読めなければ欄を変えずに理由を出す）
        try:
            defaults, _restart_needed = self._deps.reset_settings()
        except SettingsError as error:
            self._show_errors([(None, str(error))])
            return
        self._clear_errors()
        self._saved_notice.hide()
        self._populate(defaults)
        self.saved.emit()

        # 開いたときの値から変わった「再起動で反映」の欄を数えて知らせる
        count = self._restart_changed_count()
        if count > 0:
            self._reset_notice.setText(
                f"既定に戻して保存しました。「再起動で反映」の設定 {count} 件は、再起動するまで前の値で動きます。"
            )
            self._reset_notice.show()
            self._restart_now_button.show()
            self._restart_notice.hide()
            self._save_and_restart_button.hide()

    def _restart_now(self) -> None:
        """設定画面を閉じて常駐アプリを再起動する。"""
        self.restart_requested.emit()
        self._force_close = True
        self.close()

    def _confirm_close(self) -> bool:
        """欄を変えていなければそのまま、変えていれば確かめて、閉じてよいかを返す。"""
        count = self.changed_count()
        return count == 0 or confirm_discard(self, count)

    def try_close(self) -> bool:
        """欄を変えていなければ閉じ、変えていれば確かめて捨てるなら閉じる。閉じたかを返す。"""
        if not self._confirm_close():
            return False
        self._force_close = True
        self.close()
        return True

    def close_without_confirm(self) -> None:
        """変えた値を捨てる確認を出さずに閉じる（変えた値は保存しない）。アプリの終了・再起動のときに UiController が呼ぶ。"""
        self._force_close = True
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 Qt の名前
        """閉じる準備ができているか、確かめて閉じてよければ閉じて知らせる。"""
        if self._force_close or self._confirm_close():
            event.accept()
            self.closed.emit()
        else:
            event.ignore()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 Qt の名前
        """Esc は「キャンセル」と同じ。"""
        if event.key() == Qt.Key.Key_Escape:
            self.try_close()
            return
        super().keyPressEvent(event)
