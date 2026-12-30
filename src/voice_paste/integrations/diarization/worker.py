"""話者分離ワーカーの子プロセスの入口。話者分離のモデルを持ち、標準入出力の JSON Lines で受けた音声を話者ごとの時間の範囲に分ける。

torch を常駐サービスに読み込まず、使用されない間はプロセスごと止めて GPU のメモリを空けるために、プロセスを分ける。
"""

from __future__ import annotations

import faulthandler
import logging
import sys
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

from pydantic import JsonValue, ValidationError

from voice_paste.integrations.audio.decode import TARGET_SAMPLE_RATE, load_mono_16k
from voice_paste.integrations.diarization.protocol import (
    DiarizationMessage,
    DiarizationMessageType,
)
from voice_paste.shared.types import SpeakerTurn

if TYPE_CHECKING:
    from collections.abc import Callable

logger = logging.getLogger(__name__)

type DiarizeWavFn = Callable[[Path], list[SpeakerTurn]]
"""16 kHz・モノラルの WAV を話者の時間の範囲の並びにする。"""

CRASH_LOG_NAME: str = "diarization_worker_crash.log"
"""ワーカーが落ちたときのスタックを書くファイルの名前（config で受けたログの置き場所の下）。"""

STDIO_ENCODING: str = "utf-8"
"""標準入出力の文字コード。"""

EXIT_OK: int = 0
"""標準入力が閉じて終わった。"""

EXIT_STARTUP_FAILED: int = 1
"""config を受けられない・モデルを読めずに終わった。"""


def _str(payload: dict[str, JsonValue], key: str) -> str:
    """payload の文字列の値を返す。文字列でなければ ValueError。"""
    value = payload[key]
    if not isinstance(value, str):
        msg = f"{key} が文字列でない"
        raise ValueError(msg)
    return value


def load_nemotron_model(model_id: str) -> DiarizeWavFn:
    """transformers で話者分離のモデルを読み込み、WAV を話者ごとの時間の範囲に分ける関数を返す。"""
    # torch・transformers は話者分離ワーカーだけが読み込む（常駐サービスには読み込まない）
    import torch
    from transformers import AutoModelForAudioFrameClassification, AutoProcessor

    device = "cuda" if torch.cuda.is_available() else "cpu"
    processor = AutoProcessor.from_pretrained(model_id)
    model = AutoModelForAudioFrameClassification.from_pretrained(model_id).to(device).eval()
    logger.info("話者分離のモデルを読み込んだ（%s・%s）", model_id, device)

    def diarize_wav(audio_path: Path) -> list[SpeakerTurn]:
        """WAV を 16 kHz・モノラルで読み込み、話者ごとの時間の範囲にする。"""
        audio = load_mono_16k(audio_path)
        inputs = processor(audio=audio, sampling_rate=TARGET_SAMPLE_RATE, return_tensors="pt")
        inputs = inputs.to(device)
        with torch.no_grad():
            logits = model(**inputs).logits
        # 音声ごとの区間の並びのうち、1 つ目（1 件ずつ渡す）の区間を取り出す
        segments = processor.extract_speaker_dict(logits, inputs["attention_mask"])[0]
        return [
            SpeakerTurn(
                start=float(segment["Start"]),
                end=float(segment["End"]),
                speaker=int(segment["Speaker"]),
            )
            for segment in segments
        ]

    return diarize_wav


def _send(stdout: TextIO, message_type: DiarizationMessageType, **payload: JsonValue) -> None:
    """標準出力へメッセージを 1 行書く。"""
    stdout.write(DiarizationMessage(type=message_type, payload=payload).to_line())
    stdout.flush()


def _read_config(stdin: TextIO) -> dict[str, JsonValue]:
    """最初の 1 行を config として読む。config でなければ ValueError を送出する。"""
    message = DiarizationMessage.from_line(stdin.readline())
    if message.type != "config":
        msg = f"最初の行が config でない（{message.type}）"
        raise ValueError(msg)
    return message.payload


def _serve(stdin: TextIO, stdout: TextIO, diarize_wav: DiarizeWavFn) -> None:
    """diarize を 1 件ずつ処理する。標準入力が閉じたら戻る。"""
    for line in iter(stdin.readline, ""):
        if not line.strip():
            continue
        # 1 件の失敗では終わらず、error を返して次の行を待つ（CUDA のクラッシュはプロセスごと落ちる）
        try:
            message = DiarizationMessage.from_line(line)
            if message.type != "diarize":
                msg = f"知らない種類（{message.type}）"
                raise ValueError(msg)
            turns = diarize_wav(Path(_str(message.payload, "audio_path")))
            _send(
                stdout,
                "result",
                turns=[
                    {"start": turn.start, "end": turn.end, "speaker": turn.speaker}
                    for turn in turns
                ],
            )
            logger.info("話者を分けた（範囲 %s）", len(turns))
        except (ValidationError, ValueError, KeyError) as error:
            logger.warning("読めない行を断った（%s）", error)
            _send(stdout, "error", message=f"{type(error).__name__}: {error}")
        except Exception as error:  # 最上位で受け、常駐側へ error として返す
            logger.exception("話者分離に失敗した")
            _send(stdout, "error", message=f"{type(error).__name__}: {error}")


def run_worker(stdin: TextIO, stdout: TextIO, load_model: Callable[[str], DiarizeWavFn]) -> int:
    """config を受けてモデルを読み、ready を返してから diarize を 1 件ずつ処理する。終了コードを返す。"""
    # 1. config を読み、クラッシュの記録を向けてからモデルを読む
    try:
        config = _read_config(stdin)
        model_id = _str(config, "model")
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
                diarize_wav = load_model(model_id)
            except Exception as error:  # モデルを読めない理由は何でも error として返す
                logger.exception("モデルを読めなかった")
                _send(stdout, "error", message=f"{type(error).__name__}: {error}")
                return EXIT_STARTUP_FAILED

            # 2. ready を書き、3. diarize を処理し、4. 標準入力が閉じたら終わる
            _send(stdout, "ready")
            _serve(stdin, stdout, diarize_wav)
            return EXIT_OK
        finally:
            faulthandler.disable()


def main() -> int:
    """標準入出力を UTF-8 にし、ログを標準エラーへ向けてワーカーを動かす。"""
    sys.stdin.reconfigure(encoding=STDIO_ENCODING)  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType] 標準入力は TextIOWrapper
    sys.stdout.reconfigure(encoding=STDIO_ENCODING)  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType] 標準出力は TextIOWrapper
    # 標準出力にはメッセージだけを書くため、ログは標準エラーへ書く
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    return run_worker(sys.stdin, sys.stdout, load_nemotron_model)


if __name__ == "__main__":
    sys.exit(main())
