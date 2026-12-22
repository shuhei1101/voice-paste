"""テストで使用する音声のファイルを作る補助。"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
from scipy.io import wavfile

if TYPE_CHECKING:
    from pathlib import Path

SAMPLE_RATE = 16000
"""作る WAV のサンプルレート（Hz）。"""


def write_silent_wav(path: Path, seconds: float, *, sample_rate: int = SAMPLE_RATE) -> Path:
    """seconds 秒の無音のモノラル・16 bit の WAV を書き込み、そのパスを返却する。"""
    wavfile.write(path, sample_rate, np.zeros(round(seconds * sample_rate), dtype=np.int16))
    return path
