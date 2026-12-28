"""Haas の文字起こしのサーバーの結合テストの共通の部品。"""

from __future__ import annotations

import io
import sys
import wave
from contextlib import contextmanager
from dataclasses import dataclass, field
from fractions import Fraction
from types import ModuleType, SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import patch

import av
import numpy as np
from haas_server.main import ServerArgs, load_engine

if TYPE_CHECKING:
    from collections.abc import Generator

    from haas_server.app import HaasEngine

MODEL_NAME = "third-intelligence/Haas-ja-v1.5"
PLAIN_MODEL_NAME = "third-intelligence/Haas-ja-v1.0"
"""表記の選択とフォーカスモードを持たないモデルの名前。"""
MODEL_DTYPE = "auto"
MODEL_DEVICE = "cuda"
FAKE_SENTENCES = ("請求データと入金データを月末に突合します。", "突合の差額は翌月に調べます。")
FAKE_TEXT = "".join(FAKE_SENTENCES)
FAKE_PLAIN_TEXT = "請求データと入金データを月末にとつごうします。とつごうの差額は翌月に調べます。"
FAKE_CHAR_STEP_SEC = 0.1
SOURCE_RATE = 48000
MODEL_RATE = 16000
TOLERANCE_SAMPLES = 1600
LOG_FILE_NAME = "haas_server.log"
STDERR_FILE_NAME = "haas_server_stderr.log"
CRASH_LINE = "CUDA error: an illegal memory access was encountered"
"""異常終了する偽物のモデルが、標準エラー出力へ出す行。"""


@dataclass
class FakeDecoding:
    """モデルの復号の設定の代わり。"""

    compute_timestamps: bool = False


@dataclass
class FakeConfig:
    """モデルの設定の代わり。"""

    decoding: FakeDecoding = field(default_factory=FakeDecoding)


@dataclass(frozen=True)
class FakeHypothesis:
    """時刻つきで起こした区切り 1 つの結果の代わり。"""

    timestamp: dict[str, list[dict[str, object]]]


@dataclass
class FakeAsrModel:
    """load_model が返却する ASRModel の代わり。timestamps=True の呼び出しは、NeMo と同じく復号の設定に時刻を残す。

    表記の選択とフォーカスモードの属性（modes・has_speaker_condition）を持たない（Haas-ja-v1.0 のモデルと同じ）。
    """

    cfg: FakeConfig = field(default_factory=FakeConfig)
    timed_chunks: list[list[np.ndarray]] = field(default_factory=list)
    timestamp_errors: list[Exception] = field(default_factory=list)
    active_mode: str | None = None
    active_speaker: object | None = None
    timed_conditions: list[tuple[str | None, object | None]] = field(default_factory=list)
    """時刻つきで起こした呼び出しごとの、適用していた表記と話者の特徴量。"""

    def transcribe(
        self, chunks: list[np.ndarray], *, batch_size: int, verbose: bool, timestamps: bool
    ) -> list[FakeHypothesis]:
        """区切りごとに、FAKE_PLAIN_TEXT と FAKE_CHAR_STEP_SEC 秒ずつ進む文字ごとの時刻を返却する。"""
        self.cfg.decoding.compute_timestamps = timestamps
        self.timed_chunks.append(chunks)
        self.timed_conditions.append((self.active_mode, self.active_speaker))
        if self.timestamp_errors:
            raise self.timestamp_errors.pop(0)
        chars: list[dict[str, object]] = [
            {"char": [char], "start": index * FAKE_CHAR_STEP_SEC}
            for index, char in enumerate(FAKE_PLAIN_TEXT)
        ]
        return [FakeHypothesis(timestamp={"char": chars}) for _chunk in chunks]

    def change_decoding_strategy(self, decoding: object, *, verbose: bool) -> None:
        """復号の設定を差し替える。"""
        self.cfg.decoding = cast("FakeDecoding", decoding)


@dataclass
class FakeFeatureAsrModel(FakeAsrModel):
    """表記の選択とフォーカスモードを持つ ASRModel の代わり（Haas-ja-v1.5 のモデルと同じ）。"""

    modes: tuple[str, ...] = ("verbatim", "intended")
    has_speaker_condition: bool = True


def _require_feature(model: FakeAsrModel) -> None:
    """表記の選択とフォーカスモードを持たないモデルなら、haas_asr と同じく ValueError を送出する。"""
    if not isinstance(model, FakeFeatureAsrModel):
        msg = "モデルが表記の選択とフォーカスモードを持たない"
        raise ValueError(msg)


