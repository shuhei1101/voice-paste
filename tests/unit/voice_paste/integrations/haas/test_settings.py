"""integrations/haas/settings.py（HaasSettings の確認と list_file_errors）の単体テスト。"""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest

from tests.support.audio import write_silent_wav

if TYPE_CHECKING:
    from pathlib import Path


def test_settings_when_haas_model_empty() -> None:
    """Haas のモデルが空白だけなら断る（異常系）。"""
    from pydantic import ValidationError

    from voice_paste.integrations.haas.settings import HaasSettings

    # 実行・検証
    with pytest.raises(ValidationError) as exc_info:
        HaasSettings.model_validate({"model": "  "})
    error = exc_info.value.errors()[0]
    assert error["type"] == "haas_model_empty"
    assert error["loc"] == ("model",)
    assert error["msg"] == "モデルの名前かパスを入れてください。"


def test_settings_when_haas_device_invalid() -> None:
    """Haas の装置の形式が違えば断る（異常系）。"""
    from pydantic import ValidationError

    from voice_paste.integrations.haas.settings import HaasSettings

    # 実行・検証
    with pytest.raises(ValidationError) as exc_info:
        HaasSettings.model_validate({"device": "gpu"})
    error = exc_info.value.errors()[0]
    assert error["type"] == "haas_device_form"
    assert error["loc"] == ("device",)


def test_settings_when_haas_device_numbered() -> None:
    """番号つきの cuda は通る（正常系）。"""
    from voice_paste.integrations.haas.settings import HaasSettings

    # 実行
    settings = HaasSettings.model_validate({"device": "cuda:1"})

    # 検証
    assert settings.device == "cuda:1"


def test_settings_when_haas_separator_too_long() -> None:
    """Haas の区切りをつなぐ文字が 16 文字を超えれば断る（異常系）。"""
    from pydantic import ValidationError

    from voice_paste.integrations.haas.settings import HaasSettings

    # 実行・検証
    with pytest.raises(ValidationError) as exc_info:
        HaasSettings.model_validate({"separator": "あ" * 17})
    error = exc_info.value.errors()[0]
    assert error["type"] == "haas_separator_too_long"
    assert error["loc"] == ("separator",)
    assert error["msg"] == "16 文字以内で入れてください。"


def test_settings_when_haas_out_of_range() -> None:
    """Haas の数値が範囲の外なら断る（異常系）。"""
    from pydantic import ValidationError

    from voice_paste.integrations.haas.settings import HaasSettings

    # 実行・検証
    with pytest.raises(ValidationError) as exc_info:
        HaasSettings.model_validate({"chunk_sec": 0.5})
    error = exc_info.value.errors()[0]
    assert error["loc"] == ("chunk_sec",)


def test_haas_settings_defaults() -> None:
    """項目を省いても既定値で補う（正常系）。"""
    from voice_paste.integrations.haas.settings import HaasSettings

    # 実行
    settings = HaasSettings.model_validate({})

    # 検証
    assert settings.port == 47824
    assert settings.model == "third-intelligence/Haas-ja-v1.5"
    assert settings.mode == "verbatim"
    assert settings.focus_audio == ""
    assert settings.separator == ""


def test_settings_when_haas_focus_audio_quoted() -> None:
    """登録音声のパスの引用符と空白を除く（正常系）。"""
    from voice_paste.integrations.haas.settings import HaasSettings

    # 実行
    settings = HaasSettings.model_validate({"focus_audio": ' "C:\\voice\\me.wav" '})

    # 検証
    assert settings.focus_audio == r"C:\voice\me.wav"


def test_settings_when_haas_focus_audio_missing(tmp_path: Path) -> None:
    """登録音声のファイルが無くても設定を読み込める（正常系）。"""
    from voice_paste.integrations.haas.settings import HaasSettings

    # 準備
    missing = str(tmp_path / "missing.wav")

    # 実行
    settings = HaasSettings.model_validate({"focus_audio": missing})

    # 検証
    assert settings.focus_audio == missing


# === list_file_errors ===


def test_list_file_errors_when_usable(tmp_path: Path) -> None:
    """変えた登録音声を使用できる（正常系）。"""
    from voice_paste.integrations.haas.settings import HaasSettings

    # 準備
    focus_audio = write_silent_wav(tmp_path / "me.wav", 1.0)
    settings = HaasSettings.model_validate({"focus_audio": str(focus_audio)})

    # 実行
    errors = settings.list_file_errors(HaasSettings.model_validate({}))

    # 検証
    assert errors == []


def test_list_file_errors_when_missing(tmp_path: Path) -> None:
    """変えた登録音声のファイルが無い（異常系）。"""
    from voice_paste.integrations.haas.settings import HaasSettings

    # 準備
    settings = HaasSettings.model_validate({"focus_audio": str(tmp_path / "missing.wav")})

    # 実行
    errors = settings.list_file_errors(HaasSettings.model_validate({}))

    # 検証
    assert errors == [("focus_audio", "ファイルが見つかりません。パスを確認してください。")]


def test_list_file_errors_when_unchanged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """変えていない登録音声は確認しない（正常系）。"""
    import voice_paste.integrations.haas.settings as module

    # 準備
    read_focus_audio = MagicMock()
    monkeypatch.setattr(module, "read_focus_audio", read_focus_audio)
    settings = module.HaasSettings.model_validate({"focus_audio": str(tmp_path / "missing.wav")})

    # 実行
    errors = settings.list_file_errors(settings)

    # 検証
    assert errors == []
    read_focus_audio.assert_not_called()


def test_haas_stop_wait_sec() -> None:
    """停止にかかる待ちを返却する（正常系）。"""
    from voice_paste.integrations.haas.settings import HaasSettings

    # 準備
    settings = HaasSettings.model_validate({"timeouts": {"connect_sec": 60}})

    # 実行
    stop_wait_sec = settings.stop_wait_sec()

    # 検証
    assert stop_wait_sec == 120
