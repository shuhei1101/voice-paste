"""integrations/haas/settings.py（HaasSettings の確認）の単体テスト。"""

from __future__ import annotations

import pytest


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
    assert settings.model == "third-intelligence/Haas-ja-v1.0"
    assert settings.separator == ""
