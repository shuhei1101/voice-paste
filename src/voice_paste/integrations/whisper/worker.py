"""文字起こしワーカーの子プロセスの入口。faster-whisper のモデルを持ち、標準入出力の JSON Lines で受けた録音を起こす。

CUDA のクラッシュで常駐サービスが終わらないように、プロセスを分ける。
"""

from __future__ import annotations

import faulthandler
import logging
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, TextIO

from pydantic import JsonValue, ValidationError

from voice_paste.integrations.whisper.protocol import WorkerMessage, WorkerMessageType

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

logger = logging.getLogger(__name__)

CRASH_LOG_NAME: str = "worker_crash.log"
"""ワーカーが落ちたときのスタックを書くファイルの名前（config で受けたログの置き場所の下）。"""

STDIO_ENCODING: str = "utf-8"
"""標準入出力の文字コード。"""

EXIT_OK: int = 0
"""標準入力が閉じて終わった。"""

EXIT_STARTUP_FAILED: int = 1
"""config を受けられない・モデルを読めずに終わった。"""


class WhisperSegment(Protocol):
    """WhisperModel.transcribe が返す区間のうち、ワーカーが参照する項目だけを持つ型。faster-whisper の Segment が満たす。"""

    text: str
    start: float
    """区間の始まりの秒（音声の先頭から）。"""
    end: float


class WhisperInfo(Protocol):
    """WhisperModel.transcribe が返す情報のうち、ワーカーが参照する項目だけを持つ型。faster-whisper の TranscriptionInfo が満たす。"""

    duration: float


class WhisperModel(Protocol):
    """run_worker が読んだモデルに求める transcribe だけを持つ型。faster-whisper の WhisperModel と、テストのモデルが共に満たす。"""

    def transcribe(
        self,
        audio: str,
        *,
        language: str | None,
        beam_size: int,
        best_of: int,
        temperature: float,
        vad_filter: bool,
        vad_parameters: dict[str, float] | None,
        condition_on_previous_text: bool,
        no_speech_threshold: float,
        hotwords: str | None,
    ) -> tuple[Iterable[WhisperSegment], WhisperInfo]:
        """1 件の録音を起こし、区間と情報を返す。"""
        ...


def _str(payload: dict[str, JsonValue], key: str) -> str:
    """payload の文字列の値を返す。文字列でなければ ValueError。"""
    value = payload[key]
    if not isinstance(value, str):
        msg = f"{key} が文字列でない"
        raise ValueError(msg)
    return value


def _optional_str(value: JsonValue, key: str) -> str | None:
    """文字列か None の値を返す。どちらでもなければ ValueError。"""
    if value is not None and not isinstance(value, str):
        msg = f"{key} が文字列でない"
        raise ValueError(msg)
    return value


def _int(payload: dict[str, JsonValue], key: str) -> int:
    """payload の整数の値を返す。整数でなければ ValueError。"""
    value = payload[key]
    # bool は int の派生のため断る
    if isinstance(value, bool) or not isinstance(value, int):
        msg = f"{key} が整数でない"
        raise ValueError(msg)
    return value


def _number(payload: dict[str, JsonValue], key: str) -> float:
    """payload の数（整数か小数）の値を、受けた型のまま返す。数でなければ ValueError。"""
    value = payload[key]
    # bool は int の派生のため断る
    if isinstance(value, bool) or not isinstance(value, int | float):
        msg = f"{key} が数でない"
        raise ValueError(msg)
    return value


def _bool(payload: dict[str, JsonValue], key: str) -> bool:
    """payload の真偽の値を返す。真偽でなければ ValueError。"""
    value = payload[key]
    if not isinstance(value, bool):
        msg = f"{key} が真偽でない"
        raise ValueError(msg)
    return value


def load_faster_whisper_model(config: dict[str, JsonValue]) -> WhisperModel:
    """config のモデル・デバイス・量子化で faster-whisper のモデルを読む。"""
    from faster_whisper import WhisperModel as FasterWhisperModel

    return FasterWhisperModel(
        _str(config, "model"),
        device=_str(config, "device"),
        compute_type=_str(config, "compute_type"),
        cpu_threads=_int(config, "cpu_threads"),
        num_workers=_int(config, "num_workers"),
    )


def _send(stdout: TextIO, message_type: WorkerMessageType, **payload: JsonValue) -> None:
    """標準出力へメッセージを 1 行書く。"""
    stdout.write(WorkerMessage(type=message_type, payload=payload).to_line())
    stdout.flush()


def _build_vad_parameters(request: dict[str, JsonValue]) -> dict[str, float] | None:
    """VAD がオンなら faster-whisper に渡す VAD の引数を作る。オフなら None を返す。"""
    if not _bool(request, "vad_filter"):
        return None
    return {
        "threshold": _number(request, "vad_threshold"),
        "min_speech_duration_ms": _number(request, "vad_min_speech_ms"),
        "min_silence_duration_ms": _number(request, "vad_min_silence_ms"),
    }


