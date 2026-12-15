"""起こした行の始まりの時刻を、音声の話し声の始まりへ合わせる。"""

from __future__ import annotations

import dataclasses
import logging
import time
from typing import TYPE_CHECKING

from voice_paste.features.transcription.splitter import SAMPLE_RATE
from voice_paste.integrations.vad.adapter import SPEECH_THRESHOLD, VAD_WINDOW

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    import numpy as np

    from voice_paste.shared.types import TranscriptLine

logger = logging.getLogger(__name__)

LINE_START_SPEECH_TAIL_SEC: float = 0.5
"""話し声の範囲の末尾のこの秒の中で始まる行も、無音の中で始まる行と同じく次の話し声の始まりへ合わせる。"""

LINE_START_SNAP_LIMIT_SEC: float = 2.0
"""行の始まりからこの秒以内に始まる話し声だけを合わせる先にする（遠い話し声へは合わせない）。"""


def align_line_starts(
    audio_path: Path,
    lines: list[TranscriptLine],
    *,
    load_audio: Callable[[Path], np.ndarray],
    create_speech_detector: Callable[[], Callable[[np.ndarray], float]],
) -> list[TranscriptLine]:
    """音声の話し声の範囲を求め、無音の中か話し声の末尾で始まる行の始まりを次の話し声の始まりへ合わせる。"""
    # 1. 始まりの時刻を持つ行が無い: 音声を読み込まずにそのまま返却する
    if all(line.start_sec is None for line in lines):
        return lines

    started = time.perf_counter()

    # 2. 音声を読み込み、窓ごとの話し声の確率を並べる
    samples = load_audio(audio_path)
    detect = create_speech_detector()
    probabilities = [
        detect(samples[offset : offset + VAD_WINDOW])
        for offset in range(0, samples.size - VAD_WINDOW + 1, VAD_WINDOW)
    ]

    # 3. 話し声の範囲を求め、行の始まりを合わせる
    spans = list_speech_spans(probabilities)
    aligned = snap_line_starts(lines, spans)
    logger.info(
        "行の始まりを話し声の始まりへ合わせた（行 %s・合わせた行 %s・話し声の範囲 %s・%.1f 秒）",
        len(lines),
        sum(1 for before, after in zip(lines, aligned, strict=True) if before != after),
        len(spans),
        time.perf_counter() - started,
    )
    return aligned


def list_speech_spans(probabilities: list[float]) -> list[tuple[float, float]]:
    """窓ごとの話し声の確率から、話し声の（始まり, 終了）の秒を時刻の順に返却する。"""
    window_sec = VAD_WINDOW / SAMPLE_RATE
    spans: list[tuple[float, float]] = []
    start: float | None = None
    for index, probability in enumerate(probabilities):
        # 閾値以上の窓: 話し声の外なら話し声に入る
        if probability >= SPEECH_THRESHOLD:
            if start is None:
                start = index * window_sec
        # 閾値未満の窓: 話し声の中ならこの窓の始まりで範囲を閉じる
        elif start is not None:
            spans.append((start, index * window_sec))
            start = None
    # 最後の窓まで話し声が続いた: 最後の窓の終わりで範囲を閉じる
    if start is not None:
        spans.append((start, len(probabilities) * window_sec))
    return spans


def snap_line_starts(
    lines: list[TranscriptLine], spans: list[tuple[float, float]]
) -> list[TranscriptLine]:
    """無音の中か話し声の末尾で始まる行の始まりを、決めた幅の中の次の話し声の始まりへ合わせる。"""
    return [_snap_line_start(line, spans) for line in lines]


def _snap_line_start(line: TranscriptLine, spans: list[tuple[float, float]]) -> TranscriptLine:
    """1 行の始まりを、必要なら次の話し声の始まりへ合わせる。"""
    start_sec = line.start_sec
    # 始まりを持たない行: そのまま
    if start_sec is None:
        return line

    # 話し声の範囲の中（末尾の LINE_START_SPEECH_TAIL_SEC を除く）で始まる行: そのまま
    if any(start <= start_sec < end - LINE_START_SPEECH_TAIL_SEC for start, end in spans):
        return line

    # それ以外: 幅の中で最初に始まる話し声の始まりへ合わせる（幅の中に無ければそのまま）
    for start, _end in spans:
        if start_sec < start <= start_sec + LINE_START_SNAP_LIMIT_SEC:
            return dataclasses.replace(line, start_sec=start)
    return line
