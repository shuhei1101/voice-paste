"""エンジンを追加するときに変える既存のモジュール（engine_extensibility）の非機能要件テスト。

試しのエンジン（設定のモデル・起動する関数）を ENGINES の後ろへ登録しただけの一覧に差し替え、
main.py と同じ手順で設定のモデル（build_settings_model）・UiDeps・build_engine を組み、
設定の読み書き・ポートの重なりの確認・設定画面のタブと欄・起動・OS で出さない欄に乗ることを確認する。
src/ のファイルは変えない。画面は offscreen の QApplication で開き、外部連携は Mock に差し替える。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar
from unittest.mock import MagicMock

import pytest
from pydantic import Field, ValidationError
from PySide6.QtWidgets import QComboBox, QTabWidget, QWidget

import voice_paste.features.transcription.registry as registry_module
from tests.unit.voice_paste.settings_helpers import field_as
from tests.unit.voice_paste.ui.helpers import make_ui_deps
from voice_paste.features.outputs import OUTPUTS
from voice_paste.features.outputs.registry import PRESET_KINDS
from voice_paste.features.transcription.registry import ENGINES, hidden_engine_setting_keys
from voice_paste.features.transcription.types import EngineDeps, EngineSpec
from voice_paste.main import build_engine
from voice_paste.shared.constants import resolve_app_paths
from voice_paste.shared.os_kind import OsKind
from voice_paste.shared.settings import (
    ENGINE_PORT_OVERLAP_ERROR_TYPE,
    RELOAD_RESTART,
    EngineChoice,
    EngineSettingsBase,
    build_settings_model,
    load_settings,
    save_settings,
)
from voice_paste.ui.windows.settings_window import SettingsWindow

if TYPE_CHECKING:
    from pathlib import Path

    from PySide6.QtWidgets import QApplication

TRIAL_NAME = "try_engine"
TRIAL_TITLE = "試しのエンジン"
TRIAL_PORT = 47830
TRIAL_DELAY_SEC = 1.0


class TrialEngineSettings(EngineSettingsBase):
    """試しのエンジンの設定のモデル（待ち受けのポートと、エンジンに固有の delay_sec）。"""

    port_field: ClassVar[str | None] = "port"

    port: int = Field(
        TRIAL_PORT,
        description="試しのエンジンが待ち受けるポート",
        ge=1,
        le=65535,
        json_schema_extra={"reload": RELOAD_RESTART},
    )
    delay_sec: float = Field(
        TRIAL_DELAY_SEC,
        description="試しの間（秒）",
        ge=0,
        json_schema_extra={"reload": RELOAD_RESTART},
    )


TRIAL_ENGINE = MagicMock(name="trial_engine")
TRIAL_STOP = MagicMock(name="trial_stop")


def _start_trial(deps: EngineDeps) -> tuple[MagicMock, MagicMock]:
    """試しのエンジンの起動する関数。試しの起こす関数と止める関数を返却する。"""
    return TRIAL_ENGINE, TRIAL_STOP


def _find_field(window: QWidget, key: str) -> QWidget | None:
    """設定画面の欄（項目 ID が `field_{キー}`）を参照する。"""
    return window.findChild(QWidget, f"field_{key}")


def test_engine_extensibility(
    tmp_path: Path, qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    """試しのエンジンを ENGINES の並びへの登録だけで追加すると、設定の読み書き・ポートの重なりの確認・設定画面のタブと欄・起動・OS で出さない欄に乗る（正常系）。"""
    # 準備: ENGINES の後ろに試しのエンジンを追加した一覧に差し替え、main.py と同じ手順で設定のモデルを組む
    trial = EngineSpec(
        name=TRIAL_NAME,
        title=TRIAL_TITLE,
        settings_model=TrialEngineSettings,
        start=_start_trial,
        reports_progress=True,
        supports_diarize=True,
        supports_line_breaks=True,
        unavailable_on=frozenset({OsKind.LINUX}),
    )
    engines = (*ENGINES, trial)
    monkeypatch.setattr(registry_module, "ENGINES", engines)
    settings_model = build_settings_model(
        [spec.settings_model for spec in OUTPUTS if spec.settings_model is not None],
        preset_models=[spec.settings_model for spec in PRESET_KINDS],
        preset_option_models={
            spec.kind: spec.options_model for spec in PRESET_KINDS if spec.options_model is not None
        },
        engines=[EngineChoice(spec.name, spec.title, spec.settings_model) for spec in engines],
    )
    paths = resolve_app_paths(tmp_path)

    # 実行: 設定の読み書き（transcription.try_engine を持たない既定の設定を読み、エンジンを試しのエンジンにして保存して読み直す）
    defaults = load_settings(paths, settings_model)
    save_settings(
        paths,
        defaults,
        defaults.model_copy(
            update={
                "transcription": defaults.transcription.model_copy(update={"engine": TRIAL_NAME})
            }
        ),
    )
    reloaded = load_settings(paths, settings_model)

    # 検証: 読み直した設定の transcription.try_engine が試しの設定のモデル（delay_sec 1.0）
    assert reloaded.transcription.engine == TRIAL_NAME
    assert (
        field_as(reloaded.transcription, "try_engine", TrialEngineSettings).delay_sec
        == TRIAL_DELAY_SEC
    )

    # 実行・検証: ポートの重なりの確認（port を api.port と同じ値にした設定は transcription.try_engine.port で断る）
    data = reloaded.model_dump(mode="json")
    data["transcription"][TRIAL_NAME]["port"] = data["api"]["port"]
    with pytest.raises(ValidationError) as caught:
        settings_model.model_validate(data)
    assert [
        (error["type"], error["loc"])
        for error in caught.value.errors()
        if error["type"] == ENGINE_PORT_OVERLAP_ERROR_TYPE
    ] == [(ENGINE_PORT_OVERLAP_ERROR_TYPE, ("transcription", TRIAL_NAME, "port"))]

    # 実行・検証: 設定画面の transcription.engine の選択肢とタブとタブの欄
    ui_deps = make_ui_deps(tmp_path, settings=reloaded)
    settings_window = SettingsWindow(ui_deps)
    try:
        combo = settings_window.findChild(QComboBox, "field_transcription.engine")
        assert combo is not None
        assert TRIAL_TITLE in [combo.itemText(index) for index in range(combo.count())]
        tabs = settings_window.findChild(QTabWidget, "engine_tabs")
        assert tabs is not None
        assert TRIAL_TITLE in [tabs.tabText(index) for index in range(tabs.count())]
        assert _find_field(settings_window, f"transcription.{TRIAL_NAME}.port") is not None
        assert _find_field(settings_window, f"transcription.{TRIAL_NAME}.delay_sec") is not None
    finally:
        settings_window.close_without_confirm()

    # 実行・検証: 起動（build_engine が試しの engine・stop と試しの EngineSpec を返却する）
    engine_deps = EngineDeps(
        settings=reloaded,
        get_settings=lambda: reloaded,
        paths=paths,
        environ={},
        worker_creationflags=0,
        on_engine_created=MagicMock(),
        get_vocabulary=MagicMock(return_value=[]),
        notify=MagicMock(),
        os_kind=OsKind.WINDOWS,
    )
    assert build_engine(engine_deps) == (TRIAL_ENGINE, TRIAL_STOP, trial)

    # 実行・検証: OS で出さない欄（Linux では試しのエンジンの欄を出さない）
    assert {
        f"transcription.{TRIAL_NAME}.port",
        f"transcription.{TRIAL_NAME}.delay_sec",
    } <= hidden_engine_setting_keys(OsKind.LINUX, engines)
