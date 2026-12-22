"""システムトレイのアイコン・メニュー・通知。"""

from __future__ import annotations

import logging
from enum import StrEnum
from typing import TYPE_CHECKING, Literal

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from voice_paste.shared.constants import REPO_ROOT
from voice_paste.ui.windows.settings_window import format_hotkey

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path, PurePath

logger = logging.getLogger(__name__)

TRAY_ICON_DIR: Path = REPO_ROOT / "resources"
"""トレイのアイコンの画像（`tray_{TrayState の値}.png`）を置いたフォルダ。"""

TOOLTIP_PREFIX: str = "voice-paste: "
"""アイコンのヒントの先頭。"""

MESSAGE_MSEC: int = 10_000
"""通知を出しておく時間（ミリ秒）。通知は数秒で畳まれ、通知センターには残らない。"""

type FailureEvent = Literal[
    "microphone_unavailable",
    "transcription_failed",
    "delivery_failed",
    "api_unavailable",
    "engine_unavailable",
    "engine_fallback",
    "engine_settings_mismatch",
    "settings_invalid",
    "paste_unavailable",
    "audio_file_unsupported",
    "audio_file_transcription_failed",
    "audio_file_delivery_failed",
]
"""トレイの通知で知らせる失敗の種類（engine_unavailable・engine_fallback・engine_settings_mismatch・settings_invalid・paste_unavailable は起動のときの失敗。engine_fallback は Haas からローカルの Whisper へ切り戻したとき。engine_settings_mismatch は起動の前から動いている Haas のサーバーが設定と違うとき。paste_unavailable は Linux の Wayland のセッションでキーの送信の機器を開けないとき）。"""

FAILURE_TITLES: dict[str, str] = {
    "microphone_unavailable": "録音を開始できませんでした",
    "transcription_failed": "文字起こしできませんでした",
    "delivery_failed": "届けられませんでした",
    "api_unavailable": "API を使用できません",
    "engine_unavailable": "起動できませんでした",
    "engine_fallback": "Haas を使用できません",
    "engine_settings_mismatch": "Haas の設定を反映できません",
    "settings_invalid": "起動できませんでした",
    "paste_unavailable": "貼り付けを使用できません",
    "audio_file_unsupported": "音声ファイルを開けませんでした",
    "audio_file_transcription_failed": "文字起こしできませんでした",
    "audio_file_delivery_failed": "届けられませんでした",
}
"""知らせの種類ごとの、通知の見出し。"""

MICROPHONE_BODY: str = "マイクを使用できません。マイクが接続されているか、ほかのアプリが使用していないかを確認してください。"
"""マイクを開けないときの通知の本文（理由は固定）。"""

FAILURE_BODY_SUFFIXES: dict[str, str] = {
    "transcription_failed": "録音は履歴に残っています。",
    "delivery_failed": "起こした文字は履歴に残っています。",
    "api_unavailable": "ホットキーとトレイからの録音は使えます。",
    "audio_file_transcription_failed": "指定したファイルは元の場所に残っています。",
    "audio_file_delivery_failed": "指定したファイルは元の場所に残っているので、もう一度文字に起こせます。",
}
"""知らせの種類ごとの、理由の後に添える文（履歴に残っていること・次にすること）。"""

AUDIO_FILE_UNSUPPORTED_BODY: str = (
    "「{name}」は音声として読めない形式です。WAV・MP3・M4A などの音声ファイルを選んでください。"
)
"""読めない形式の音声ファイルを選んだときの通知の本文（{name} はファイル名）。"""

COPY_COMPLETED_TITLE: str = "コピーしました"
"""コピーの完了の通知の見出し。"""

COPY_COMPLETED_BODY: str = (
    "任意の場所に貼り付けてください。この通知を押すと、もう一度コピーします。"
)
"""コピーの完了の通知の本文（固定の文）。"""

GLOSSARY_PRESET_SWITCHED_TITLE: str = "用語集のプリセットを切り替えました"
GLOSSARY_PRESET_SWITCHED_BODY: str = "次の録音から「{name}」で補正します。"
"""ショートカットで用語集のプリセットを切り替えたときの通知の見出しと本文（{name} はプリセットの名前）。"""

