"""設定で選んだエンジンで録音を文字に起こす。"""

from __future__ import annotations

import logging
import string
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING

from voice_paste.shared.constants import SPEAKER_LABEL_FORMAT
from voice_paste.shared.errors import EngineError, TranscriptionError

if TYPE_CHECKING:
    from collections.abc import Callable

    from voice_paste.features.transcription.types import AudioPiece, EngineFn, SplitAudioFn
    from voice_paste.shared.types import ProgressFn, TranscriptionOptions

logger = logging.getLogger(__name__)


def transcribe(
    audio_path: Path,
    on_progress: ProgressFn | None = None,
    options: TranscriptionOptions | None = None,
    *,
    engine: EngineFn,
    get_hint: Callable[[], str | None],
    split_audio: SplitAudioFn,
) -> str:
    """今の手がかりを添えてエンジンで録音を起こし、区間を改行でつなぐ。

    話者分離・改行を指定されたら、音声を区切ってから起こし、話者のラベルと無音の位置の改行でつなぐ。
    """
    started = time.perf_counter()

    # 1. 今の設定の手がかりを引く（起こすたびに引くので、保存した設定が次の確定から効く）
    hint = get_hint()
    if hint is not None:
        logger.info("手がかりを渡す（%s バイト）", len(hint.encode("utf-8")))

    # 2. 指定が無ければ、録音をそのままエンジンに渡して区間を改行でつなぐ
    if options is None or not (options.diarize or options.line_breaks):
        segments = _run_engine(engine, audio_path, on_progress=on_progress, hint=hint)
        kept = [segment.strip() for segment in segments if segment.strip()]
        text = "\n".join(kept)
    # 3. 指定があれば、音声を区切ってから起こし、話者のラベルと改行でつなぐ
    else:
        with tempfile.TemporaryDirectory(prefix="voice-paste-pieces-") as out_dir:
            kept = _transcribe_pieces(
                audio_path,
                options,
                Path(out_dir),
                engine=engine,
                hint=hint,
                on_progress=on_progress,
                split_audio=split_audio,
            )
        text = "\n".join(kept)

    logger.info(
        "文字に起こした（区間 %s・%s 文字・%.1f 秒）",
        len(kept),
        len(text),
        time.perf_counter() - started,
    )
    return text


def _run_engine(
    engine: EngineFn, audio_path: Path, *, on_progress: ProgressFn | None, hint: str | None
) -> list[str]:
    """エンジンで音声を起こす。エンジンの失敗は理由を持たせた TranscriptionError にする。"""
    try:
        return engine(audio_path, on_progress=on_progress, hint=hint)
    except EngineError as error:
        msg = f"文字起こしに失敗した（{error}）"
        raise TranscriptionError(msg) from error


def _transcribe_pieces(
    audio_path: Path,
    options: TranscriptionOptions,
    out_dir: Path,
    *,
    engine: EngineFn,
    hint: str | None,
    on_progress: ProgressFn | None,
    split_audio: SplitAudioFn,
) -> list[str]:
    """音声を区切って 1 つずつ起こし、行ごとの文字（話者分離なら話者のラベル付き）を返す。"""
    # 音声を話者の変わり目と無音の位置で区切る（話者分離の失敗は TranscriptionError にする）
    try:
        pieces = split_audio(audio_path, options, out_dir)
    except EngineError as error:
        msg = f"文字起こしに失敗した（{error}）"
        raise TranscriptionError(msg) from error

    # 区切った音声ごとに起こし、区間の文字の前後の空白を除いて間を空けずにつなぐ
    texts: list[tuple[AudioPiece, str]] = []
    for index, piece in enumerate(pieces, start=1):
        segments = _run_engine(engine, piece.path, on_progress=None, hint=hint)
        texts.append((piece, "".join(segment.strip() for segment in segments)))
        if on_progress is not None:
            on_progress(index, len(pieces))

    return _join_lines(texts, diarize=options.diarize)


def _join_lines(texts: list[tuple[AudioPiece, str]], *, diarize: bool) -> list[str]:
    """文字が空の音声を除き、行を改める音声から行を分け、話者分離なら話者が変わった行の頭にラベルを付ける。"""
    lines: list[str] = []
    labels: dict[int, str] = {}
    last_speaker: int | None = None
    for piece, text in texts:
        # 文字が空の音声は飛ばす（話者も行も変えない）
        if not text:
            continue
        # 最初の行か、行を改める音声: 新しい行を始める
        if not lines or piece.starts_line:
            prefix = ""
            # 話者分離で、話者が前の行と変わった: 出た順の記号のラベルを付ける
            if diarize and piece.speaker is not None and piece.speaker != last_speaker:
                label = labels.setdefault(piece.speaker, string.ascii_uppercase[len(labels)])
                prefix = SPEAKER_LABEL_FORMAT.format(letter=label)
                last_speaker = piece.speaker
            lines.append(prefix + text)
        # 同じ行の続き: 間を空けずにつなぐ
        else:
            lines[-1] += text
    return lines
