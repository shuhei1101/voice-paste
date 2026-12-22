"""integrations/haas/focus_audio.py（read_focus_audio）の単体テスト。

本物の PyAV で、テストの中で書き込んだ WAV を読み込む。
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pytest

from tests.support.audio import write_silent_wav

if TYPE_CHECKING:
    from pathlib import Path


def test_read_focus_audio(tmp_path: Path) -> None:
    """使用できる登録音声の中身を返却する（正常系）。"""
    from voice_paste.integrations.haas.focus_audio import read_focus_audio

    # 準備
    audio_path = write_silent_wav(tmp_path / "me.wav", 1.0, sample_rate=48000)

    # 実行
    data = read_focus_audio(str(audio_path))

    # 検証
    assert data == audio_path.read_bytes()


def test_read_focus_audio_when_relative() -> None:
    """絶対パスでない（異常系）。"""
    from voice_paste.integrations.haas.focus_audio import FocusAudioError, read_focus_audio

    # 実行・検証
    message = "ファイルの場所を、ドライブの名前から始まるパスで入れてください。"
    with pytest.raises(FocusAudioError, match=rf"\A{re.escape(message)}\Z"):
        read_focus_audio("voice/me.wav")


def test_read_focus_audio_when_missing(tmp_path: Path) -> None:
    """ファイルが無い（異常系）。"""
    from voice_paste.integrations.haas.focus_audio import FocusAudioError, read_focus_audio

    # 実行・検証
    message = "ファイルが見つかりません。パスを確認してください。"
    with pytest.raises(FocusAudioError, match=rf"\A{re.escape(message)}\Z"):
        read_focus_audio(str(tmp_path / "missing.wav"))


def test_read_focus_audio_when_not_audio(tmp_path: Path) -> None:
    """音声として読み込めない（異常系）。"""
    from voice_paste.integrations.haas.focus_audio import FocusAudioError, read_focus_audio

    # 準備
    text_path = tmp_path / "not_audio.wav"
    text_path.write_text("音声ではない", encoding="utf-8")

    # 実行・検証
    message = "音声として読み込めませんでした。別の音声ファイルを入れてください。"
    with pytest.raises(FocusAudioError, match=rf"\A{re.escape(message)}\Z"):
        read_focus_audio(str(text_path))


def test_read_focus_audio_when_too_short(tmp_path: Path) -> None:
    """短い（異常系）。"""
    from voice_paste.integrations.haas.focus_audio import FocusAudioError, read_focus_audio

    # 準備
    audio_path = write_silent_wav(tmp_path / "short.wav", 0.3)

    # 実行・検証
    message = "0.5〜60 秒の音声ファイルを入れてください。"
    with pytest.raises(FocusAudioError, match=rf"\A{re.escape(message)}\Z"):
        read_focus_audio(str(audio_path))


def test_read_focus_audio_when_too_long(tmp_path: Path) -> None:
    """長い（異常系）。"""
    from voice_paste.integrations.haas.focus_audio import FocusAudioError, read_focus_audio

    # 準備
    audio_path = write_silent_wav(tmp_path / "long.wav", 61.0)

    # 実行・検証
    message = "0.5〜60 秒の音声ファイルを入れてください。"
    with pytest.raises(FocusAudioError, match=rf"\A{re.escape(message)}\Z"):
        read_focus_audio(str(audio_path))
