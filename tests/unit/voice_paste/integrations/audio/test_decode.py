"""integrations/audio/decode.py（load_mono_16k）の単体テスト。

本物の PyAV で、テストの中で書き出した WAV を読み込む。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pytest
from scipy.io import wavfile

from tests.support.audio import write_silent_wav

if TYPE_CHECKING:
    from pathlib import Path


def test_load_mono_16k(tmp_path: Path) -> None:
    """48 kHz・ステレオを 16 kHz・モノラルにする（正常系）。"""
    from voice_paste.integrations.audio.decode import load_mono_16k

    # 準備
    audio_path = tmp_path / "stereo_48k.wav"
    tone = (np.sin(np.linspace(0.0, 440.0 * 2 * np.pi, 48000)) * 8000).astype(np.int16)
    wavfile.write(audio_path, 48000, np.stack([tone, tone], axis=1))

    # 実行
    samples = load_mono_16k(audio_path)

    # 検証
    assert samples.dtype == np.float32
    assert samples.ndim == 1
    assert abs(samples.size - 16000) <= 1


def test_load_mono_16k_when_unreadable(tmp_path: Path) -> None:
    """音声でないファイルは AudioUnreadableError（異常系）。"""
    from voice_paste.integrations.audio.decode import load_mono_16k
    from voice_paste.shared.errors import AudioUnreadableError

    # 準備
    audio_path = tmp_path / "not_audio.wav"
    audio_path.write_text("音声ではない", encoding="utf-8")

    # 実行・検証
    with pytest.raises(AudioUnreadableError):
        load_mono_16k(audio_path)


def test_load_mono_16k_when_max_sec(tmp_path: Path) -> None:
    """長い音声の復号を打ち切る（正常系）。"""
    from voice_paste.integrations.audio.decode import load_mono_16k

    # 準備
    audio_path = write_silent_wav(tmp_path / "long.wav", 10.0)

    # 実行
    samples = load_mono_16k(audio_path, max_sec=1.0)

    # 検証
    assert 16000 < samples.size < 32000
