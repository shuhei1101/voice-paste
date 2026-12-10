"""プリセットの種類を追加するときに変える既存のモジュール（preset_kind_extensibility）の非機能要件テスト。

試しのプリセットの種類（プリセットとオプションの設定のモデル・届ける関数・注入するものを選ぶ関数）を
PRESET_KINDS の後ろへ登録しただけの一覧から、main.py と同じ手順で設定のモデル（build_settings_model）・
配線（_wire_preset_kinds）・UiDeps を組み、設定の読み書き・オプションの既定値・設定画面のタブと欄・
録音の画面のボタン・届けに乗ることを確認する。
src/ のファイルは変えない。画面は offscreen の QApplication で開き、外部連携は Mock に差し替える。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal
from unittest.mock import MagicMock

from pydantic import BaseModel, Field
from PySide6.QtWidgets import QLineEdit, QListWidget, QPushButton, QWidget

from tests.integration.ui.helpers import button_texts
from tests.support.mocks import mock_of
from tests.unit.voice_paste.settings_helpers import field_as
from tests.unit.voice_paste.ui.helpers import PRESET_KIND_TITLES, make_ui_deps
from voice_paste.features.outputs import OUTPUTS, OutputDeps, deliver
from voice_paste.features.outputs.registry import PRESET_KINDS
from voice_paste.features.outputs.types import PresetKindSpec
from voice_paste.features.transcription.registry import ENGINES
from voice_paste.main import _wire_preset_kinds  # pyright: ignore[reportPrivateUsage] テストで内部の状態と関数を確かめる
from voice_paste.shared.constants import resolve_app_paths
from voice_paste.shared.settings import (
    RELOAD_IMMEDIATE,
    EngineChoice,
    PresetBase,
    build_settings_model,
    load_settings,
    save_settings,
)
from voice_paste.shared.types import Entry, TranscriptionOutcome
from voice_paste.ui.windows.recording_window import RecordingWindow
from voice_paste.ui.windows.settings_window import SettingsWindow

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from PySide6.QtWidgets import QApplication

TRIAL_KIND = "try_kind"
TRIAL_KIND_TITLE = "試しの種類"
TRIAL_PRESET_TITLE = "試しのプリセット"
TRIAL_URL = "https://example.com/try"
TRIAL_DELAY_SEC = 1.0


class TrialPreset(PresetBase):
    """試しの種類のプリセットの設定のモデル（種類・名前・URL・確定のホットキー・有効か）。"""

    kind: Literal["try_kind"] = Field(  # pyright: ignore[reportIncompatibleVariableOverride] 判別子は種類の値に狭める
        default=TRIAL_KIND,
        description="プリセットの種類（設定の presets[] の判別子）",
        json_schema_extra={"reload": RELOAD_IMMEDIATE},
    )


class TrialOptions(BaseModel):
    """試しの種類の全てのプリセットで使用するオプション。"""

    delay_sec: float = Field(
        default=TRIAL_DELAY_SEC,
        description="試しの間（秒）",
        ge=0,
        json_schema_extra={"reload": RELOAD_IMMEDIATE},
    )


def _trial_handler(outcome: TranscriptionOutcome, preset: PresetBase, *, write: object) -> None:
    """試しの種類の届ける関数。起こした文字とプリセットの URL を、注入された関数へ指定する。"""
    assert callable(write)
    write(f"{preset.url} {outcome.text}")


def _trial_inject(deps: OutputDeps) -> Mapping[str, object]:
    """試しの種類の注入するものを選ぶ関数。クリップボードへ記載する関数だけを指定する。"""
    return {"write": deps.copy}


def test_preset_kind_extensibility(tmp_path: Path, qapp: QApplication) -> None:
    """試しのプリセットの種類を PRESET_KINDS の並びへの登録だけで追加すると、設定の読み書き・オプションの既定値・設定画面のタブと欄・録音の画面のボタン・届けに乗る（正常系）。"""
    # 準備: PRESET_KINDS の後ろに試しの種類を追加した一覧から、main.py と同じ手順で設定のモデルを組む
    trial = PresetKindSpec(
        kind=TRIAL_KIND,
        title=TRIAL_KIND_TITLE,
        handler=_trial_handler,  # type: ignore[arg-type] 注入する関数は _wire_preset_kinds が部分適用する
        settings_model=TrialPreset,
        options_model=TrialOptions,
        inject=_trial_inject,
    )
    preset_kinds = (*PRESET_KINDS, trial)
    settings_model = build_settings_model(
        [spec.settings_model for spec in OUTPUTS if spec.settings_model is not None],
        preset_models=[spec.settings_model for spec in preset_kinds],
        preset_option_models={
            spec.kind: spec.options_model for spec in preset_kinds if spec.options_model is not None
        },
        engines=[EngineChoice(spec.name, spec.title, spec.settings_model) for spec in ENGINES],
    )
    paths = resolve_app_paths(tmp_path)

    # 実行: 設定の読み書き（preset_options.try_kind を持たない既定の設定を読み、試しの種類のプリセットを 1 件加えて保存して読み直す）
    defaults = load_settings(paths, settings_model)
    save_settings(
        paths,
        defaults,
        defaults.model_copy(
            update={
                "presets": [
                    *defaults.presets,
                    TrialPreset(title=TRIAL_PRESET_TITLE, url=TRIAL_URL, hotkey="<ctrl>+<alt>+y"),
                ]
            }
        ),
    )
    reloaded = load_settings(paths, settings_model)

    # 検証: presets の最後が試しのプリセットで、preset_options.try_kind が既定値（delay_sec 1.0）で補われる
    assert isinstance(reloaded.presets[-1], TrialPreset)
    assert reloaded.presets[-1].url == TRIAL_URL
    assert field_as(reloaded.preset_options, "try_kind", TrialOptions).delay_sec == TRIAL_DELAY_SEC

    # 実行・検証: 設定画面の種類のタブと presets の url の欄（種類の名前は UiDeps.preset_kind_titles から参照する）
    ui_deps = make_ui_deps(
        tmp_path,
        settings=reloaded,
        preset_kind_titles={**PRESET_KIND_TITLES, TRIAL_KIND: TRIAL_KIND_TITLE},
    )
    settings_window = SettingsWindow(ui_deps)
    try:
        menu = settings_window.findChild(QListWidget, "group_menu")
        assert menu is not None
        assert TRIAL_KIND_TITLE in [menu.item(row).text() for row in range(menu.count())]
        panel = settings_window.findChild(QWidget, f"preset_list_{TRIAL_KIND}")
        assert panel is not None
        url_edit = panel.findChild(QLineEdit, "preset_url_0")
        assert url_edit is not None
        assert url_edit.text() == TRIAL_URL
    finally:
        settings_window.close_without_confirm()

    # 実行・検証: 録音の画面のボタン
    recording_window = RecordingWindow(ui_deps)
    try:
        recording_window.open()
        button = recording_window.findChild(QPushButton, "preset_button_0")
        assert button is not None
        assert button_texts(button) == [TRIAL_PRESET_TITLE, "Ctrl+Alt+Y"]
    finally:
        recording_window.close_window()

    # 実行・検証: 届け（試しの handler が inject の指定したものと共に呼ばれる）
    deps = OutputDeps(
        copy=MagicMock(),
        paste=MagicMock(),
        send_enter=MagicMock(),
        sleep=MagicMock(),
        jitter=MagicMock(),
        post=MagicMock(),
        get_settings=lambda: reloaded,
        notify_copied=MagicMock(),
        open_window=MagicMock(),
        get_enter_delay_sec=MagicMock(),
    )
    outcome = TranscriptionOutcome(
        session_id="session-1", result="transcribed", text="テスト", error=None
    )
    deliver(
        Entry.HOTKEY,
        None,
        reloaded.presets[-1],
        None,
        outcome,
        enabled_ids=frozenset(),
        outputs=(),
        preset_kinds=_wire_preset_kinds(deps, preset_kinds),
    )
    mock_of(deps.copy).assert_called_once_with(f"{TRIAL_URL} テスト")
