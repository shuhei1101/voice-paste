"""Haas の文字起こしのサーバーの結合テストの共通の部品。"""

from __future__ import annotations

import io
import wave
from dataclasses import dataclass, field
from fractions import Fraction

import av
import numpy as np
from haas_server.app import HaasEngine, TranscribeOptions

MODEL_NAME = "third-intelligence/Haas-ja-v1.0"
MODEL_DTYPE = "auto"
MODEL_DEVICE = "cuda"
FAKE_TEXT = "請求データと入金データを月末に突合します。"
SOURCE_RATE = 48000
MODEL_RATE = 16000
TOLERANCE_SAMPLES = 1600


@dataclass
class FakeModel:
    """Haas のモデルの代わり。受けた音声・Vocabulary・調整の値を記録し、決まった文字を返す。"""

    samples: list[np.ndarray] = field(default_factory=list)
    vocabularies: list[object] = field(default_factory=list)
    options: list[TranscribeOptions] = field(default_factory=list)
    alphas: list[float] = field(default_factory=list)
    longform_calls: int = 0
    errors: list[Exception] = field(default_factory=list)

    def transcribe(
        self, samples: np.ndarray, vocabulary: object | None, options: TranscribeOptions
    ) -> str:
        """音声・Vocabulary・調整の値を記録し、決まった文字を返す。errors があれば先頭を送出する。"""
        self.samples.append(samples)
        self.vocabularies.append(vocabulary)
        self.options.append(options)
        if self.errors:
            raise self.errors.pop(0)
        return FAKE_TEXT

    def transcribe_longform(
        self, samples: np.ndarray, vocabulary: object | None, options: TranscribeOptions
    ) -> str:
        """上限の長さを超える音声の起こし方。呼ばれた回数を数える。"""
        self.longform_calls += 1
        return self.transcribe(samples, vocabulary, options)

    def build_vocabulary(self, words: dict[str, list[str]], alpha: float) -> object:
        """手がかりの強さを記録し、受けた対応をそのまま返す。"""
        self.alphas.append(alpha)
        return words

    def engine(self) -> HaasEngine:
        """このモデルの関数を束ねる。"""
        return HaasEngine(
            model_name=MODEL_NAME,
            dtype=MODEL_DTYPE,
            device=MODEL_DEVICE,
            transcribe=self.transcribe,
            transcribe_longform=self.transcribe_longform,
            build_vocabulary=self.build_vocabulary,
        )


def make_wav(seconds: float) -> bytes:
    """16 bit・モノラル・48 kHz の無音の WAV のバイト列を作る。"""
    frames = np.zeros(int(SOURCE_RATE * seconds), dtype=np.int16)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(SOURCE_RATE)
        writer.writeframes(frames.tobytes())
    return buffer.getvalue()


def make_webm(seconds: float) -> bytes:
    """webm（Opus）の無音のバイト列を PyAV で作る。"""
    buffer = io.BytesIO()
    with av.open(buffer, "w", format="webm") as container:
        stream = container.add_stream("libopus", rate=SOURCE_RATE)  # pyright: ignore[reportUnknownMemberType] PyAV の add_stream の型の一部が Unknown
        samples = np.zeros((1, int(SOURCE_RATE * seconds)), dtype=np.int16)
        frame = av.AudioFrame.from_ndarray(samples, format="s16", layout="mono")
        frame.sample_rate = SOURCE_RATE
        frame.time_base = Fraction(1, SOURCE_RATE)
        container.mux(stream.encode(frame))  # pyright: ignore[reportUnknownMemberType] PyAV の mux の型の一部が Unknown
        container.mux(stream.encode(None))  # pyright: ignore[reportUnknownMemberType] PyAV の mux の型の一部が Unknown
    return buffer.getvalue()
