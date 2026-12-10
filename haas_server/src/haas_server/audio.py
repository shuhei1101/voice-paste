"""受けた音声のバイト列を、モデルへ渡す 16 kHz モノラルの配列にする。"""

from __future__ import annotations

import io
from typing import cast

import av
import av.error
import numpy as np
import numpy.typing as npt

SAMPLE_RATE: int = 16000
"""モデルのサンプリングレート。"""


class AudioDecodeError(Exception):
    """受けた音声を復号できない。"""


def decode_audio(data: bytes) -> npt.NDArray[np.float32]:
    """受けた音声（WAV・webm・ogg・mp4 など）を PyAV で復号し、16 kHz モノラルの float32 の 1 次元配列にする。"""
    resampler = av.AudioResampler(format="flt", layout="mono", rate=SAMPLE_RATE)
    chunks: list[npt.NDArray[np.float32]] = []
    try:
        with av.open(io.BytesIO(data), mode="r") as container:
            # 音声のストリームが無ければ起こせない
            if not container.streams.audio:
                msg = "音声のストリームが無い"
                raise AudioDecodeError(msg)
            for frame in container.decode(audio=0):
                chunks.extend(_to_samples(part) for part in resampler.resample(frame))
            chunks.extend(_to_samples(part) for part in resampler.resample(None))
    except av.error.FFmpegError as error:
        msg = f"音声を読めない（{error}）"
        raise AudioDecodeError(msg) from error
    # numpy の concatenate の型は一部が Unknown のため、確保した配列へ順に詰める
    samples = np.empty(sum(len(chunk) for chunk in chunks), dtype=np.float32)
    offset = 0
    for chunk in chunks:
        samples[offset : offset + len(chunk)] = chunk
        offset += len(chunk)
    return samples


def _to_samples(frame: av.AudioFrame) -> npt.NDArray[np.float32]:
    """モノラルのフレームを 1 次元の配列にする。"""
    # resampler が format="flt" にしたフレームのため、要素は float32
    return cast("npt.NDArray[np.float32]", frame.to_ndarray()[0])
