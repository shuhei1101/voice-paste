"""ui の単体テスト用の偽物と組み立て。

UiDeps の関数は全て Mock に、経過の時計は進められる時計に差し替える。
画面・トレイの組み立て（引数）はここに集め、テスト本体は組み立ての構造を知らずに済ませる。
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

if TYPE_CHECKING:
    from pathlib import Path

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
    from voice_paste.shared.settings import GlossarySettings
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
    }
    for name in ("suspend_hotkeys", "resume_hotkeys", "set_hotkey_capturing", "reload_hotkeys"):
        if name in {field.name for field in dataclasses.fields(UiDepsModel)}:
            fields[name] = MagicMock(return_value=None)
    if "switch_glossary_preset" in {field.name for field in dataclasses.fields(UiDepsModel)}:
        fields["switch_glossary_preset"] = MagicMock(return_value=True)
    if "apply_theme" in {field.name for field in dataclasses.fields(UiDepsModel)}:
        fields["apply_theme"] = MagicMock(return_value=None)
    if "switch_output" in {field.name for field in dataclasses.fields(UiDepsModel)}:
        fields["switch_output"] = MagicMock(return_value=None)
    if "list_glossary_presets" in {field.name for field in dataclasses.fields(UiDepsModel)}:
        from voice_paste.shared.settings import GlossaryPresetSettings

        fields["list_glossary_presets"] = MagicMock(
            return_value=[GlossaryPresetSettings(name="既定", glossaries=["yogo"])]
        )
    if "hidden_setting_keys" in {field.name for field in dataclasses.fields(UiDepsModel)}:
        fields["hidden_setting_keys"] = frozenset()
    if "reports_progress" in {field.name for field in dataclasses.fields(UiDepsModel)}:
        fields["reports_progress"] = True
    if "reset_settings" in {field.name for field in dataclasses.fields(UiDepsModel)}:
        fields["reset_settings"] = MagicMock(return_value=(load_test_default_settings(), False))
    if "default_settings" in {field.name for field in dataclasses.fields(UiDepsModel)}:
        fields["default_settings"] = MagicMock(return_value=load_test_default_settings())
    fields["start_audio_file"] = MagicMock(return_value=None)
    fields["history_dir"] = tmp_path / "history"
    fields.update(overrides)
    return UiDepsModel(**fields)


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
