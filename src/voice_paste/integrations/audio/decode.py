"""音声を PyAV で開き、16 kHz・モノラルの float32 の配列にする。"""

from __future__ import annotations

from typing import TYPE_CHECKING

import av
import numpy as np
from av.error import FFmpegError

from voice_paste.shared.errors import AudioUnreadableError

if TYPE_CHECKING:
    from pathlib import Path

TARGET_SAMPLE_RATE: int = 16000
"""読み込んだ音を合わせるサンプルレート（Hz）。Silero VAD と話者分離のモデルが受ける値。"""


def load_mono_16k(audio_path: Path) -> np.ndarray:
    """音声のファイルを開いて、最初の音声のストリームを 16 kHz・モノラルの float32 の 1 次元の配列にする。"""
    try:
        with av.open(str(audio_path), mode="r") as container:
            # 音声のストリームが無ければ読めない音声として断る
            if not container.streams.audio:
                msg = f"音声のストリームが無い: {audio_path.name}"
                raise AudioUnreadableError(msg)
            stream = container.streams.audio[0]

            # 1. 16 kHz・モノラル・float32（planar）へ合わせながらデコードする
            resampler = av.AudioResampler(format="fltp", layout="mono", rate=TARGET_SAMPLE_RATE)
            chunks = [
                resampled.to_ndarray()[0]
                for frame in container.decode(stream)
                for resampled in resampler.resample(frame)
            ]
            # 最後に残ったサンプルを出す
            chunks.extend(resampled.to_ndarray()[0] for resampled in resampler.resample(None))
    except FFmpegError as error:
        msg = f"音声を開けない: {audio_path.name}（{error}）"
        raise AudioUnreadableError(msg) from error

    # 2. フレームをつないで 1 次元の float32 にする
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32, copy=False)
