"""ui の単体テスト用の偽物と組み立て。

UiDeps の関数は全て Mock に、経過の時計は進められる時計に差し替える。
画面・トレイの組み立て（引数）はここに集め、テスト本体は組み立ての構造を知らずに済ませる。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from PySide6.QtCore import QObject

    from voice_paste.features.session.types import Session
    from voice_paste.shared.settings import PresetBase, Settings
    from voice_paste.ui.controller import UiDeps
    from voice_paste.ui.tray import Tray

SESSION_STARTED_AT = datetime(2026, 10, 3, 12, 0, tzinfo=UTC)

OUTPUT_TITLES = {
    "paste_and_send": "貼り付けて送信",
    "paste_only": "貼り付けのみ",
    "copy_only": "コピーのみ",
}
"""画面に出す出力先の名前（出力先の ID → 名前。API 専用の出力先を除く）。"""

OUTPUT_HINTS = {
    "paste_and_send": "貼り付けたい場所にカーソルを合わせてください",
    "paste_only": "貼り付けたい場所にカーソルを合わせてください",
    "copy_only": "起こした文字をクリップボードにコピーします",
}
"""文字起こし中の画面に出す出力先ごとの案内（出力先の ID → 文言）。"""

PRESET_KIND_TITLES = {"browser": "ブラウザ添付", "endpoint": "エンドポイントへ送信"}
"""カスタムプリセットの種類の名前（種類 → 名前。PRESET_KINDS の並び）。"""


def find[WidgetT: QObject](root: QObject, cls: type[WidgetT], name: str) -> WidgetT:
    """画面の項目 ID（objectName）の部品を引く。無ければ失敗させる。"""
    found = root.findChild(cls, name)
    assert found is not None, f"{name} の部品が無い"
    return found


class FakeClock:
    """進められる経過の時計（秒）。文字起こし中の表示の clock に渡す。"""

    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        """今の時刻（秒）を返す。"""
        return self.now


def make_ui_deps(
    tmp_path: Path, *, settings: Settings | None = None, **overrides: object
) -> UiDeps:
    """全ての関数を Mock にした UiDeps を作る。settings は get_settings が返す設定（既定は既定の設定）、overrides は項目ごとの差し替え。"""
    from tests.unit.voice_paste.settings_helpers import load_test_default_settings
    from voice_paste.main import SETTINGS_MODEL
    from voice_paste.shared.settings import GlossaryPresetSettings, GlossarySettings
    from voice_paste.shared.timeouts import timeout_setting_keys
    from voice_paste.ui.controller import UiDeps as UiDepsModel

    fields: dict[str, object] = {
        "start": MagicMock(return_value=None),
        "pause": MagicMock(return_value=None),
        "resume": MagicMock(return_value=None),
        "complete": MagicMock(return_value=None),
        "cancel": MagicMock(return_value=None),
        "current_session": MagicMock(return_value=None),
        "level": MagicMock(return_value=0.0),
        "get_settings": MagicMock(return_value=settings or load_test_default_settings()),
        "save_settings": MagicMock(return_value=False),
        "settings_dir": tmp_path,
        "log_dir": tmp_path / "log",
        "request_restart": MagicMock(return_value=None),
        "request_quit": MagicMock(return_value=None),
        "output_titles": OUTPUT_TITLES,
        "output_hints": OUTPUT_HINTS,
        "preset_kind_titles": PRESET_KIND_TITLES,
        "list_glossaries": MagicMock(
            return_value=[GlossarySettings(name="yogo", path=tmp_path / "yogo.csv")]
        ),
        "read_glossary": MagicMock(return_value=[]),
        "new_glossary_path": MagicMock(return_value=tmp_path / "glossaries" / "glossary_1.csv"),
        "copy": MagicMock(return_value=None),
        "set_hotkey_capturing": MagicMock(return_value=None),
        "reload_hotkeys": MagicMock(return_value=None),
        "switch_glossary_preset": MagicMock(return_value=True),
        "apply_theme": MagicMock(return_value=None),
        "switch_output": MagicMock(return_value=None),
        "list_glossary_presets": MagicMock(
            return_value=[GlossaryPresetSettings(name="既定", glossaries=["yogo"])]
        ),
        "hidden_setting_keys": frozenset(),
        "reports_progress": True,
        "reset_settings": MagicMock(return_value=(load_test_default_settings(), False)),
        "default_settings": MagicMock(return_value=load_test_default_settings()),
        "start_audio_file": MagicMock(return_value=None),
        "history_dir": tmp_path / "history",
        "begin_settings_editing": MagicMock(return_value=None),
        "end_settings_editing": MagicMock(return_value=None),
    }
    fields.update(overrides)
    # タイムアウトのまとまりは、アプリと同じく常に欄を出さない
    hidden_keys = cast("frozenset[str]", fields["hidden_setting_keys"])
    fields["hidden_setting_keys"] = hidden_keys | timeout_setting_keys(SETTINGS_MODEL)
    # 項目の値は Mock のため、項目名を引数名にして渡す
    return cast("Callable[..., UiDeps]", UiDepsModel)(**fields)


def make_tray(tmp_path: Path) -> Tray:
    """設定・ログ・履歴のフォルダを一時フォルダの下にしたトレイを作る。"""
    from voice_paste.ui.tray import Tray as TrayWidget

    return TrayWidget(
        settings_dir=tmp_path, log_dir=tmp_path / "log", history_dir=tmp_path / "history"
    )


def make_session(
    entry: str,
    state: str,
    *,
    output_id: str | None = None,
    output_preset: PresetBase | None = None,
    audio_path: Path | None = None,
) -> Session:
    """入口と状態を指定した Session を作る。output_id・output_preset は確定で選んだ固定の出力先の ID とカスタムプリセット、audio_path は入口が audio_file のときに指定した音声ファイル。"""
    from voice_paste.features.session.types import Session as SessionModel
    from voice_paste.features.session.types import SessionState
    from voice_paste.shared.types import Entry

    return SessionModel(
        id="session-1",
        entry=Entry(entry),
        state=SessionState(state),
        started_at=SESSION_STARTED_AT,
        callback_url=None,
        output_id=output_id,
        output_preset=output_preset,
        audio_path=audio_path,
    )
