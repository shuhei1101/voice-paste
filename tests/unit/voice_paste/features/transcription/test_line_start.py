"""features/transcription/line_start.py（align_line_starts・list_speech_spans・snap_line_starts・snap_engine_line_starts）の単体テスト。

音声の読み込みと話し声の判定は偽物に差し替える。話し声の判定は、窓の音の平均を話し声の確率として返す
（音の値で話し声の範囲を決める）。
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import numpy as np
import pytest

if TYPE_CHECKING:
    from collections.abc import Callable

SAMPLE_RATE = 16000
"""行の始まりの合わせが受ける音のサンプルレート。"""

WINDOW_SEC = 512 / SAMPLE_RATE
"""話し声の判定の 1 窓の秒（VAD_WINDOW / 16000）。"""

WINDOW_TOLERANCE_SEC = 0.04
"""話し声の範囲の境目の許容差（窓の長さ 32 ms の誤差の範囲）。"""


def _audio(*spans: tuple[float, float]) -> np.ndarray:
    """(秒, 値) を順につないだ 16 kHz の float32 の音を作る。値は話し声の判定が返す確率になる。"""
    return np.concatenate(
        [np.full(round(seconds * SAMPLE_RATE), value, dtype=np.float32) for seconds, value in spans]
    )


def _probabilities(*spans: tuple[float, float]) -> list[float]:
    """(秒, 確率) を順につないだ窓ごとの話し声の確率の並びを作る。"""
    return [
        probability for seconds, probability in spans for _ in range(round(seconds / WINDOW_SEC))
    ]


def _speech_detector() -> Callable[[np.ndarray], float]:
    """窓の音の平均を話し声の確率として返す話し声の判定を作る。"""

    def detect(window: np.ndarray) -> float:
        """窓の話し声の確率を返す。"""
        return float(window.mean())

    return detect


# === align_line_starts ===


def test_align_line_starts() -> None:
    """無音の中で始まる行だけを話し声の始まりへ合わせる（正常系）。"""
    from voice_paste.features.transcription.line_start import align_line_starts
    from voice_paste.shared.types import Transcript, TranscriptLine

    # 準備（5 秒の音声。1.5–2.5 秒・3.0–4.5 秒が話し声）
    audio = _audio((1.5, 0.1), (1.0, 0.9), (0.5, 0.1), (1.5, 0.9), (0.5, 0.1))
    load_audio = MagicMock(return_value=audio)
    create_speech_detector = MagicMock(side_effect=_speech_detector)
    lines = [
        TranscriptLine(text="無音の中で始まる", start_sec=1.0),
        TranscriptLine(text="話し声の中で始まる", start_sec=3.8),
    ]

    # 実行
    result = align_line_starts(
        Path("audio.wav"),
        Transcript(text="", lines=lines),
        load_audio=load_audio,
        create_speech_detector=create_speech_detector,
    )

    # 検証
    assert [line.text for line in result] == ["無音の中で始まる", "話し声の中で始まる"]
    assert result[0].start_sec == pytest.approx(1.5, abs=WINDOW_TOLERANCE_SEC)
    assert result[1].start_sec == pytest.approx(3.8)
    load_audio.assert_called_once_with(Path("audio.wav"))


def test_align_line_starts_when_no_time() -> None:
    """始まりの時刻が無ければ音声を読み込まない（正常系）。"""
    from voice_paste.features.transcription.line_start import align_line_starts
    from voice_paste.shared.types import Transcript, TranscriptLine

    # 準備
    load_audio = MagicMock()
    create_speech_detector = MagicMock()
    lines = [
        TranscriptLine(text="1 行目", start_sec=None),
        TranscriptLine(text="2 行目", start_sec=None),
    ]

    # 実行
    result = align_line_starts(
        Path("audio.wav"),
        Transcript(text="", lines=lines),
        load_audio=load_audio,
        create_speech_detector=create_speech_detector,
    )

    # 検証
    assert result == lines
    load_audio.assert_not_called()
    create_speech_detector.assert_not_called()


def test_align_line_starts_when_engine() -> None:
    """エンジンの時刻の行は直前の話し声へ合わせる（正常系）。"""
    from voice_paste.features.transcription.line_start import align_line_starts
    from voice_paste.shared.types import Transcript, TranscriptLine

    # 準備（5 秒の音声。1.0–1.4 秒・3.0–4.5 秒が話し声）
    audio = _audio((1.0, 0.1), (0.4, 0.9), (1.6, 0.1), (1.5, 0.9), (0.5, 0.1))
    transcript = Transcript(
        text="行", lines=[TranscriptLine(text="行", start_sec=1.3)], line_start_source="engine"
    )

    # 実行
    result = align_line_starts(
        Path("audio.wav"),
        transcript,
        load_audio=MagicMock(return_value=audio),
        create_speech_detector=MagicMock(side_effect=_speech_detector),
    )

    # 検証
    assert len(result) == 1
    assert result[0].start_sec == pytest.approx(1.0, abs=WINDOW_TOLERANCE_SEC)


def test_align_line_starts_when_cut() -> None:
    """区切った位置の行は直前の話し声へ合わせない（正常系）。"""
    from voice_paste.features.transcription.line_start import align_line_starts
    from voice_paste.shared.types import Transcript, TranscriptLine

    # 準備（5 秒の音声。1.0–1.4 秒・3.0–4.5 秒が話し声）
    audio = _audio((1.0, 0.1), (0.4, 0.9), (1.6, 0.1), (1.5, 0.9), (0.5, 0.1))
    transcript = Transcript(
        text="行", lines=[TranscriptLine(text="行", start_sec=1.3)], line_start_source="cut"
    )

    # 実行
    result = align_line_starts(
        Path("audio.wav"),
        transcript,
        load_audio=MagicMock(return_value=audio),
        create_speech_detector=MagicMock(side_effect=_speech_detector),
    )

    # 検証
    assert len(result) == 1
    assert result[0].start_sec == pytest.approx(3.0, abs=WINDOW_TOLERANCE_SEC)


# === list_speech_spans ===


def test_list_speech_spans() -> None:
    """閾値以上の窓の続きを話し声の範囲にする（正常系）。"""
    from voice_paste.features.transcription.line_start import list_speech_spans

    # 準備（1.0–2.0 秒が 0.9、3.0–4.0 秒が 0.6）
    probabilities = _probabilities((1.0, 0.1), (1.0, 0.9), (1.0, 0.1), (1.0, 0.6))

    # 実行
    spans = list_speech_spans(probabilities)

    # 検証
    assert len(spans) == 2
    assert spans[0] == pytest.approx((1.0, 2.0), abs=WINDOW_TOLERANCE_SEC)
    assert spans[1] == pytest.approx((3.0, 4.0), abs=WINDOW_TOLERANCE_SEC)


def test_list_speech_spans_when_silent() -> None:
    """話し声が無ければ空（正常系）。"""
    from voice_paste.features.transcription.line_start import list_speech_spans

    # 実行（全ての窓が SPEECH_THRESHOLD 未満）
    spans = list_speech_spans(_probabilities((2.0, 0.4)))

    # 検証
    assert spans == []


# === snap_line_starts ===


def test_snap_line_starts_when_silence() -> None:
    """無音の中で始まる行を次の話し声の始まりへ合わせる（正常系）。"""
    from voice_paste.features.transcription.line_start import snap_line_starts
    from voice_paste.shared.types import TranscriptLine

    # 実行
    result = snap_line_starts([TranscriptLine(text="行", start_sec=0.5)], [(2.0, 4.0)])

    # 検証
    assert result == [TranscriptLine(text="行", start_sec=2.0)]


def test_snap_line_starts_when_in_speech() -> None:
    """話し声の中で始まる行は合わせない（正常系）。"""
    from voice_paste.features.transcription.line_start import snap_line_starts
    from voice_paste.shared.types import TranscriptLine

    # 実行
    result = snap_line_starts([TranscriptLine(text="行", start_sec=3.0)], [(2.0, 4.0), (5.0, 6.0)])

    # 検証
    assert result == [TranscriptLine(text="行", start_sec=3.0)]


def test_snap_line_starts_when_speech_tail() -> None:
    """話し声の末尾で始まる行を次の話し声の始まりへ合わせる（正常系）。"""
    from voice_paste.features.transcription.line_start import snap_line_starts
    from voice_paste.shared.types import TranscriptLine

    # 実行（話し声の終了の 0.3 秒前で始まる行）
    result = snap_line_starts([TranscriptLine(text="行", start_sec=3.7)], [(2.0, 4.0), (5.0, 6.0)])

    # 検証
    assert result == [TranscriptLine(text="行", start_sec=5.0)]


def test_snap_line_starts_when_far() -> None:
    """幅の外の話し声へは合わせない（正常系）。"""
    from voice_paste.features.transcription.line_start import snap_line_starts
    from voice_paste.shared.types import TranscriptLine

    # 実行（次の話し声まで 4.0 秒）
    result = snap_line_starts([TranscriptLine(text="行", start_sec=1.0)], [(5.0, 6.0)])

    # 検証
    assert result == [TranscriptLine(text="行", start_sec=1.0)]


def test_snap_line_starts_when_none() -> None:
    """始まりが無い行はそのまま（正常系）。"""
    from voice_paste.features.transcription.line_start import snap_line_starts
    from voice_paste.shared.types import TranscriptLine

    # 実行
    result = snap_line_starts([TranscriptLine(text="行", start_sec=None)], [(2.0, 4.0)])

    # 検証
    assert result == [TranscriptLine(text="行", start_sec=None)]


# === snap_engine_line_starts ===


def test_snap_engine_line_starts_when_late() -> None:
    """話し始めより遅れた行を直前の話し声へ合わせる（正常系）。"""
    from voice_paste.features.transcription.line_start import snap_engine_line_starts
    from voice_paste.shared.types import TranscriptLine

    # 実行
    result = snap_engine_line_starts(
        [TranscriptLine(text="行", start_sec=1.3)], [(1.0, 1.4), (3.0, 5.0)]
    )

    # 検証
    assert [line.start_sec for line in result] == [1.0]


def test_snap_engine_line_starts_when_taken() -> None:
    """前の行が始まりにした話し声へは合わせない（正常系）。"""
    from voice_paste.features.transcription.line_start import snap_engine_line_starts
    from voice_paste.shared.types import TranscriptLine

    # 実行
    result = snap_engine_line_starts(
        [TranscriptLine(text="行", start_sec=1.3), TranscriptLine(text="行", start_sec=1.35)],
        [(1.0, 1.4), (2.5, 4.0)],
    )

    # 検証
    assert [line.start_sec for line in result] == [1.0, 2.5]


def test_snap_engine_line_starts_when_short_gap() -> None:
    """短い途切れを話し始めにしない（正常系）。"""
    from voice_paste.features.transcription.line_start import snap_engine_line_starts
    from voice_paste.shared.types import TranscriptLine

    # 実行
    result = snap_engine_line_starts(
        [TranscriptLine(text="行", start_sec=3.8)], [(2.5, 3.4), (3.45, 5.0)]
    )

    # 検証
    assert [line.start_sec for line in result] == [3.8]


def test_snap_engine_line_starts_when_silence() -> None:
    """直前に話し声が無ければ次の話し声へ合わせる（正常系）。"""
    from voice_paste.features.transcription.line_start import snap_engine_line_starts
    from voice_paste.shared.types import TranscriptLine

    # 実行
    result = snap_engine_line_starts([TranscriptLine(text="行", start_sec=0.5)], [(2.0, 4.0)])

    # 検証
    assert [line.start_sec for line in result] == [2.0]


def test_snap_engine_line_starts_when_none() -> None:
    """始まりが無い行はそのままにし、前の行の比較に使用しない（正常系）。"""
    from voice_paste.features.transcription.line_start import snap_engine_line_starts
    from voice_paste.shared.types import TranscriptLine

    # 実行
    result = snap_engine_line_starts(
        [
            TranscriptLine(text="行", start_sec=1.3),
            TranscriptLine(text="行", start_sec=None),
            TranscriptLine(text="行", start_sec=1.35),
        ],
        [(1.0, 1.4), (2.5, 4.0)],
    )

    # 検証
    assert [line.start_sec for line in result] == [1.0, None, 2.5]