def _transcribe(model: WhisperModel, request: dict[str, JsonValue], stdout: TextIO) -> None:
    """1 件の録音を起こし、区間ごとに progress、最後に result を書く。"""
    segments, info = model.transcribe(
        _str(request, "audio_path"),
        language=_optional_str(request["language"], "language"),
        beam_size=_int(request, "beam_size"),
        best_of=_int(request, "best_of"),
        temperature=_number(request, "temperature"),
        vad_filter=_bool(request, "vad_filter"),
        vad_parameters=_build_vad_parameters(request),
        condition_on_previous_text=_bool(request, "condition_on_previous_text"),
        no_speech_threshold=_number(request, "no_speech_threshold"),
        # 手がかり（無ければ None）。prefix は渡さない（渡すと hotwords が効かない）
        hotwords=_optional_str(request.get("hotwords"), "hotwords"),
    )

    results: list[JsonValue] = []
    chars = 0
    for segment in segments:
        text = segment.text.strip()
        # 空の区間は result に含めない（progress は区間ごとに返す）
        if text:
            results.append({"text": text, "start": segment.start})
            chars += len(text)
        _send(stdout, "progress", end=segment.end, duration=info.duration)
    _send(stdout, "result", segments=results)
    logger.info("文字に起こした（区間 %s・%s 文字）", len(results), chars)


def _read_config(stdin: TextIO) -> dict[str, JsonValue]:
    """最初の 1 行を config として読む。config でなければ ValueError を送出する。"""
    message = WorkerMessage.from_line(stdin.readline())
    if message.type != "config":
        msg = f"最初の行が config でない（{message.type}）"
        raise ValueError(msg)
    return message.payload


def _serve(
    stdin: TextIO,
    stdout: TextIO,
    model: WhisperModel,
) -> None:
    """transcribe を 1 件ずつ処理する。標準入力が閉じたら戻る。"""
    for line in iter(stdin.readline, ""):
        if not line.strip():
            continue
        # 1 件の失敗では終わらず、error を返して次の行を待つ（CUDA のクラッシュはプロセスごと落ちる）
        try:
            message = WorkerMessage.from_line(line)
            if message.type != "transcribe":
                msg = f"知らない種類（{message.type}）"
                raise ValueError(msg)
            _transcribe(model, message.payload, stdout)
        except (ValidationError, ValueError) as error:
            logger.warning("読めない行を断った（%s）", error)
            _send(stdout, "error", message=f"{type(error).__name__}: {error}")
        except Exception as error:  # 最上位で受け、常駐側へ error として返す
            logger.exception("文字起こしに失敗した")
            _send(stdout, "error", message=f"{type(error).__name__}: {error}")


def run_worker(
    stdin: TextIO,
    stdout: TextIO,
    load_model: Callable[[dict[str, JsonValue]], WhisperModel],
) -> int:
    """config を受けてモデルを読み、ready を返してから transcribe を 1 件ずつ処理する。終了コードを返す。"""
    # 1. config を読み、クラッシュの記録を向けてからモデルを読む
    try:
        config = _read_config(stdin)
        # config の log_dir はフォルダのパスの文字
        log_dir = Path(_str(config, "log_dir"))
        log_dir.mkdir(parents=True, exist_ok=True)
        crash_log = (log_dir / CRASH_LOG_NAME).open("a", encoding=STDIO_ENCODING)
    except (ValidationError, ValueError, KeyError, OSError) as error:
        _send(stdout, "error", message=f"{type(error).__name__}: {error}")
        return EXIT_STARTUP_FAILED

    with crash_log:
        faulthandler.enable(file=crash_log, all_threads=True)
        try:
            try:
                model = load_model(config)
            except Exception as error:  # モデルを読めない理由は何でも error として返す
                logger.exception("モデルを読めなかった")
                _send(stdout, "error", message=f"{type(error).__name__}: {error}")
                return EXIT_STARTUP_FAILED

            # 2. ready を書き、3. transcribe を処理し、4. 標準入力が閉じたら終わる
            _send(stdout, "ready")
            _serve(stdin, stdout, model)
            return EXIT_OK
        finally:
            faulthandler.disable()


def main() -> int:
    """標準入出力を UTF-8 にし、ログを標準エラーへ向けてワーカーを動かす。"""
    sys.stdin.reconfigure(encoding=STDIO_ENCODING)  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType] 標準入力は TextIOWrapper
    sys.stdout.reconfigure(encoding=STDIO_ENCODING)  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType] 標準出力は TextIOWrapper
    # 標準出力にはメッセージだけを書くため、ログは標準エラーへ書く
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    return run_worker(sys.stdin, sys.stdout, load_faster_whisper_model)


if __name__ == "__main__":
    sys.exit(main())