STARTUP_BODY_FORMATS: dict[str, str] = {
    "engine_unavailable": "文字起こしのエンジンを準備できませんでした（{reason}）。設定を修正して再起動してください。",
    "engine_fallback": "{reason}",
    "engine_settings_mismatch": "動いている Haas のサーバーの{reason}が設定と違います。今のサーバーのまま起こします。設定の値を使うには、サーバーを止めてから再起動してください（使い方「Haas で文字に起こす」）。",
    "settings_invalid": "設定ファイルを読み込めませんでした（{reason}）。{paths} を修正して再起動してください。",
    "paste_unavailable": "貼り付けのキーを送信できません（{reason}）。/dev/uinput の権限を設定して PC を再起動してください（使い方「Wayland で貼り付けを使用できるようにする」）。「コピーのみ」は使えます。",
}
"""起動に失敗したときの通知の本文（知らせの種類ごと）。"""

PATH_SEPARATOR: str = "・"
"""設定を読めないときの通知の本文で、読めなかったファイルのパスをつなぐ文字。"""


class TrayState(StrEnum):
    """トレイのアイコンとヒントの出し分け。値は `resources/tray_{値}.png` のファイル名。"""

    STARTING = "starting"
    """準備中（起動してから待機中になるまで）。"""

    IDLE = "idle"
    """待機中（録音セッションが無い）。"""

    RECORDING = "recording"
    """録音中（recording・paused・stopped）。"""

    TRANSCRIBING = "transcribing"
    """文字起こし中（transcribing・delivering）。"""

    FAILED = "failed"
    """失敗（文字起こしのエンジンを準備できなかった起動。次の起動まで続く）。"""


STATE_NAMES: dict[TrayState, str] = {
    TrayState.STARTING: "準備中",
    TrayState.IDLE: "待機中",
    TrayState.RECORDING: "録音中",
    TrayState.TRANSCRIBING: "文字起こし中",
    TrayState.FAILED: "失敗",
}
"""状態ごとの、ヒントに出す名前。"""


class RecordingWindowState(StrEnum):
    """トレイの「録音の画面を表示」の出し分け。"""

    HIDDEN = "hidden"
    """隠している（ホットキー・トレイの recording・paused で、その回の録音の画面を隠している。項目を押せる）。"""

    SHOWN = "shown"
    """表示中（ホットキー・トレイの recording・paused で、録音の画面が出ている）。"""

    NO_WINDOW = "no_window"
    """画面を出さない録音（`recording.hide_window` がオンの録音か、API の録音）。"""

    NOT_RECORDING = "not_recording"
    """録音していない（待機中・文字起こし中・準備に失敗した起動）。"""


START_TEXT: str = "録音を開始"
SHOW_WINDOW_TEXT: str = "録音の画面を表示"
SETTINGS_TEXT: str = "設定…"
SETTINGS_GLOSSARY_TEXT: str = "用語集の設定…"
SETTINGS_SHORTCUTS_TEXT: str = "ショートカットの設定…"
AUDIO_FILE_TEXT: str = "音声ファイルを文字に起こす…"
HISTORY_FOLDER_TEXT: str = "履歴フォルダを開く"
BUSY_SUFFIX: str = "（処理中）"
FAILED_SUFFIX: str = "（準備に失敗）"
"""メニューの「録音を開始」「録音の画面を表示」「音声ファイルを文字に起こす…」「履歴フォルダを開く」と設定の 3 項目の文言と、押せない理由の添え字。"""

SHOW_WINDOW_REASONS: dict[RecordingWindowState, str] = {
    RecordingWindowState.SHOWN: "（表示中）",
    RecordingWindowState.NO_WINDOW: "（画面を表示しない録音）",
    RecordingWindowState.NOT_RECORDING: "（録音していません）",
}
"""「録音の画面を表示」を押せないときに、項目名へ添える理由（隠している間は押せるため添えない）。"""


