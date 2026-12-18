"""音声を文字に起こす API・準備の確認・停止の API と、Host・Origin の守りを持つ FastAPI の app。"""

from __future__ import annotations

import json
import logging
import math
import threading
import time
from dataclasses import dataclass
from http import HTTPStatus
from typing import TYPE_CHECKING, Annotated, Literal, Protocol, TypeAlias, cast

from fastapi import BackgroundTasks, FastAPI, Form, Request, Response, UploadFile
from fastapi.responses import JSONResponse

from haas_server.audio import SAMPLE_RATE, AudioDecodeError, decode_audio
from haas_server.sentences import CharTimes, Sentence, list_sentences

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping

    import numpy as np

logger = logging.getLogger(__name__)

DtypeName: TypeAlias = Literal["auto", "bfloat16", "float16", "float32"]
"""起動の引数で受ける計算の精度。auto は haas_asr に選ばせ、ほかは同じ名前の torch の型にする。"""

TUNING_FLOAT_RANGES: dict[str, tuple[float, float]] = {
    "short_audio_limit_sec": (1.0, 60.0),
    "alpha": (0.0, 10.0),
    "chunk_sec": (1.0, 60.0),
    "search_sec": (0.0, 10.0),
    "window_sec": (0.01, 1.0),
}
"""小数の調整の値ごとの下限と上限（両端を含む）。chunk_sec は 0 だと区切りが進まず、window_sec は 16 kHz で 1 サンプル以上の窓にする。"""

BATCH_SIZE_RANGE: tuple[int, int] = (1, 256)
"""batch_size の下限と上限（両端を含む）。"""

SEPARATOR_MAX_LENGTH: int = 16
"""separator の文字数の上限。"""

GUARD_VALUES: dict[str, bool] = {"true": True, "false": False}
"""guard として受ける文字列。"""

