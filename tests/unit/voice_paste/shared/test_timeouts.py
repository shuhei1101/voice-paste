"""shared/timeouts.py（get_timeout・list_short_timeouts・timeout_setting_keys）の単体テスト。"""

from __future__ import annotations

from typing import TYPE_CHECKING, override

from pydantic import BaseModel, Field

from tests.unit.voice_paste.settings_helpers import make_test_document

if TYPE_CHECKING:
    from tests.unit.voice_paste.settings_helpers import MakeSettings
    from voice_paste.shared.settings import Settings

ENGINE_STOP_WAIT_SEC = 1000.0


class _TrialTimeouts(BaseModel):
    """試しのエンジンのタイムアウトのまとまり。"""

    stop_sec: float = ENGINE_STOP_WAIT_SEC


def _trial_model() -> type[Settings]:
    """停止に ENGINE_STOP_WAIT_SEC かかる試しのエンジン trial だけを登録した設定のモデルを作る。"""
    from voice_paste.features.outputs.registry import OUTPUTS, PRESET_KINDS
    from voice_paste.shared.settings import EngineChoice, EngineSettingsBase, build_settings_model

    class TrialEngineSettings(EngineSettingsBase):
        """タイムアウトのまとまりを持つ試しのエンジンの設定。"""

        timeouts: _TrialTimeouts = Field(default_factory=_TrialTimeouts)

        @override
        def stop_wait_sec(self) -> float:
            """停止にかかる待ちを返却する。"""
            return self.timeouts.stop_sec

    return build_settings_model(
        [spec.settings_model for spec in OUTPUTS if spec.settings_model is not None],
        preset_models=[spec.settings_model for spec in PRESET_KINDS],
        preset_option_models={
            spec.kind: spec.options_model for spec in PRESET_KINDS if spec.options_model is not None
        },
        engines=[EngineChoice("trial", "試し", TrialEngineSettings)],
    )


# === get_timeout ===


def test_get_timeout(make_settings: MakeSettings) -> None:
    """値とキーの組を返却する（正常系）。"""
    from voice_paste.shared.timeouts import get_timeout

    # 準備
    settings = make_settings({"api": {"timeouts": {"callback_sec": 30}}})

    # 実行
    limit = get_timeout(settings, "api.timeouts.callback_sec")

    # 検証
    assert limit.sec == 30
    assert limit.key == "api.timeouts.callback_sec"
    assert str(limit) == "30 秒（設定 api.timeouts.callback_sec）"


def test_get_timeout_when_all_keys(
    default_settings: Settings, settings_model: type[Settings]
) -> None:
    """設定の全てのタイムアウトのキーを取得できる（正常系）。"""
    from functools import reduce

    from voice_paste.shared.timeouts import get_timeout, timeout_setting_keys

    # 準備: まとまりのキーを、その中の項目のキーに展開する
    keys = [
        f"{group_key}.{field_name}"
        for group_key in timeout_setting_keys(settings_model)
        for field_name in type(reduce(getattr, group_key.split("."), default_settings)).model_fields
    ]

    # 実行
    limits = [get_timeout(default_settings, key) for key in keys]

    # 検証
    assert len(limits) == 29
    assert all(limit.sec > 0 for limit in limits)


# === list_short_timeouts ===


def test_list_short_timeouts(default_settings: Settings) -> None:
    """内側の待ちより短いキーを返却する（正常系）。"""
    from voice_paste.shared.timeouts import list_short_timeouts

    # 準備: 検証を通さずに、内側より短い上限を持つ設定を作る
    timeouts = default_settings.api.timeouts.model_copy(update={"stop_sec": 2, "stop_grace_sec": 3})
    api = default_settings.api.model_copy(update={"timeouts": timeouts})
    settings = default_settings.model_copy(update={"api": api})

    # 実行
    short_timeouts = list_short_timeouts(settings)

    # 検証
    assert short_timeouts == [("api.timeouts.stop_sec", 3)]


def test_list_short_timeouts_when_engine_longer() -> None:
    """エンジンの停止の待ちより短い値も返却する。エンジンを追加しても、この関数を変えない（正常系）。"""
    from voice_paste.shared.timeouts import list_short_timeouts

    # 準備: 検証に通る長さで設定を作ってから、検証を通さずに既定の長さへ戻す
    document = make_test_document({"service": {"timeouts": {"previous_exit_sec": 2000}}})
    document["transcription"] = {"engine": "trial"}
    valid = _trial_model().model_validate(document)
    timeouts = valid.service.timeouts.model_copy(update={"previous_exit_sec": 30})
    settings = valid.model_copy(
        update={"service": valid.service.model_copy(update={"timeouts": timeouts})}
    )

    # 実行
    short_timeouts = list_short_timeouts(settings)

    # 検証
    assert short_timeouts == [("service.timeouts.previous_exit_sec", 1000)]


def test_list_short_timeouts_when_default(default_settings: Settings) -> None:
    """既定の設定では該当しない（正常系）。"""
    from voice_paste.shared.timeouts import list_short_timeouts

    # 実行
    short_timeouts = list_short_timeouts(default_settings)

    # 検証
    assert short_timeouts == []


# === timeout_setting_keys ===


def test_timeout_setting_keys(settings_model: type[Settings]) -> None:
    """全てのまとまりのキーを返却する（正常系）。"""
    from voice_paste.shared.timeouts import timeout_setting_keys

    # 実行
    keys = timeout_setting_keys(settings_model)

    # 検証
    assert keys == {
        "transcription.local_whisper.timeouts",
        "transcription.openai.timeouts",
        "transcription.haas.timeouts",
        "recording.timeouts",
        "hotkeys.timeouts",
        "keyboard.timeouts",
        "api.timeouts",
        "api.web.timeouts",
        "diarization.timeouts",
        "service.timeouts",
    }


def test_timeout_setting_keys_when_engine_added() -> None:
    """追加したエンジンのまとまりも返却する（正常系）。"""
    from voice_paste.shared.timeouts import timeout_setting_keys

    # 実行
    keys = timeout_setting_keys(_trial_model())

    # 検証
    assert "transcription.trial.timeouts" in keys