@contextmanager
def _use_mode(model: FakeAsrModel, mode: str | None) -> Generator[None]:
    """囲んだ中のモデルの呼び出しに表記を適用し、抜けると元に戻す（haas_asr.modes の use_mode の代わり）。"""
    if mode is not None:
        _require_feature(model)
    before = model.active_mode
    model.active_mode = mode
    try:
        yield
    finally:
        model.active_mode = before


@contextmanager
def _use_speaker(model: FakeAsrModel, voiceprint: object | None) -> Generator[None]:
    """囲んだ中のモデルの呼び出しに話者を適用し、抜けると元に戻す（haas_asr.speaker の use_speaker の代わり）。"""
    if voiceprint is not None:
        _require_feature(model)
    before = model.active_speaker
    model.active_speaker = voiceprint
    try:
        yield
    finally:
        model.active_speaker = before


@dataclass
class FakeModel:
    """haas_asr のモジュールの代わり。受けた音声・Vocabulary・引数を記録し、区切りごとに FAKE_TEXT を返却する。"""

    asr: FakeAsrModel = field(default_factory=FakeFeatureAsrModel)
    samples: list[np.ndarray] = field(default_factory=list)
    vocabularies: list[object] = field(default_factory=list)
    transcribe_kwargs: list[dict[str, object]] = field(default_factory=list)
    conditions: list[tuple[str | None, object | None]] = field(default_factory=list)
    """Vocabulary で起こした呼び出しごとの、表記と話者の特徴量。"""
    speaker_samples: list[np.ndarray] = field(default_factory=list)
    """話者の特徴量を求めた音声。"""
    split_kwargs: list[dict[str, float]] = field(default_factory=list)
    alphas: list[float] = field(default_factory=list)
    errors: list[Exception] = field(default_factory=list)

    def Vocabulary(self, words: dict[str, list[str]], *, alpha: float) -> object:  # noqa: N802 haas_asr の名前に合わせる
        """手がかりの強さを記録し、受けた対応をそのまま返却する。"""
        self.alphas.append(alpha)
        return words

    def load_model(self, name: str, *, device: str, dtype: object) -> FakeAsrModel:
        """ASRModel の代わりを返却する。"""
        return self.asr

    def split_at_quiet_points(
        self,
        samples: np.ndarray,
        *,
        chunk_seconds: float,
        search_seconds: float,
        window_seconds: float,
    ) -> list[tuple[int, int]]:
        """引数を記録し、chunk_seconds ごとに隙間なく区切る。"""
        self.split_kwargs.append(
            {
                "chunk_seconds": chunk_seconds,
                "search_seconds": search_seconds,
                "window_seconds": window_seconds,
            }
        )
        size = int(chunk_seconds * MODEL_RATE)
        return [(start, min(start + size, len(samples))) for start in range(0, len(samples), size)]

    def transcribe(
        self,
        model: FakeAsrModel,
        samples: list[np.ndarray],
        *,
        batch_size: int,
        vocabulary: object | None,
        guard: bool,
        mode: str | None,
        speaker: object | None,
    ) -> list[str]:
        """区切りごとの音声と引数を記録し、区切りごとに FAKE_TEXT を返却する。時刻の設定が残っていれば、NeMo と同じく失敗する。"""
        self.samples.extend(samples)
        self.vocabularies.append(vocabulary)
        self.transcribe_kwargs.append({"batch_size": batch_size, "guard": guard})
        self.conditions.append((mode, speaker))
        if mode is not None or speaker is not None:
            _require_feature(model)
        if model.cfg.decoding.compute_timestamps:
            msg = "時刻の設定が残ったまま Vocabulary で起こした"
            raise RuntimeError(msg)
        if self.errors:
            raise self.errors.pop(0)
        return [FAKE_TEXT for _chunk in samples]

    def embed_speaker(self, model: FakeAsrModel, samples: np.ndarray) -> object:
        """登録音声を記録し、求めた順の番号を持つ話者の特徴量を返却する。"""
        _require_feature(model)
        self.speaker_samples.append(samples)
        return f"speaker-{len(self.speaker_samples)}"

    def engine(self, model_name: str = MODEL_NAME) -> HaasEngine:
        """haas_asr と torch をこの偽物にして、サーバーの load_engine で HaasEngine を作る。"""
        args = ServerArgs(port=0, model=model_name, dtype="auto", device=MODEL_DEVICE)
        modules = {
            "haas_asr": self,
            "haas_asr.modes": SimpleNamespace(use_mode=_use_mode),
            "haas_asr.speaker": SimpleNamespace(use_speaker=_use_speaker),
            "torch": ModuleType("torch"),
        }
        # 本物の gc.freeze は pytest のプロセスにある全てのオブジェクトを回収対象から除外し、以後のテストに残る
        with patch.dict(sys.modules, modules), patch("gc.freeze"):
            return load_engine(args)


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
