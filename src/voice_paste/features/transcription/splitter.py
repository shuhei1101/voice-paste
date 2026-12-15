"""音声を話者の変わり目と無音の位置で区切り、区切った音声を一時のフォルダへ書き込む。"""

from __future__ import annotations

import itertools
import logging
import time
import wave
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

import numpy as np

from voice_paste.features.transcription.types import AudioPiece
from voice_paste.integrations.vad.adapter import NEG_THRESHOLD, SPEECH_THRESHOLD, VAD_WINDOW

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from voice_paste.features.transcription.types import DiarizeFn
    from voice_paste.shared.types import SpeakerTurn, TranscriptionOptions

logger = logging.getLogger(__name__)

SAMPLE_RATE: int = 16000
"""区切る音と書き込む WAV のサンプルレート（Hz）。load_audio が返す音のサンプルレート。"""

MIN_PIECE_SEC: float = 0.3
"""これより短い区切りを前の区切り（先頭なら次）へまとめる秒。非機能要件の区切る音声の最短の長さの決定値。"""

INT16_MAX: int = 32767
"""float32（-1.0〜1.0）の音を 16 bit の WAV に書くときの倍率。"""

WHOLE_FILE_NAME: str = "whole.wav"
"""話者分離へ渡す音声全体の WAV の名前（out_dir の下）。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class PiecePlan:
    """音声の中の 1 つの区切りの範囲と話者・行を改めるか。"""

    start: float
    """始まり（秒）。"""

    end: float
    """終了（秒）。"""

    speaker: int | None
    """話者の番号。話者分離を指定していなければ None。"""

    starts_line: bool
    """この区切りから行を改めるか（無音・話者の変わり目の後なら真。先頭は偽）。"""


def split_audio(
    audio_path: Path,
    options: TranscriptionOptions,
    out_dir: Path,
    *,
    load_audio: Callable[[Path], np.ndarray],
    create_speech_detector: Callable[[], Callable[[np.ndarray], float]],
    diarize: DiarizeFn,
    get_min_silence_sec: Callable[[], float],
) -> list[AudioPiece]:
    """音声を話者の変わり目と無音の位置で区切り、区切った音声を out_dir へ WAV で書き込んで並べて返す。"""
    started = time.perf_counter()

    # 1. 音声を読み込み、長さを求める
    samples = load_audio(audio_path)
    duration = samples.size / SAMPLE_RATE

    # 2. 話者分離を指定された: 音声全体を WAV にして話者の時間の範囲を受け取る（EngineError はそのまま送出する）
    turns: list[SpeakerTurn] | None = None
    if options.diarize:
        whole_path = out_dir / WHOLE_FILE_NAME
        _write_wav(whole_path, samples)
        turns = diarize(whole_path)

    # 3. 改行を指定された: 窓ごとの話し声の確率から、改行する長さ以上の無音を求める
    silences: list[tuple[float, float]] = []
    if options.line_breaks:
        detect = create_speech_detector()
        probabilities = [
            detect(samples[offset : offset + VAD_WINDOW])
            for offset in range(0, samples.size - VAD_WINDOW + 1, VAD_WINDOW)
        ]
        silences = find_silences(probabilities, get_min_silence_sec())

    # 4. 区切りを決める
    plans = plan_pieces(duration, turns, silences)

    # 5. 区切りごとに音を WAV にする
    pieces: list[AudioPiece] = []
    for index, plan in enumerate(plans):
        path = out_dir / f"piece_{index:03d}.wav"
        _write_wav(path, samples[round(plan.start * SAMPLE_RATE) : round(plan.end * SAMPLE_RATE)])
        pieces.append(
            AudioPiece(
                path=path,
                speaker=plan.speaker,
                starts_line=plan.starts_line,
                start_sec=plan.start,
            )
        )

    logger.info(
        "音声を区切った（区切り %s・話者 %s・無音 %s・%.1f 秒）",
        len(pieces),
        len({plan.speaker for plan in plans if plan.speaker is not None}),
        len(silences),
        time.perf_counter() - started,
    )
    return pieces


def _write_wav(path: Path, samples: np.ndarray) -> None:
    """float32（-1.0〜1.0）の音を 16 kHz・モノラル・16 bit の WAV に書き込む。"""
    pcm = (np.clip(samples, -1.0, 1.0) * INT16_MAX).astype("<i2")
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(SAMPLE_RATE)
        writer.writeframes(pcm.tobytes())


def plan_pieces(
    duration: float, turns: list[SpeakerTurn] | None, silences: list[tuple[float, float]]
) -> list[PiecePlan]:
    """音声の長さ・話者の時間の範囲・無音から、0 から duration までを覆う区切りの範囲と話者を決める。"""
    # 1. 時刻ごとの話者を、話者が変わる時刻で切った範囲の並びにする（話者分離が無ければ全体を None）
    spans = _speaker_spans(duration, turns)

    # 2. 話者の変わり目と無音の中点で切る（切った位置の後は行を改める）
    cuts = sorted(
        {(start + end) / 2 for start, end in silences if 0 < (start + end) / 2 < duration}
    )
    plans: list[PiecePlan] = []
    for span_start, span_end, speaker in spans:
        boundaries = [span_start, *(cut for cut in cuts if span_start < cut < span_end), span_end]
        for index, (start, end) in enumerate(itertools.pairwise(boundaries)):
            plans.append(
                PiecePlan(
                    start=start,
                    end=end,
                    speaker=speaker,
                    # 先頭の区切りでなければ、話者の変わり目か無音の後で行を改める
                    starts_line=bool(plans) or index > 0,
                )
            )

    # 3. 短い区切りを前（先頭なら次）へまとめる
    plans = _absorb_short(plans)

    # 4. 隣り合う同じ話者の区切りのうち、間に無音の切る位置が無いものを 1 つにする
    return _merge_same_speaker(plans, cuts)


def _speaker_spans(
    duration: float, turns: list[SpeakerTurn] | None
) -> list[tuple[float, float, int | None]]:
    """時刻ごとの話者を (始まり, 終了, 話者) の並びにする。重なりは後に始まった話者、隙間は前の話者にする。"""
    # 話者分離を指定していない: 全体を話者なしの 1 つにする
    if turns is None:
        return [(0.0, duration, None)]
    # 話者の範囲が空: 全体を話者 0 にする
    if not turns:
        return [(0.0, duration, 0)]

    ordered = sorted(turns, key=lambda turn: turn.start)
    # 各範囲は、始まりから次に始まる範囲の始まり（重なりは後の話者が取る）か自分の終わりまで
    spans: list[tuple[float, float, int | None]] = []
    for index, turn in enumerate(ordered):
        next_start = ordered[index + 1].start if index + 1 < len(ordered) else duration
        start = max(turn.start, 0.0)
        # 先頭の範囲の前の隙間は最初の話者にする
        if index == 0:
            start = 0.0
        # 次の範囲が始まるまでを自分の話者にする（隙間は前の話者）
        end = min(next_start, duration)
        if end > start:
            spans.append((start, end, turn.speaker))

    # 隣り合う同じ話者の範囲をつなぐ
    merged: list[tuple[float, float, int | None]] = []
    for start, end, speaker in spans:
        if merged and merged[-1][2] == speaker:
            merged[-1] = (merged[-1][0], end, speaker)
        else:
            merged.append((start, end, speaker))
    return merged


def _absorb_short(plans: list[PiecePlan]) -> list[PiecePlan]:
    """MIN_PIECE_SEC より短い区切りを前の区切り（先頭なら次）へまとめる。まとめた先の話者・行を改めるかを残す。"""
    result: list[PiecePlan] = []
    for plan in plans:
        # 短い区切りで前がある: 前の区切りを伸ばす
        if plan.end - plan.start < MIN_PIECE_SEC and result:
            result[-1] = replace(result[-1], end=plan.end)
        # 前の区切りが先頭の短い区切りだった: 先頭の範囲をこの区切りへまとめる
        elif result and len(result) == 1 and result[0].end - result[0].start < MIN_PIECE_SEC:
            result[0] = replace(plan, start=result[0].start, starts_line=False)
        else:
            result.append(plan)
    return result


def _merge_same_speaker(plans: list[PiecePlan], cuts: list[float]) -> list[PiecePlan]:
    """隣り合う同じ話者の区切りのうち、境目が無音の切る位置でないものを 1 つにする。"""
    silence_cuts = set(cuts)
    result: list[PiecePlan] = []
    for plan in plans:
        # 前と同じ話者で、境目が無音の切る位置でない: 前の区切りを伸ばす
        if result and result[-1].speaker == plan.speaker and plan.start not in silence_cuts:
            result[-1] = replace(result[-1], end=plan.end)
        else:
            result.append(plan)
    return result


def find_silences(probabilities: list[float], min_silence_sec: float) -> list[tuple[float, float]]:
    """窓ごとの話し声の確率から、話し声に挟まれた min_silence_sec 以上の無音を（始まり, 終了）の秒で返す。"""
    window_sec = VAD_WINDOW / SAMPLE_RATE
    silences: list[tuple[float, float]] = []
    in_speech = False
    seen_speech = False
    speech_end = 0.0
    for index, probability in enumerate(probabilities):
        # 話し声の外: 閾値以上で話し声に入る
        if not in_speech:
            if probability >= SPEECH_THRESHOLD:
                start = index * window_sec
                # 前に話し声があり、間が改行する長さ以上: その間を無音にする
                if seen_speech and start - speech_end >= min_silence_sec:
                    silences.append((speech_end, start))
                in_speech = True
                seen_speech = True
        # 話し声の中: 無音の閾値未満で話し声を出る
        elif probability < NEG_THRESHOLD:
            speech_end = index * window_sec
            in_speech = False
    return silences
