"""integrations/whisper/settings.py（LocalWhisperSettings）の単体テスト。"""

from __future__ import annotations


def test_local_whisper_stop_wait_sec() -> None:
    """停止にかかる待ちを返却する（正常系）。"""
    from voice_paste.integrations.whisper.settings import LocalWhisperSettings

    # 準備
    settings = LocalWhisperSettings.model_validate({"timeouts": {"stop_sec": 10}})

    # 実行
    stop_wait_sec = settings.stop_wait_sec()

    # 検証
    assert stop_wait_sec == 20