PROBLEM_MEDIA_TYPE: str = "application/problem+json"
"""RFC 9457 のエラー応答の Content-Type。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class TranscribeOptions:
    """POST /transcriptions の調整の値を検証した後の値。既定値はインターフェース定義の default と同じ。"""

    short_audio_limit_sec: float = 30.0
    batch_size: int = 64
    alpha: float = 2.0
    guard: bool = True
    chunk_sec: float = 30.0
    search_sec: float = 2.0
    window_sec: float = 0.1
    separator: str = ""


class TranscribeChunksFn(Protocol):
    """区切りごとの音声を Vocabulary・guard でまとめて起こす関数（haas_asr の transcribe）。"""

    def __call__(
        self, chunks: list[np.ndarray], vocabulary: object | None, options: TranscribeOptions
    ) -> list[str]:
        """区切りごとの音声と Vocabulary（無ければ None）と調整の値を受け、区切りごとの文字を同じ順で返却する。"""
        ...


class SplitAudioFn(Protocol):
    """音声を静かな箇所で、隙間なく区切る関数（haas_asr の split_at_quiet_points）。"""

    def __call__(self, samples: np.ndarray, options: TranscribeOptions) -> list[tuple[int, int]]:
        """音声と調整の値（chunk_sec・search_sec・window_sec）を受け、区切りごとの始まりと終わりのサンプルの位置を返却する。"""
        ...


class TimeChunksFn(Protocol):
    """区切りごとの音声を Vocabulary 無しで起こし、文字と文字ごとの始まりの時刻を返却する関数。"""

    def __call__(self, chunks: list[np.ndarray], options: TranscribeOptions) -> list[CharTimes]:
        """区切りごとの音声と調整の値（batch_size）を受け、区切りごとの文字と時刻を同じ順で返却する。"""
        ...


class BuildVocabularyFn(Protocol):
    """表記 → 読みの一覧の対応と手がかりの強さから Vocabulary を作る関数（haas_asr.Vocabulary）。"""

    def __call__(self, words: dict[str, list[str]], alpha: float) -> object:
        """読みが無い語は空の一覧で受ける（Vocabulary は haas_asr の型で、transcribe へそのまま渡す）。"""
        ...


class VocabularyFormatError(Exception):
    """手がかりの形が合わない。"""


class TuningValueError(Exception):
    """要求の調整の値が範囲の外か型が合わない。"""

    def __init__(self, field: str, reason: str) -> None:
        """合わない項目の名前と理由を受ける。"""
        super().__init__(f"{field}: {reason}")
        self.field = field


@dataclass(frozen=True, slots=True, kw_only=True)
class HaasEngine:
    """create_app に渡す、モデルの関数と、起動の引数で受けたモデル・計算の精度・装置。"""

    model_name: str
    dtype: DtypeName
    device: str
    split_audio: SplitAudioFn
    """上限の長さを超える音声を静かな箇所で区切る。"""
    transcribe_chunks: TranscribeChunksFn
    """区切りごとの音声を Vocabulary・guard で起こす。"""
    build_vocabulary: BuildVocabularyFn
    time_chunks: TimeChunksFn
    """区切りごとの音声の文字ごとの時刻を求める。"""


def problem_response(status: HTTPStatus, detail: str) -> JSONResponse:
    """RFC 9457 の problem+json の応答を作る。"""
    return JSONResponse(
        status_code=status,
        media_type=PROBLEM_MEDIA_TYPE,
        content={
            "type": "about:blank",
            "title": status.phrase,
            "status": status.value,
            "detail": detail,
        },
    )


def parse_vocabulary(raw: str | None) -> dict[str, list[str]]:
    """multipart の vocabulary（JSON の配列の文字列）を、表記 → 読みの一覧にする。形が合わなければ VocabularyFormatError。"""
    if raw is None:
        return {}
    try:
        items = json.loads(raw)
    except ValueError as error:
        msg = "手がかりが JSON ではない"
        raise VocabularyFormatError(msg) from error
    if not isinstance(items, list):
        msg = "手がかりが配列ではない"
        raise VocabularyFormatError(msg)
    words: dict[str, list[str]] = {}
    for item in cast("list[object]", items):
        entry = cast("dict[str, object]", item) if isinstance(item, dict) else {}
        written = entry.get("written")
        if not isinstance(written, str) or not written:
            msg = "手がかりの written が空か文字列ではない"
            raise VocabularyFormatError(msg)
        reading = entry.get("reading")
        readings = words.setdefault(written, [])
        if isinstance(reading, str) and reading and reading not in readings:
            readings.append(reading)
    return words


def _parse_float(field: str, raw: str) -> float:
    """小数の項目を読み、範囲の中かを確かめる。外れれば TuningValueError。"""
    try:
        value = float(raw)
    except ValueError as error:
        raise TuningValueError(field, "数値ではない") from error
    low, high = TUNING_FLOAT_RANGES[field]
    if not math.isfinite(value) or not low <= value <= high:
        raise TuningValueError(field, f"{low} 以上 {high} 以下ではない")
    return value


def _read_float(fields: Mapping[str, str | None], field: str, default: float) -> float:
    """小数の項目を読む。無ければ既定値。"""
    raw = fields.get(field)
    return default if raw is None else _parse_float(field, raw)


def _read_batch_size(fields: Mapping[str, str | None], default: int) -> int:
    """batch_size を読み、範囲の中かを確かめる。無ければ既定値。"""
    field = "batch_size"
    raw = fields.get(field)
    if raw is None:
        return default
    try:
        batch_size = int(raw)
    except ValueError as error:
        raise TuningValueError(field, "整数ではない") from error
    low, high = BATCH_SIZE_RANGE
    if not low <= batch_size <= high:
        raise TuningValueError(field, f"{low} 以上 {high} 以下ではない")
    return batch_size


def _read_guard(fields: Mapping[str, str | None], default: bool) -> bool:
    """guard を読む。無ければ既定値。"""
    field = "guard"
    raw = fields.get(field)
    if raw is None:
        return default
    if raw not in GUARD_VALUES:
        raise TuningValueError(field, "true でも false でもない")
    return GUARD_VALUES[raw]


def _read_separator(fields: Mapping[str, str | None], default: str) -> str:
    """separator を読み、文字数の上限を確かめる。無ければ既定値。"""
    field = "separator"
    separator = fields.get(field)
    if separator is None:
        return default
    if len(separator) > SEPARATOR_MAX_LENGTH:
        raise TuningValueError(field, f"{SEPARATOR_MAX_LENGTH} 文字を超える")
    return separator


def parse_tuning(fields: Mapping[str, str | None]) -> TranscribeOptions:
    """multipart の項目の文字列から調整の値を読み、範囲を確かめて TranscribeOptions にする。無い項目は既定値。"""
    defaults = TranscribeOptions()
    # 小数の項目を先に、batch_size・guard・separator の順に確かめる
    short_audio_limit_sec = _read_float(
        fields, "short_audio_limit_sec", defaults.short_audio_limit_sec
    )
    alpha = _read_float(fields, "alpha", defaults.alpha)
    chunk_sec = _read_float(fields, "chunk_sec", defaults.chunk_sec)
    search_sec = _read_float(fields, "search_sec", defaults.search_sec)
    window_sec = _read_float(fields, "window_sec", defaults.window_sec)
    return TranscribeOptions(
        short_audio_limit_sec=short_audio_limit_sec,
        batch_size=_read_batch_size(fields, defaults.batch_size),
        alpha=alpha,
        guard=_read_guard(fields, defaults.guard),
        chunk_sec=chunk_sec,
        search_sec=search_sec,
        window_sec=window_sec,
        separator=_read_separator(fields, defaults.separator),
    )


def _transcribe_with_sentences(
    engine: HaasEngine,
    samples: np.ndarray,
    words: dict[str, list[str]],
    options: TranscribeOptions,
) -> tuple[str, list[Sentence]]:
    """音声を区切って Vocabulary で起こし、区切りの文字をつないだ text と、区切りの始まりを加算した文の並びを返却する。"""
    # 1. 上限の長さ以下なら音声全体を 1 つの区切りに、超えるなら静かな箇所で区切る
    if len(samples) / SAMPLE_RATE <= options.short_audio_limit_sec:
        bounds = [(0, len(samples))]
    else:
        bounds = engine.split_audio(samples, options)
    chunks = [samples[start:end] for start, end in bounds]

    # 2. 区切りを Vocabulary で起こす（単語があるときだけ Vocabulary を作る）
    built = engine.build_vocabulary(words, options.alpha) if words else None
    texts = engine.transcribe_chunks(chunks, built, options)

    # 3. 同じ区切りを Vocabulary 無しで、文字ごとの時刻つきで起こす
    times = engine.time_chunks(chunks, options)

    # 4. 区切りの文字をつなぎ、区切りごとに文に区切って始まりを加算する
    sentences = [
        sentence
        for (start, _end), chunk_text, chunk_times in zip(bounds, texts, times, strict=True)
        for sentence in list_sentences(chunk_text, chunk_times, start / SAMPLE_RATE)
    ]
    return options.separator.join(texts), sentences


def create_app(engine: HaasEngine, *, port: int, request_shutdown: Callable[[], None]) -> FastAPI:
    """3 つの API と Host・Origin の守りを持つ FastAPI の app を作る。"""
    app = FastAPI()
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    model_lock = threading.Lock()

    @app.middleware("http")
    async def guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """Host が 127.0.0.1 か localhost で、Origin が付いていない要求だけを通す。"""
        host = request.headers.get("host")
        origin = request.headers.get("origin")
        if host not in allowed_hosts or origin is not None:
            logger.warning("要求を断った（Host %s・Origin %s）", host, origin)
            return problem_response(HTTPStatus.FORBIDDEN, "この要求元からは受け付けない")
        return await call_next(request)

    @app.get("/health")
    def health() -> dict[str, bool | str]:
        """モデルを読み込み終え、要求を受けられることを返す。"""
        return {
            "ok": True,
            "model": engine.model_name,
            "dtype": engine.dtype,
            "device": engine.device,
        }

    @app.post("/shutdown", status_code=HTTPStatus.ACCEPTED)
    def shutdown(background: BackgroundTasks) -> None:
        """応答を返した後にサーバーを止める。起こしている要求は uvicorn が返し終えてから終わる。"""
        background.add_task(request_shutdown)

    @app.post("/transcriptions", response_model=None)
    def transcriptions(
        audio: UploadFile,
        vocabulary: Annotated[str | None, Form()] = None,
        short_audio_limit_sec: Annotated[str | None, Form()] = None,
        batch_size: Annotated[str | None, Form()] = None,
        alpha: Annotated[str | None, Form()] = None,
        guard: Annotated[str | None, Form()] = None,
        chunk_sec: Annotated[str | None, Form()] = None,
        search_sec: Annotated[str | None, Form()] = None,
        window_sec: Annotated[str | None, Form()] = None,
        separator: Annotated[str | None, Form()] = None,
    ) -> Response | dict[str, object]:
        """受けた音声を起こし、文字と文ごとの始まりの時刻を返却する。1 件ずつ起こす。"""
        # 1. 手がかりを読む
        try:
            words = parse_vocabulary(vocabulary)
        except VocabularyFormatError as error:
            logger.warning("手がかりの形が合わない（%s）", error)
            return problem_response(HTTPStatus.BAD_REQUEST, str(error))

        # 2. 調整の値を読む（bool・数値の型で受けると FastAPI が yes を通し、型の合わない値を 422 にするため文字列で受ける）
        try:
            options = parse_tuning(
                {
                    "short_audio_limit_sec": short_audio_limit_sec,
                    "batch_size": batch_size,
                    "alpha": alpha,
                    "guard": guard,
                    "chunk_sec": chunk_sec,
                    "search_sec": search_sec,
                    "window_sec": window_sec,
                    "separator": separator,
                }
            )
        except TuningValueError as error:
            logger.warning("調整の値が合わない（%s）", error)
            return problem_response(HTTPStatus.BAD_REQUEST, str(error))

        # 3. 音声を復号する
        try:
            samples = decode_audio(audio.file.read())
        except AudioDecodeError as error:
            logger.warning("音声を復号できない（%s）", error)
            return problem_response(HTTPStatus.BAD_REQUEST, str(error))

        # 4. 区切って起こし、文ごとの始まりの時刻を求める
        seconds = len(samples) / SAMPLE_RATE
        started = time.perf_counter()
        try:
            with model_lock:
                text, sentences = _transcribe_with_sentences(engine, samples, words, options)
        except Exception as error:  # モデルの例外の種類を定めず、500 の理由にして次の要求を受ける
            logger.exception("文字起こしに失敗した")
            return problem_response(HTTPStatus.INTERNAL_SERVER_ERROR, str(error))

        # 5. 起こした文字と文を返却する
        logger.info("起こした（音声 %.1f 秒・%.2f 秒）", seconds, time.perf_counter() - started)
        return {
            "text": text,
            "sentences": [
                {"text": sentence.text, "start_sec": sentence.start_sec} for sentence in sentences
            ],
        }

    return app
