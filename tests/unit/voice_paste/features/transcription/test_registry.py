"""features/transcription/registry.py（find_engine・get_engine_settings・hidden_engine_setting_keys）の単体テスト。"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.unit.voice_paste.settings_helpers import DEFAULTS_FILE
from voice_paste.shared.errors import StartupError
from voice_paste.shared.os_kind import OsKind

if TYPE_CHECKING:
    from voice_paste.shared.settings import Settings


def _default_settings() -> Settings:
    """ENGINES の EngineChoice で組み立てた設定のモデルで、リポジトリの config/defaults.yaml を読み込んだ設定を返却する。"""
    from voice_paste.main import SETTINGS_MODEL
    from voice_paste.shared.settings import load_default_settings

    return load_default_settings(DEFAULTS_FILE, SETTINGS_MODEL)


# === find_engine ===


def test_find_engine() -> None:
    """登録した名前のエンジンを返却する（正常系）。"""
    from voice_paste.features.transcription.registry import find_engine

    # 実行
    spec = find_engine("haas")

    # 検証
    assert spec.name == "haas"
    assert spec.fallback == "local_whisper"


def test_find_engine_when_unknown() -> None:
    """登録していない名前を断る（異常系）。"""
    from voice_paste.features.transcription.registry import find_engine

    # 実行・検証
    with pytest.raises(StartupError, match="unknown"):
        find_engine("unknown")


def test_find_engine_when_fallback() -> None:
    """切り戻す先が全て登録してあり、切り戻した先からさらに切り戻さない（正常系）。"""
    from voice_paste.features.transcription.registry import ENGINES, find_engine

    # 準備
    fallbacks = [spec.fallback for spec in ENGINES if spec.fallback is not None]

    # 実行
    fallback_specs = [find_engine(name) for name in fallbacks]

    # 検証
    assert fallbacks != []
    assert [spec.fallback for spec in fallback_specs] == [None] * len(fallbacks)


# === get_engine_settings ===


def test_get_engine_settings() -> None:
    """名前のエンジンの設定を返却する（正常系）。"""
    from voice_paste.features.transcription.registry import get_engine_settings
    from voice_paste.integrations.haas.settings import HaasSettings

    # 準備
    settings = _default_settings()

    # 実行
    haas = get_engine_settings(settings, "haas", HaasSettings)

    # 検証
    assert isinstance(haas, HaasSettings)
    assert haas.port == 47824


def test_get_engine_settings_when_model_mismatch() -> None:
    """違うモデルの指定を断る（異常系）。"""
    from voice_paste.features.transcription.registry import get_engine_settings
    from voice_paste.integrations.openai.settings import OpenAISettings

    # 準備
    settings = _default_settings()

    # 実行・検証
    with pytest.raises(TypeError, match="haas"):
        get_engine_settings(settings, "haas", OpenAISettings)


# === hidden_engine_setting_keys ===


def test_hidden_engine_setting_keys_when_linux() -> None:
    """Linux では Haas の設定の全てのキーを出さない（正常系）。"""
    from voice_paste.features.transcription.registry import hidden_engine_setting_keys

    # 実行
    keys = hidden_engine_setting_keys(OsKind.LINUX)

    # 検証
    assert keys == frozenset(
        {
            "transcription.haas.distribution",
            "transcription.haas.port",
            "transcription.haas.model",
            "transcription.haas.dtype",
            "transcription.haas.device",
            "transcription.haas.alpha",
            "transcription.haas.guard",
            "transcription.haas.short_audio_limit_sec",
            "transcription.haas.chunk_sec",
            "transcription.haas.search_sec",
            "transcription.haas.window_sec",
            "transcription.haas.separator",
            "transcription.haas.batch_size",
        }
    )


def test_hidden_engine_setting_keys_when_windows() -> None:
    """Windows では全てのエンジンの欄を出す（正常系）。"""
    from voice_paste.features.transcription.registry import hidden_engine_setting_keys

    # 実行
    keys = hidden_engine_setting_keys(OsKind.WINDOWS)

    # 検証
    assert keys == frozenset()