class Tray(QObject):
    """QSystemTrayIcon で状態ごとのアイコン・メニュー・通知を出す。選ばれた操作は Signal で伝える。"""

    start_requested = Signal()
    """「録音を開始」・アイコンの左クリック。"""

    settings_requested = Signal()
    """「設定…」。"""

    settings_glossary_requested = Signal()
    """「用語集の設定…」。"""

    settings_shortcuts_requested = Signal()
    """「ショートカットの設定…」。"""

    restart_requested = Signal()
    """「再起動」。"""

    quit_requested = Signal()
    """「終了」。"""

    show_window_requested = Signal()
    """「録音の画面を表示」・録音の画面を隠している間のアイコンの左クリック。"""

    recopy_requested = Signal(str)
    """コピーの完了の通知を押した（その通知のときに起こした文字を渡す）。"""

    audio_file_requested = Signal()
    """「音声ファイルを文字に起こす…」。"""

    def __init__(self, settings_dir: Path, log_dir: Path, history_dir: Path) -> None:
        """設定・ログ・履歴のフォルダを受け、準備中のアイコンとメニューを出す。"""
        super().__init__()
        self._settings_dir = settings_dir
        self._log_dir = log_dir
        self._history_dir = history_dir
        self._failed = False
        self._failed_settings_enabled = True
        self._copied_text: str | None = None
        self._message_opens_log = False
        self._start_hotkey = ""
        self._start_label = START_TEXT
        self._window_state = RecordingWindowState.NOT_RECORDING
        self._icons = {
            state: QIcon(str(TRAY_ICON_DIR / f"tray_{state.value}.png")) for state in TrayState
        }

        self._icon = QSystemTrayIcon(self)
        menu = QMenu()
        self._menu = menu
        self._start_action = self._add_item(menu, "menu_start", START_TEXT)
        self._show_window_action = self._add_item(menu, "menu_show_window", SHOW_WINDOW_TEXT)
        self._audio_file_action = self._add_item(
            menu, "menu_transcribe_audio_file", AUDIO_FILE_TEXT
        )
        menu.addSeparator()
        self._settings_action = self._add_item(menu, "menu_settings", SETTINGS_TEXT)
        self._settings_glossary_action = self._add_item(
            menu, "menu_settings_glossary", SETTINGS_GLOSSARY_TEXT
        )
        self._settings_shortcuts_action = self._add_item(
            menu, "menu_settings_shortcuts", SETTINGS_SHORTCUTS_TEXT
        )
        open_settings_folder = self._add_item(
            menu, "menu_open_settings_folder", "設定フォルダを開く"
        )
        open_log_folder = self._add_item(menu, "menu_open_log_folder", "ログフォルダを開く")
        open_history_folder = self._add_item(menu, "menu_open_history_folder", HISTORY_FOLDER_TEXT)
        menu.addSeparator()
        restart_action = self._add_item(menu, "menu_restart", "再起動")
        quit_action = self._add_item(menu, "menu_quit", "終了")

        self._start_action.triggered.connect(self.start_requested)
        self._show_window_action.triggered.connect(self.show_window_requested)
        self._audio_file_action.triggered.connect(self.audio_file_requested)
        self._settings_action.triggered.connect(self.settings_requested)
        self._settings_glossary_action.triggered.connect(self.settings_glossary_requested)
        self._settings_shortcuts_action.triggered.connect(self.settings_shortcuts_requested)
        open_settings_folder.triggered.connect(lambda: self._open_folder(self._settings_dir))
        open_log_folder.triggered.connect(self._open_log_folder)
        open_history_folder.triggered.connect(self._open_history_folder)
        restart_action.triggered.connect(self.restart_requested)
        quit_action.triggered.connect(self.quit_requested)

        self._icon.setContextMenu(menu)
        self._icon.activated.connect(self._on_activated)
        self._icon.messageClicked.connect(self._on_message_clicked)
        # Windows はボタンの名前を、アイコンを出した時点のヒントと今のヒントをつないで作る。
        # 準備中のヒントが残らないよう、画像だけを付けてアイコンを出してから、ヒントを付ける
        self._icon.setIcon(self._icons[TrayState.STARTING])
        self._icon.show()
        self.set_state(TrayState.STARTING, busy=False)
        self.set_recording_window(RecordingWindowState.NOT_RECORDING)

    @property
    def icon(self) -> QSystemTrayIcon:
        """トレイのアイコン（メニュー・通知・ツールチップを持つ）。"""
        return self._icon

    @property
    def start_action(self) -> QAction:
        """メニューの録音の開始・確定の項目。"""
        return self._start_action

    def set_state(self, state: TrayState, *, busy: bool) -> None:
        """アイコン・ヒント・メニューの押せる項目と文言を状態に合わせる。"""
        # 1. 失敗の起動なら、状態を失敗のままにし、録音と音声ファイルを押せなくする。設定の 3 項目は settings_enabled のときだけ押せるままにする
        if self._failed:
            self._apply(
                TrayState.FAILED,
                start_text=START_TEXT + FAILED_SUFFIX,
                audio_file_text=AUDIO_FILE_TEXT + FAILED_SUFFIX,
                start_enabled=False,
                settings_enabled=self._failed_settings_enabled,
            )
            return

        # 2. それ以外は、状態の画像とヒントに替え、処理中なら録音と音声ファイルを押せなくする（設定の 3 項目は押せるまま）。
        #    準備中は、配線が終わるまで受け手が無いため録音・音声ファイルと設定の 3 項目を押せなくする
        self._apply(
            state,
            start_text=START_TEXT + (BUSY_SUFFIX if busy else ""),
            audio_file_text=AUDIO_FILE_TEXT + (BUSY_SUFFIX if busy else ""),
            start_enabled=state is TrayState.IDLE and not busy,
            settings_enabled=state is not TrayState.STARTING,
        )

    def set_failed(self, *, settings_enabled: bool) -> None:
        """起動に失敗した起動として、アイコンを失敗にする。settings_enabled が偽なら「設定…」も押せなくする。"""
        self._failed = True
        self._failed_settings_enabled = settings_enabled
        self.set_state(TrayState.FAILED, busy=False)

    def set_start_hotkey(self, hotkey: str) -> None:
        """「録音を開始」の右に出すホットキー（pynput の書式）を替える。"""
        self._start_hotkey = hotkey
        self._apply_start_text()

    def set_recording_window(self, state: RecordingWindowState) -> None:
        """「録音の画面を表示」の文言・押せるか・太字を、録音の画面の状態に合わせる。"""
        self._window_state = state
        # 1. 隠している間は押せるようにし、アイコンの左クリックと同じ操作の既定の項目として太字にする
        if state is RecordingWindowState.HIDDEN:
            text, enabled = SHOW_WINDOW_TEXT, True
        # 2. それ以外は、状態ごとの理由を添えて押せなくし、太字を外す
        else:
            text, enabled = SHOW_WINDOW_TEXT + SHOW_WINDOW_REASONS[state], False
        self._show_window_action.setText(text)
        self._show_window_action.setEnabled(enabled)
        font = self._show_window_action.font()
        font.setBold(enabled)
        self._show_window_action.setFont(font)

    def show_failure(
        self, event: FailureEvent, detail: str | None, *, paths: Sequence[PurePath] = ()
    ) -> None:
        """知らせの種類の見出しと本文で、警告のアイコンの Windows の通知を出す。通知を押すとログフォルダを開く。"""
        # 押されたときにログフォルダを開くよう、コピーの完了の起こした文字を手放す
        self._copied_text = None
        self._message_opens_log = True
        title = FAILURE_TITLES[event]
        if event == "microphone_unavailable":
            body = MICROPHONE_BODY
        elif event == "audio_file_unsupported":
            body = AUDIO_FILE_UNSUPPORTED_BODY.format(name=detail)
        elif event in STARTUP_BODY_FORMATS:
            # 設定を読めないときは、読めなかったファイルのパスを「・」でつないで出す
            body = STARTUP_BODY_FORMATS[event].format(
                reason=detail, paths=PATH_SEPARATOR.join(str(path) for path in paths)
            )
        else:
            body = (f"{detail}。" if detail else "") + FAILURE_BODY_SUFFIXES[event]
        self._icon.showMessage(title, body, QSystemTrayIcon.MessageIcon.Warning, MESSAGE_MSEC)

    def show_copy_completed(self, text: str) -> None:
        """コピーの完了の見出しと本文で、情報のアイコンの Windows の通知を出す。通知を押すと起こした文字をもう一度コピーする。"""
        # 押されたときにコピーし直せるよう、起こした文字を持つ（通知には出さない）
        self._copied_text = text
        self._message_opens_log = False
        self._icon.showMessage(
            COPY_COMPLETED_TITLE,
            COPY_COMPLETED_BODY,
            QSystemTrayIcon.MessageIcon.Information,
            MESSAGE_MSEC,
        )

    def show_glossary_preset_switched(self, name: str) -> None:
        """用語集のプリセットを切り替えた見出しと本文で、情報のアイコンの Windows の通知を出す。通知を押しても何もしない。"""
        self._copied_text = None
        self._message_opens_log = False
        self._icon.showMessage(
            GLOSSARY_PRESET_SWITCHED_TITLE,
            GLOSSARY_PRESET_SWITCHED_BODY.format(name=name),
            QSystemTrayIcon.MessageIcon.Information,
            MESSAGE_MSEC,
        )

    def hide(self) -> None:
        """トレイのアイコンの削除（処理中に再起動・終了を選んだときと、終わるとき）。"""
        self._icon.hide()

    # --- 内部 ---

    @staticmethod
    def _add_item(menu: QMenu, name: str, text: str) -> QAction:
        """メニューに項目を追加し、画面設計の項目 ID を objectName にする。"""
        action = menu.addAction(text)
        action.setObjectName(name)
        return action

    def _apply(
        self,
        state: TrayState,
        *,
        start_text: str,
        audio_file_text: str,
        start_enabled: bool,
        settings_enabled: bool,
    ) -> None:
        """アイコン・ヒント・メニューの項目の文言と押せるかを反映する。「音声ファイルを文字に起こす…」は「録音を開始」と同じときに押せる。"""
        self._icon.setIcon(self._icons[state])
        self._icon.setToolTip(f"{TOOLTIP_PREFIX}{STATE_NAMES[state]}")
        self._start_label = start_text
        self._apply_start_text()
        self._start_action.setEnabled(start_enabled)
        self._audio_file_action.setText(audio_file_text)
        self._audio_file_action.setEnabled(start_enabled)
        for action in (
            self._settings_action,
            self._settings_glossary_action,
            self._settings_shortcuts_action,
        ):
            action.setEnabled(settings_enabled)
        # 「録音を開始」は押せるときだけ太字にする（既定の項目）
        font = self._start_action.font()
        font.setBold(start_enabled)
        self._start_action.setFont(font)

    def _apply_start_text(self) -> None:
        """「録音を開始」の文言に、右に出すホットキーを付ける（`\\t` の後ろがメニューの右に出る）。"""
        suffix = f"\t{format_hotkey(self._start_hotkey)}" if self._start_hotkey else ""
        self._start_action.setText(self._start_label + suffix)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        """アイコンの左クリックは、録音の画面を隠している間は画面を戻し、そうでなければ「録音を開始」が押せるときだけ録音を始める。"""
        if reason != QSystemTrayIcon.ActivationReason.Trigger:
            return
        # 隠している: 録音の画面を戻す
        if self._window_state is RecordingWindowState.HIDDEN:
            self.show_window_requested.emit()
        # 待機中: 録音を始める（それ以外の録音から届けるまでの間は何もしない）
        elif self._start_action.isEnabled():
            self.start_requested.emit()

    def _on_message_clicked(self) -> None:
        """通知を押したとき、最後に出した通知がコピーの完了ならコピーし直しを頼み、失敗ならログフォルダを開く。"""
        # コピーの完了: 通知のときに起こした文字でもう一度コピーする
        if self._copied_text is not None:
            self.recopy_requested.emit(self._copied_text)
        # 失敗の通知: ログフォルダを開く
        elif self._message_opens_log:
            self._open_log_folder()
        # 用語集のプリセットの切り替えの通知: 何もしない

    def _open_log_folder(self) -> None:
        """ログのフォルダをエクスプローラーで開く。"""
        self._open_folder(self._log_dir)

    def _open_history_folder(self) -> None:
        """履歴のフォルダが無ければ作ってから、エクスプローラーで開く。"""
        self._history_dir.mkdir(parents=True, exist_ok=True)
        self._open_folder(self._history_dir)

    @staticmethod
    def _open_folder(folder: Path) -> None:
        """フォルダをエクスプローラーで開く。"""
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
