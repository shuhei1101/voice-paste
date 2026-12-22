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
from voice_paste.shared.types import Transcript, TranscriptLine

if TYPE_CHECKING:
    from collections.abc import Callable

    from voice_paste.features.transcription.types import (
        AudioPiece,
        EngineFn,
        EngineOutput,
        SplitAudioFn,
    )
    from voice_paste.shared.types import (
        AudioSource,
        LineStartSource,
        ProgressFn,
        TranscriptionOptions,
    )

logger = logging.getLogger(__name__)


def transcribe(
    audio_path: Path,
    on_progress: ProgressFn | None = None,
    options: TranscriptionOptions | None = None,
    source: AudioSource = "file",
    *,
    engine: EngineFn,
    get_hint: Callable[[], str | None],
    split_audio: SplitAudioFn,
) -> Transcript:
    """今の手がかりを添えてエンジンで録音を起こし、区間を改行でつないだ文字と行ごとの始まりの時刻を返却する。

    話者分離・改行を指定されたら、音声を区切ってから起こし、話者のラベルと無音の位置の改行でつなぐ。
    source は音声の出所で、マイクの録音だけにフォーカスモードを適用する。
    """
    started = time.perf_counter()

    # 1. 今の設定の手がかりを引く（起こすたびに引くので、保存した設定が次の確定から効く）
    hint = get_hint()
    if hint is not None:
        logger.info("手がかりを渡す（%s バイト）", len(hint.encode("utf-8")))
    # 話者分離は全ての話者を起こすため、マイクの録音でもフォーカスモードを適用しない
    allow_focus = source == "microphone" and not (options is not None and options.diarize)
    line_start_source: LineStartSource = "engine"

    # 2. 指定が無ければ、録音をそのままエンジンに渡して区間を改行でつなぐ
    if options is None or not (options.diarize or options.line_breaks):
        output = _run_engine(
            engine, audio_path, on_progress=on_progress, hint=hint, allow_focus=allow_focus
        )
        kept = [segment.strip() for segment in output.segments if segment.strip()]
        text = "\n".join(kept)
        # 行は時刻つきの文字の前後の空白を除き、空になった行を除く
        lines = [
            TranscriptLine(text=line.text.strip(), start_sec=line.start_sec)
            for line in output.timed
            if line.text.strip()
        ]
    # 3. 指定があれば、音声を区切ってから起こし、話者のラベルと改行でつなぐ
    else:
        with tempfile.TemporaryDirectory(prefix="voice-paste-pieces-") as out_dir:
            lines = _transcribe_pieces(
                audio_path,
                options,
                Path(out_dir),
                engine=engine,
                hint=hint,
                allow_focus=allow_focus,
                on_progress=on_progress,
                split_audio=split_audio,
            )
        text = "\n".join(line.text for line in lines)
        line_start_source = "cut"

    logger.info(
        "文字に起こした（行 %s・%s 文字・%.1f 秒）",
        len(lines),
        len(text),
        time.perf_counter() - started,
    )
    return Transcript(text=text, lines=lines, line_start_source=line_start_source)


def _run_engine(
    engine: EngineFn,
    audio_path: Path,
    *,
    on_progress: ProgressFn | None,
    hint: str | None,
    allow_focus: bool,
) -> EngineOutput:
    """エンジンで音声を起こす。エンジンの失敗は理由を持たせた TranscriptionError にする。"""
    try:
        return engine(audio_path, on_progress=on_progress, hint=hint, allow_focus=allow_focus)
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
    allow_focus: bool,
    on_progress: ProgressFn | None,
    split_audio: SplitAudioFn,
) -> list[TranscriptLine]:
    """音声を区切って 1 つずつ起こし、行ごとの文字（話者分離なら話者のラベル付き）と行の最初の音声の始まりを返却する。"""
    # 音声を話者の変わり目と無音の位置で区切る（話者分離の失敗は TranscriptionError にする）
    try:
        pieces = split_audio(audio_path, options, out_dir)
    except EngineError as error:
        msg = f"文字起こしに失敗した（{error}）"
        raise TranscriptionError(msg) from error

    # 区切った音声ごとに起こし、区間の文字の前後の空白を除いて間を空けずにつなぐ
    texts: list[tuple[AudioPiece, str]] = []
    for index, piece in enumerate(pieces, start=1):
        output = _run_engine(
            engine, piece.path, on_progress=None, hint=hint, allow_focus=allow_focus
        )
        texts.append((piece, "".join(segment.strip() for segment in output.segments)))
        if on_progress is not None:
            on_progress(index, len(pieces))

    return _join_lines(texts, diarize=options.diarize)


def _join_lines(texts: list[tuple[AudioPiece, str]], *, diarize: bool) -> list[TranscriptLine]:
    """文字が空の音声を除き、行を改める音声から行を分け、話者分離なら話者が変わった行の頭にラベルを付ける。"""
    lines: list[TranscriptLine] = []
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
            lines.append(TranscriptLine(text=prefix + text, start_sec=piece.start_sec))
        # 同じ行の続き: 間を空けずにつなぐ（始まりは行の最初の音声のまま）
        else:
            lines[-1] = TranscriptLine(text=lines[-1].text + text, start_sec=lines[-1].start_sec)
    return lines
