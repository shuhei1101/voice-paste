"""区切りごとに起こした文字を文に区切り、Vocabulary 無しで起こした文字の時刻から文の始まりの時刻を求める。

Vocabulary を適用した復号は文字の時刻を作れない（NeMo が TypeError を送出する）ため、2 つの文字を対応付ける。
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass

SENTENCE_ENDS: tuple[str, ...] = ("。", "?", "？", "!", "！")
"""この文字の後ろで文を区切る。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class CharTimes:
    """区切り 1 つを Vocabulary 無しで起こした文字と、1 文字ごとの始まりの時刻。"""

    text: str
    """Vocabulary 無しで起こした文字。"""

    starts: list[float]
    """text の 1 文字ごとの、区切りの先頭からの始まりの時刻（秒）。長さは text と同じ。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class Sentence:
    """応答の sentences の 1 つの文の文字と始まりの時刻。"""

    text: str
    """文の文字。"""

    start_sec: float
    """音声の先頭からの、文の最初の文字の始まりの時刻（秒）。"""


def list_sentences(text: str, times: CharTimes, offset_sec: float) -> list[Sentence]:
    """区切り 1 つの Vocabulary で起こした文字を文に区切り、文の最初の文字の時刻に区切りの始まりを加算して文の始まりにする。"""
    # 1. text の文字ごとに、Vocabulary 無しの文字の位置を決める
    positions = _map_positions(text, times.text)

    # 2. 文末の文字か末尾の文字までを 1 文にし、空白だけの文を除く
    sentences: list[Sentence] = []
    begin = 0
    for index, char in enumerate(text):
        if char in SENTENCE_ENDS or index == len(text) - 1:
            chunk = text[begin : index + 1]
            if chunk.strip():
                first = begin + (len(chunk) - len(chunk.lstrip()))
                start = _start_of(positions[first], times)
                sentences.append(Sentence(text=chunk, start_sec=offset_sec + start))
            begin = index + 1
    return sentences


def _map_positions(text: str, reference: str) -> list[int | None]:
    """text の文字ごとに、reference の対応する文字の位置を返却する（対応しなければ None）。"""
    positions: list[int | None] = [None] * len(text)
    matcher = difflib.SequenceMatcher(None, reference, text, autojunk=False)
    for tag, ref_start, _ref_end, text_start, text_end in matcher.get_opcodes():
        for offset in range(text_end - text_start):
            # 一致した範囲: 同じ位置の文字
            if tag == "equal":
                positions[text_start + offset] = ref_start + offset
            # 置き換え・挿入された範囲: reference の置き換わった範囲の先頭の文字（末尾より後ろなら位置を持たない）
            elif ref_start < len(reference):
                positions[text_start + offset] = ref_start
    return positions


def _start_of(position: int | None, times: CharTimes) -> float:
    """文の最初の文字の、区切りの先頭からの始まりの時刻を返却する。"""
    # 時刻が 1 つも無い: 区切りの始まり
    if not times.starts:
        return 0.0
    # 位置を持たない: 最後の文字の時刻
    if position is None:
        return times.starts[-1]
    return times.starts[position]
