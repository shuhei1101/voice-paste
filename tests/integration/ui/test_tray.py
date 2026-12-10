"""画面設計「トレイ」を元にした結合テスト。

本物のトレイを offscreen で作り、メニューの項目は項目 ID（objectName）で引く。
フォルダを開く操作は QDesktopServices.openUrl を差し替えて確かめる。
状態ごとのアイコンとヒントは、本物の UiController の state_changed でも確かめる。
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Literal
from unittest.mock import MagicMock

import pytest
from PySide6.QtGui import QAction, QColor, QDesktopServices
from PySide6.QtWidgets import QFileDialog, QSystemTrayIcon

from tests.integration.ui.helpers import Ui, edge_and_face_colors
from tests.support.mocks import mock_of
from tests.support.settings import make_settings

if TYPE_CHECKING:
    from collections.abc import Callable

    from PySide6.QtCore import QUrl

    from voice_paste.ui.tray import Tray

MENU_ORDER = (
    "menu_start",
    "menu_show_window",
    "menu_transcribe_audio_file",
    "",
    "menu_settings",
    "menu_settings_glossary",
    "menu_settings_shortcuts",
    "menu_open_settings_folder",
    "menu_open_log_folder",
    "menu_open_history_folder",
    "",
    "menu_restart",
    "menu_quit",
)
"""メニューの並び（空は区切り）。"""


def _action(tray: Tray, name: str) -> QAction:
    """トレイのメニューから、項目 ID の項目を引く。"""
    action = tray._icon.contextMenu().findChild(QAction, name)  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる
    assert action is not None, f"{name} の項目が無い"
    return action


def _label(action: QAction) -> str:
    """メニューの項目の文言（右に出すホットキーは除く）を返す。"""
    return action.text().split("\t")[0]


@pytest.fixture
def opened_urls(monkeypatch: pytest.MonkeyPatch) -> list[QUrl]:
    """QDesktopServices.openUrl を差し替え、開こうとした URL を並べたリストを返す。"""
    urls: list[QUrl] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", MagicMock(side_effect=urls.append))
    return urls


# === tray_icon・tray_tooltip ===


@pytest.mark.parametrize(
    ("state", "name"),
    [
        ("STARTING", "準備中"),
        ("IDLE", "待機中"),
        ("RECORDING", "録音中"),
        ("TRANSCRIBING", "文字起こし中"),
        ("FAILED", "失敗"),
    ],
)
def test_tray_icon_and_tooltip(make_ui: Callable[..., Ui], state: str, name: str) -> None:
    """状態ごとに同梱した画像を出し分け、ヒントに「voice-paste: {状態}」を出す。"""
    from voice_paste.ui.tray import TrayState

    # 準備
    ui = make_ui()

    # 実行
    ui.tray.set_state(TrayState[state], busy=False)

    # 検証
    assert not ui.tray._icon.icon().isNull()  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる
    assert ui.tray._icon.toolTip() == f"voice-paste: {name}"  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる


def test_tray_icon_when_session_changes(make_ui: Callable[..., Ui]) -> None:
    """状態の変化の知らせで、待機中・録音中・文字起こし中のアイコンとヒントに替わる。"""
    # 準備
    ui = make_ui()
    tooltips: list[str] = []

    # 実行
    for entry, state in (
        (None, None),
        ("hotkey", "recording"),
        ("hotkey", "transcribing"),
        (None, None),
    ):
        ui.notify_state(entry, state)
        tooltips.append(ui.tray._icon.toolTip())  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる

    # 検証
    assert tooltips == [
        "voice-paste: 待機中",
        "voice-paste: 録音中",
        "voice-paste: 文字起こし中",
        "voice-paste: 待機中",
    ]


@pytest.mark.parametrize(
    ("state", "tooltip"),
    [("recording", "録音中"), ("transcribing", "文字起こし中")],
)
def test_tray_icon_when_api_session(make_ui: Callable[..., Ui], state: str, tooltip: str) -> None:
    """API から始めた録音の間も、トレイのアイコンが録音中か文字起こし中を示す。"""
    # 準備
    ui = make_ui()

    # 実行
    ui.notify_state("api", state)

    # 検証
    assert ui.tray._icon.toolTip() == f"voice-paste: {tooltip}"  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる


def test_tray_icon_when_failed(make_ui: Callable[..., Ui]) -> None:
    """文字起こしのエンジンを準備できなかった起動では、次の起動まで失敗のまま続く。"""
    from voice_paste.ui.tray import TrayState

    # 準備
    ui = make_ui()
    ui.tray.set_failed(settings_enabled=True)

    # 実行
    ui.tray.set_state(TrayState.IDLE, busy=False)

    # 検証
    assert ui.tray._icon.toolTip() == "voice-paste: 失敗"  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる


def test_tray_icon_left_click(make_ui: Callable[..., Ui]) -> None:
    """左クリック（既定の操作）は「録音を開始」と同じ。押せないときは何もしない。"""
    from voice_paste.ui.tray import TrayState

    # 準備
    ui = make_ui()
    ui.tray.set_state(TrayState.IDLE, busy=False)
    started = MagicMock()
    ui.tray.start_requested.connect(started)

    # 実行
    ui.tray._icon.activated.emit(QSystemTrayIcon.ActivationReason.Trigger)  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる
    ui.tray.set_state(TrayState.RECORDING, busy=True)
    ui.tray._icon.activated.emit(QSystemTrayIcon.ActivationReason.Trigger)  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる

    # 検証
    started.assert_called_once()


def test_tray_icon_left_click_when_window_hidden(make_ui: Callable[..., Ui]) -> None:
    """録音の画面を隠している間の左クリックは、「録音の画面を表示」と同じ（録音は始めない）。"""
    # 準備
    ui = make_ui()
    _hide_recording(ui)

    # 実行
    ui.tray._icon.activated.emit(QSystemTrayIcon.ActivationReason.Trigger)  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる

    # 検証
    assert ui.recording_window.isVisible()
    mock_of(ui.deps.start).assert_not_called()


@pytest.mark.parametrize(
    ("entry", "state", "hide_window"),
    [
        pytest.param("hotkey", "recording", False, id="window_shown"),
        pytest.param("hotkey", "recording", True, id="hide_window_setting"),
        pytest.param("api", "recording", False, id="api_recording"),
        pytest.param("hotkey", "transcribing", False, id="transcribing"),
    ],
)
def test_tray_icon_left_click_when_not_hidden(
    make_ui: Callable[..., Ui], entry: str, state: str, hide_window: bool
) -> None:
    """録音から届けるまでの間で、録音の画面を隠していないときの左クリックは何もしない。"""
    # 準備
    ui = make_ui(make_settings(recording=dict(hide_window=hide_window)))
    ui.notify_state(entry, state)
    visible = ui.recording_window.isVisible()
    show_requested = MagicMock()
    ui.tray.show_window_requested.connect(show_requested)

    # 実行
    ui.tray._icon.activated.emit(QSystemTrayIcon.ActivationReason.Trigger)  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる

    # 検証
    show_requested.assert_not_called()
    mock_of(ui.deps.start).assert_not_called()
    assert ui.recording_window.isVisible() is visible


# === menu ===


def test_menu_order(make_ui: Callable[..., Ui]) -> None:
    """メニューは、録音を開始・録音の画面を表示・音声ファイルを文字に起こす…・区切り・設定…・用語集の設定…・ショートカットの設定…・設定フォルダを開く・ログフォルダを開く・履歴フォルダを開く・区切り・再起動・終了の順に並ぶ。"""
    # 実行
    ui = make_ui()

    # 検証
    names = [action.objectName() for action in ui.tray._icon.contextMenu().actions()]  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる
    assert names == list(MENU_ORDER)


# === menu_start ===


def test_menu_start_label_when_idle(make_ui: Callable[..., Ui]) -> None:
    """待機中は「録音を開始」の右に録音開始のホットキーを出し、押せて、太字で出す。"""
    from voice_paste.ui.tray import TrayState

    # 準備
    ui = make_ui()

    # 実行
    ui.tray.set_start_hotkey("<ctrl>+<alt>+d")
    ui.tray.set_state(TrayState.IDLE, busy=False)

    # 検証
    action = _action(ui.tray, "menu_start")
    assert action.text() == "録音を開始\tCtrl+Alt+D"
    assert action.isEnabled()
    assert action.font().bold()


def test_menu_start_enabled_when_busy(make_ui: Callable[..., Ui]) -> None:
    """録音から届けるまでの間（API から始めた録音の間を含む）は「録音を開始（処理中）」にして押せず、太字を外す。"""
    # 準備
    ui = make_ui()

    # 実行
    ui.notify_state("api", "recording")

    # 検証
    action = _action(ui.tray, "menu_start")
    assert _label(action) == "録音を開始（処理中）"
    assert not action.isEnabled()
    assert not action.font().bold()


def test_menu_start_enabled_when_starting(make_ui: Callable[..., Ui]) -> None:
    """準備中は押せない。"""
    # 実行
    ui = make_ui()

    # 検証
    assert not _action(ui.tray, "menu_start").isEnabled()


def test_menu_start_label_when_failed(make_ui: Callable[..., Ui]) -> None:
    """文字起こしのエンジンを準備できなかった起動では「録音を開始（準備に失敗）」にして押せない。"""
    # 準備
    ui = make_ui()

    # 実行
    ui.tray.set_failed(settings_enabled=True)

    # 検証
    action = _action(ui.tray, "menu_start")
    assert _label(action) == "録音を開始（準備に失敗）"
    assert not action.isEnabled()


def test_menu_start_action(make_ui: Callable[..., Ui]) -> None:
    """「録音を開始」を選ぶと、録音の開始（UiDeps.start）を呼ぶ。"""
    from voice_paste.ui.tray import TrayState

    # 準備
    ui = make_ui()
    ui.tray.set_state(TrayState.IDLE, busy=False)

    # 実行
    _action(ui.tray, "menu_start").trigger()

    # 検証
    mock_of(ui.deps.start).assert_called_once()


# === menu_transcribe_audio_file ===


def test_menu_transcribe_audio_file_when_idle(make_ui: Callable[..., Ui]) -> None:
    """待機中は「音声ファイルを文字に起こす…」を押せる。"""
    from voice_paste.ui.tray import TrayState

    # 準備
    ui = make_ui()

    # 実行
    ui.tray.set_state(TrayState.IDLE, busy=False)

    # 検証
    action = _action(ui.tray, "menu_transcribe_audio_file")
    assert _label(action) == "音声ファイルを文字に起こす…"
    assert action.isEnabled()


@pytest.mark.parametrize(
    ("entry", "state"),
    [
        pytest.param("hotkey", "recording", id="hotkey_recording"),
        pytest.param("api", "recording", id="api_recording"),
        pytest.param("audio_file", "transcribing", id="audio_file_transcribing"),
    ],
)
def test_menu_transcribe_audio_file_when_busy(
    make_ui: Callable[..., Ui], tmp_path: Path, entry: str, state: str
) -> None:
    """録音から届けるまでの間（API から始めた録音・音声ファイルの文字起こしの間を含む）は「（処理中）」を添えて押せない。音声ファイルの文字起こしの間は「録音を開始」も押せない。"""
    # 準備
    ui = make_ui()

    # 実行
    ui.notify_state(
        entry, state, audio_path=tmp_path / "memo.wav" if entry == "audio_file" else None
    )

    # 検証
    action = _action(ui.tray, "menu_transcribe_audio_file")
    assert _label(action) == "音声ファイルを文字に起こす…（処理中）"
    assert not action.isEnabled()
    assert not _action(ui.tray, "menu_start").isEnabled()


def test_menu_transcribe_audio_file_when_starting(make_ui: Callable[..., Ui]) -> None:
    """準備中は押せない。"""
    # 実行
    ui = make_ui()

    # 検証
    assert not _action(ui.tray, "menu_transcribe_audio_file").isEnabled()


def test_menu_transcribe_audio_file_when_failed(make_ui: Callable[..., Ui]) -> None:
    """起動に失敗した起動では「（準備に失敗）」を添えて押せない。"""
    # 準備
    ui = make_ui()

    # 実行
    ui.tray.set_failed(settings_enabled=True)

    # 検証
    action = _action(ui.tray, "menu_transcribe_audio_file")
    assert _label(action) == "音声ファイルを文字に起こす…（準備に失敗）"
    assert not action.isEnabled()


def test_menu_transcribe_audio_file_action(
    make_ui: Callable[..., Ui], monkeypatch: pytest.MonkeyPatch
) -> None:
    """押すと、履歴のフォルダを最初に開いたファイルを開くダイアログを出し、選んだ音声ファイルで文字起こしを始める。"""
    from voice_paste.ui.tray import TrayState

    # 準備
    ui = make_ui()
    ui.tray.set_state(TrayState.IDLE, busy=False)
    chosen = ui.deps.history_dir / "20261001" / "20261001120000_s1.wav"
    dialog = MagicMock(return_value=(str(chosen), "音声ファイル"))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", dialog)

    # 実行
    _action(ui.tray, "menu_transcribe_audio_file").trigger()

    # 検証
    passed = [str(arg) for arg in dialog.call_args.args]
    assert str(ui.deps.history_dir) in passed
    file_filter = next(value for value in passed if "*.wav" in value)
    assert "*.mp3" in file_filter
    assert "*.m4a" in file_filter
    assert "(*)" in file_filter
    mock_of(ui.deps.start_audio_file).assert_called_once_with(chosen)


def test_menu_transcribe_audio_file_action_when_cancelled(
    make_ui: Callable[..., Ui], monkeypatch: pytest.MonkeyPatch
) -> None:
    """ダイアログを取り消したら、何もしない。"""
    from voice_paste.ui.tray import TrayState

    # 準備
    ui = make_ui()
    ui.tray.set_state(TrayState.IDLE, busy=False)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", MagicMock(return_value=("", "")))

    # 実行
    _action(ui.tray, "menu_transcribe_audio_file").trigger()

    # 検証
    mock_of(ui.deps.start_audio_file).assert_not_called()


# === menu_show_window ===


def _hide_recording(ui: Ui) -> None:
    """ホットキーの録音の画面を出し、その回だけ隠す。"""
    ui.notify_state("hotkey", "recording")
    ui.controller.hide_recording()


def test_menu_show_window_when_hidden(make_ui: Callable[..., Ui]) -> None:
    """隠している間は「録音の画面を表示」を押せ、既定の項目として太字で出す（「録音を開始」は太字でない）。"""
    # 準備
    ui = make_ui()

    # 実行
    _hide_recording(ui)

    # 検証
    action = _action(ui.tray, "menu_show_window")
    assert action.text() == "録音の画面を表示"
    assert action.isEnabled()
    assert action.font().bold()
    assert not _action(ui.tray, "menu_start").font().bold()


def test_menu_show_window_when_shown(make_ui: Callable[..., Ui]) -> None:
    """録音の画面が出ている間は「録音の画面を表示（表示中）」にして押せず、太字を外す。"""
    # 準備
    ui = make_ui()

    # 実行
    ui.notify_state("hotkey", "recording")

    # 検証
    action = _action(ui.tray, "menu_show_window")
    assert action.text() == "録音の画面を表示（表示中）"
    assert not action.isEnabled()
    assert not action.font().bold()


def test_menu_show_window_when_hide_window_setting(make_ui: Callable[..., Ui]) -> None:
    """画面を出さない設定の録音の間は「録音の画面を表示（画面を表示しない録音）」にして押せない。"""
    # 準備
    ui = make_ui(make_settings(recording=dict(hide_window=True)))

    # 実行
    ui.notify_state("hotkey", "recording")

    # 検証
    action = _action(ui.tray, "menu_show_window")
    assert action.text() == "録音の画面を表示（画面を表示しない録音）"
    assert not action.isEnabled()


@pytest.mark.parametrize("state", ["recording", "paused"])
def test_menu_show_window_when_api_session(make_ui: Callable[..., Ui], state: str) -> None:
    """API から始めた録音の間は「録音の画面を表示（画面を表示しない録音）」にして押せない。"""
    # 準備
    ui = make_ui()

    # 実行
    ui.notify_state("api", state)

    # 検証
    action = _action(ui.tray, "menu_show_window")
    assert action.text() == "録音の画面を表示（画面を表示しない録音）"
    assert not action.isEnabled()


@pytest.mark.parametrize(
    ("entry", "state"),
    [
        pytest.param(None, None, id="idle"),
        pytest.param("hotkey", "transcribing", id="hotkey_transcribing"),
        pytest.param("tray", "delivering", id="tray_delivering"),
        pytest.param("api", "transcribing", id="api_transcribing"),
    ],
)
def test_menu_show_window_when_not_recording(
    make_ui: Callable[..., Ui], entry: str | None, state: str | None
) -> None:
    """待機中・文字起こし中は「録音の画面を表示（録音していません）」にして押せない。"""
    # 準備
    ui = make_ui()
    ui.notify_state("hotkey", "recording")

    # 実行
    ui.notify_state(entry, state)

    # 検証
    action = _action(ui.tray, "menu_show_window")
    assert action.text() == "録音の画面を表示（録音していません）"
    assert not action.isEnabled()


def test_menu_show_window_when_failed(make_ui: Callable[..., Ui]) -> None:
    """文字起こしのエンジンを準備できなかった起動では「録音の画面を表示（録音していません）」にして押せない。"""
    from voice_paste.ui.tray import TrayState

    # 準備
    ui = make_ui()

    # 実行
    ui.tray.set_failed(settings_enabled=True)
    ui.tray.set_state(TrayState.IDLE, busy=False)

    # 検証
    action = _action(ui.tray, "menu_show_window")
    assert action.text() == "録音の画面を表示（録音していません）"
    assert not action.isEnabled()


def test_menu_show_window_when_next_recording(make_ui: Callable[..., Ui]) -> None:
    """隠すのはその回だけで、次の録音では「録音の画面を表示（表示中）」に戻る。"""
    # 準備
    ui = make_ui()
    _hide_recording(ui)
    ui.notify_state(None)

    # 実行
    ui.notify_state("hotkey", "recording")

    # 検証
    assert _action(ui.tray, "menu_show_window").text() == "録音の画面を表示（表示中）"


def test_menu_show_window_when_paused_while_hidden(make_ui: Callable[..., Ui]) -> None:
    """隠している間に一時停止しても、押せるまま残る。"""
    # 準備
    ui = make_ui()
    _hide_recording(ui)

    # 実行
    ui.notify_state("hotkey", "paused")

    # 検証
    action = _action(ui.tray, "menu_show_window")
    assert action.text() == "録音の画面を表示"
    assert action.isEnabled()


def test_menu_show_window_action(make_ui: Callable[..., Ui]) -> None:
    """「録音の画面を表示」を選ぶと、隠した録音の画面を戻し、項目は「（表示中）」に替わる。"""
    # 準備
    ui = make_ui()
    _hide_recording(ui)

    # 実行
    _action(ui.tray, "menu_show_window").trigger()

    # 検証
    assert ui.recording_window.isVisible()
    assert _action(ui.tray, "menu_show_window").text() == "録音の画面を表示（表示中）"
    mock_of(ui.deps.start).assert_not_called()


# === menu_settings ===


def test_menu_settings_enabled_when_idle(make_ui: Callable[..., Ui]) -> None:
    """設定…は、待機中のほか、準備に失敗した起動でも押せる（設定を修正して再起動できるよう）。"""
    from voice_paste.ui.tray import TrayState

    # 準備
    ui = make_ui()
    ui.tray.set_state(TrayState.IDLE, busy=False)
    idle_enabled = _action(ui.tray, "menu_settings").isEnabled()

    # 実行
    ui.tray.set_failed(settings_enabled=True)

    # 検証
    action = _action(ui.tray, "menu_settings")
    assert idle_enabled
    assert action.isEnabled()
    assert _label(action) == "設定…"


def test_menu_settings_enabled_when_starting(make_ui: Callable[..., Ui]) -> None:
    """準備中（起動してから待機中か失敗になるまで）は「設定…」のまま押せない。"""
    # 実行
    ui = make_ui()

    # 検証
    action = _action(ui.tray, "menu_settings")
    assert _label(action) == "設定…"
    assert not action.isEnabled()


@pytest.mark.parametrize(
    ("name", "label"),
    [
        pytest.param("menu_settings", "設定…", id="settings"),
        pytest.param("menu_settings_glossary", "用語集の設定…", id="glossary"),
        pytest.param("menu_settings_shortcuts", "ショートカットの設定…", id="shortcuts"),
    ],
)
def test_menu_settings_when_busy(make_ui: Callable[..., Ui], name: str, label: str) -> None:
    """録音から届けるまでの間（API から始めた録音の間を含む）も、設定の 3 項目は文言を変えずに押せる。"""
    # 準備
    ui = make_ui()

    # 実行
    ui.notify_state("hotkey", "transcribing")

    # 検証
    action = _action(ui.tray, name)
    assert _label(action) == label
    assert action.isEnabled()


@pytest.mark.parametrize("name", ["menu_settings_glossary", "menu_settings_shortcuts"])
def test_menu_settings_group_enabled_when_starting_or_failed(
    make_ui: Callable[..., Ui], name: str
) -> None:
    """用語集の設定…・ショートカットの設定…は「設定…」と同じく、準備中は押せず、準備に失敗した起動では押せる。"""
    # 準備
    ui = make_ui()
    enabled_while_starting = _action(ui.tray, name).isEnabled()

    # 実行
    ui.tray.set_failed(settings_enabled=True)

    # 検証
    assert not enabled_while_starting
    assert _action(ui.tray, name).isEnabled()


# === menu_settings_glossary ===


def _current_group(window: object) -> str:
    """設定画面のまとまりのメニューで選んでいるまとまりの名前を返す。"""
    from PySide6.QtWidgets import QListWidget, QWidget

    assert isinstance(window, QWidget)
    menu = window.findChild(QListWidget, "group_menu")
    assert menu is not None
    return menu.currentItem().text()


def _shortcut_rows(window: object) -> int:
    """設定画面のショートカットの行の数（キーの欄の数）を返す。"""
    from PySide6.QtCore import QRegularExpression
    from PySide6.QtWidgets import QLineEdit, QWidget

    assert isinstance(window, QWidget)
    return len(window.findChildren(QLineEdit, QRegularExpression("^shortcut_hotkey_")))


def test_menu_settings_glossary_action(make_ui: Callable[..., Ui]) -> None:
    """「用語集の設定…」を選ぶと、設定画面を用語集のまとまりを選んで開く。"""
    from voice_paste.ui.tray import TrayState

    # 準備
    ui = make_ui()
    ui.tray.set_state(TrayState.IDLE, busy=False)

    # 実行
    _action(ui.tray, "menu_settings_glossary").trigger()

    # 検証
    window = ui.controller._settings_window  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる
    assert window is not None
    assert window.isVisible()
    assert _current_group(window) == "用語集"
    window.try_close()


def test_menu_settings_glossary_action_when_minimized(make_ui: Callable[..., Ui]) -> None:
    """設定画面が最小化していれば、新しい窓を作らずに最小化を戻し、用語集のまとまりへ切り替える。"""
    from PySide6.QtCore import Qt

    from voice_paste.ui.tray import TrayState

    # 準備
    ui = make_ui()
    ui.tray.set_state(TrayState.IDLE, busy=False)
    _action(ui.tray, "menu_settings").trigger()
    window = ui.controller._settings_window  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる
    assert window is not None
    window.showMinimized()

    # 実行
    _action(ui.tray, "menu_settings_glossary").trigger()

    # 検証
    assert ui.controller._settings_window is window  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる
    assert not window.windowState() & Qt.WindowState.WindowMinimized
    assert _current_group(window) == "用語集"
    window.try_close()


# === menu_settings_shortcuts ===


def test_menu_settings_shortcuts_action(make_ui: Callable[..., Ui]) -> None:
    """「ショートカットの設定…」を選ぶと、ショートカットのまとまりを選んで開き、行を 1 つ追加する。"""
    from voice_paste.ui.tray import TrayState

    # 準備
    ui = make_ui()
    ui.tray.set_state(TrayState.IDLE, busy=False)

    # 実行
    _action(ui.tray, "menu_settings_shortcuts").trigger()

    # 検証
    window = ui.controller._settings_window  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる
    assert window is not None
    assert _current_group(window) == "ショートカット"
    assert _shortcut_rows(window) == 1
    window.close_without_confirm()


def test_menu_settings_shortcuts_action_when_open(make_ui: Callable[..., Ui]) -> None:
    """設定画面が開いていれば、同じ窓でショートカットのまとまりへ切り替えて行を 1 つ追加する。"""
    from voice_paste.ui.tray import TrayState

    # 準備
    ui = make_ui()
    ui.tray.set_state(TrayState.IDLE, busy=False)
    _action(ui.tray, "menu_settings_shortcuts").trigger()
    window = ui.controller._settings_window  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる

    # 実行
    _action(ui.tray, "menu_settings_shortcuts").trigger()

    # 検証
    assert ui.controller._settings_window is window  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる
    assert _shortcut_rows(window) == 2
    assert window is not None
    window.close_without_confirm()


# === menu_open_settings_folder・menu_open_log_folder ===


def test_menu_open_settings_folder_action(
    make_ui: Callable[..., Ui], opened_urls: list[QUrl]
) -> None:
    """「設定フォルダを開く」は settings.yaml のあるフォルダをエクスプローラーで開く。"""
    # 準備
    ui = make_ui()

    # 実行
    _action(ui.tray, "menu_open_settings_folder").trigger()

    # 検証
    assert [Path(url.toLocalFile()) for url in opened_urls] == [ui.deps.settings_dir]


def test_menu_open_log_folder_action(make_ui: Callable[..., Ui], opened_urls: list[QUrl]) -> None:
    """「ログフォルダを開く」はログのフォルダをエクスプローラーで開く。"""
    # 準備
    ui = make_ui()

    # 実行
    _action(ui.tray, "menu_open_log_folder").trigger()

    # 検証
    assert [Path(url.toLocalFile()) for url in opened_urls] == [ui.deps.log_dir]


def test_menu_open_history_folder_action(
    make_ui: Callable[..., Ui], opened_urls: list[QUrl]
) -> None:
    """「履歴フォルダを開く」は、履歴の配置先のフォルダが無ければ作ってから、エクスプローラーで開く。"""
    # 準備
    ui = make_ui()
    assert not ui.deps.history_dir.exists()

    # 実行
    _action(ui.tray, "menu_open_history_folder").trigger()

    # 検証
    assert ui.deps.history_dir.is_dir()
    assert [Path(url.toLocalFile()) for url in opened_urls] == [ui.deps.history_dir]


def test_menu_folders_when_always(make_ui: Callable[..., Ui]) -> None:
    """設定フォルダ・ログフォルダ・履歴フォルダ・再起動・終了は、どの状態でも出して押せる。"""
    # 準備
    ui = make_ui()

    # 実行
    ui.notify_state("api", "recording")

    # 検証
    for name in (
        "menu_open_settings_folder",
        "menu_open_log_folder",
        "menu_open_history_folder",
        "menu_restart",
        "menu_quit",
    ):
        assert _action(ui.tray, name).isEnabled()


# === menu_restart・menu_quit ===


def test_menu_restart_action_when_idle(make_ui: Callable[..., Ui]) -> None:
    """待機中に「再起動」を選ぶと、すぐ再起動する。"""
    # 準備
    ui = make_ui()
    ui.notify_state(None)

    # 実行
    _action(ui.tray, "menu_restart").trigger()

    # 検証
    mock_of(ui.deps.request_restart).assert_called_once()


def test_menu_quit_action_when_idle(make_ui: Callable[..., Ui]) -> None:
    """待機中に「終了」を選ぶと、すぐ終了する。"""
    # 準備
    ui = make_ui()
    ui.notify_state(None)

    # 実行
    _action(ui.tray, "menu_quit").trigger()

    # 検証
    mock_of(ui.deps.request_quit).assert_called_once()


@pytest.mark.parametrize(
    ("menu", "requested"),
    [("menu_restart", "request_restart"), ("menu_quit", "request_quit")],
)
def test_menu_exit_when_busy(make_ui: Callable[..., Ui], menu: str, requested: str) -> None:
    """処理中に「再起動」「終了」を選ぶと、アイコンはその時点で非表示にし、その回を届け終えてから行う。"""
    # 準備
    ui = make_ui()
    ui.notify_state("hotkey", "transcribing")
    hidden = MagicMock()
    ui.tray._icon.hide = hidden  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる

    # 実行
    _action(ui.tray, menu).trigger()
    called_while_busy = getattr(ui.deps, requested).call_count
    ui.notify_state(None)

    # 検証
    hidden.assert_called_once()
    assert called_while_busy == 0
    getattr(ui.deps, requested).assert_called_once()


def test_menu_settings_action(make_ui: Callable[..., Ui], tmp_path: Path) -> None:
    """「設定…」を選ぶと設定画面を出力先のまとまりを選んで開く。"""
    from voice_paste.ui.tray import TrayState

    # 準備
    ui = make_ui()
    ui.tray.set_state(TrayState.IDLE, busy=False)

    # 実行
    _action(ui.tray, "menu_settings").trigger()

    # 検証
    assert ui.controller._settings_window is not None  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる
    assert _current_group(ui.controller._settings_window) == "出力先"  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる
    ui.controller._settings_window.try_close()  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる


# === メニューの見た目 ===


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_menu_colors_when_theme(
    make_ui: Callable[..., Ui],
    apply_theme_to_app: Callable[[str], None],
    theme: Literal["light", "dark"],
) -> None:
    """メニューの面は color.*.surface、外側の縁は color.*.frame の色で描く（* は ui.theme で決まる明暗）。"""
    from voice_paste.ui.style import load_tokens

    # 準備
    apply_theme_to_app(theme)
    ui = make_ui()
    menu = ui.tray._icon.contextMenu()  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる
    menu.ensurePolished()
    menu.resize(menu.sizeHint())

    # 実行
    edge, face = edge_and_face_colors(menu)

    # 検証
    colors = load_tokens().color[theme]
    assert edge == QColor(colors["frame"])
    assert face == QColor(colors["surface"])
