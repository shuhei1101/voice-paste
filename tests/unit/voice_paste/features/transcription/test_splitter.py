"""features/transcription/splitter.py（split_audio・plan_pieces・find_silences）の単体テスト。

音声の読み込み・話し声の判定・話者分離は偽物に差し替える。話し声の判定は、窓の音の平均が
0.5 以上なら話し声の確率 0.9、それ以外は 0.1 を返す（音の値で話し声の区間を決める）。
"""

from __future__ import annotations

import wave
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import numpy as np
import pytest

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

SAMPLE_RATE = 16000
"""区切りが受ける音のサンプルレート。"""

WINDOW_SEC = 512 / SAMPLE_RATE
"""話し声の判定の 1 窓の秒（VAD_WINDOW / 16000）。"""

WINDOW_TOLERANCE_SEC = 0.04
"""無音の境目の許容差（窓の長さ 32 ms の誤差の範囲）。"""


def _audio(*spans: tuple[float, float]) -> np.ndarray:
    """(秒, 値) を順につないだ 16 kHz の float32 の音を作る。値 1.0 は話し声、0.0 は無音として判定される。"""
    return np.concatenate(
        [np.full(round(seconds * SAMPLE_RATE), value, dtype=np.float32) for seconds, value in spans]
    )


def _probabilities(*spans: tuple[float, float]) -> list[float]:
    """(秒, 確率) を順につないだ窓ごとの話し声の確率の並びを作る。"""
    return [
        probability for seconds, probability in spans for _ in range(round(seconds / WINDOW_SEC))
    ]


def _speech_detector() -> Callable[[np.ndarray], float]:
    """窓の音の平均が 0.5 以上なら 0.9、それ以外は 0.1 を返す話し声の判定を作る。"""

    def detect(window: np.ndarray) -> float:
        """窓の話し声の確率を返す。"""
        return 0.9 if float(window.mean()) >= 0.5 else 0.1

    return detect


def _wav_seconds(path: Path) -> float:
    """WAV の長さ（秒）を読む。"""
    with wave.open(str(path), "rb") as reader:
        return reader.getnframes() / reader.getframerate()


# === split_audio ===


def test_split_audio_when_diarize(tmp_path: Path) -> None:
    """話者の変わり目で区切る（正常系）。"""
    from voice_paste.features.transcription.splitter import split_audio

    from voice_paste.shared.types import SpeakerTurn, TranscriptionOptions

    # 準備
    load_audio = MagicMock(return_value=_audio((3.0, 0.0)))
    create_speech_detector = MagicMock()
    diarize = MagicMock(
        return_value=[
            SpeakerTurn(start=0.0, end=1.5, speaker=0),
            SpeakerTurn(start=1.5, end=3.0, speaker=1),
        ]
    )
    options = TranscriptionOptions(diarize=True, line_breaks=False)

    # 実行
    pieces = split_audio(
        tmp_path / "recording.wav",
        options,
        tmp_path,
        load_audio=load_audio,
        create_speech_detector=create_speech_detector,
        diarize=diarize,
        get_min_silence_sec=lambda: 1.0,
    )

    # 検証
    assert [piece.speaker for piece in pieces] == [0, 1]
    assert [piece.starts_line for piece in pieces] == [False, True]
    assert [piece.start_sec for piece in pieces] == [0.0, 1.5]
    assert [_wav_seconds(piece.path) for piece in pieces] == [1.5, 1.5]
    create_speech_detector.assert_not_called()


def test_split_audio_when_line_breaks(tmp_path: Path) -> None:
    """無音の位置で区切る（正常系）。"""
    from voice_paste.features.transcription.splitter import split_audio

    from voice_paste.shared.types import TranscriptionOptions

    # 準備
    load_audio = MagicMock(return_value=_audio((1.0, 1.0), (1.2, 0.0), (0.8, 1.0)))
    diarize = MagicMock()
    options = TranscriptionOptions(diarize=False, line_breaks=True)

    # 実行
    pieces = split_audio(
        tmp_path / "recording.wav",
        options,
        tmp_path,
        load_audio=load_audio,
        create_speech_detector=_speech_detector,
        diarize=diarize,
        get_min_silence_sec=lambda: 1.0,
    )

    # 検証
    assert [piece.speaker for piece in pieces] == [None, None]
    assert [piece.starts_line for piece in pieces] == [False, True]
    diarize.assert_not_called()


def test_split_audio_when_short_silence(tmp_path: Path) -> None:
    """改行する長さに満たない無音では区切らない（正常系）。"""
    from voice_paste.features.transcription.splitter import split_audio

    from voice_paste.shared.types import TranscriptionOptions

    # 準備
    load_audio = MagicMock(return_value=_audio((1.0, 1.0), (0.6, 0.0), (1.4, 1.0)))
    options = TranscriptionOptions(diarize=False, line_breaks=True)

    # 実行
    pieces = split_audio(
        tmp_path / "recording.wav",
        options,
        tmp_path,
        load_audio=load_audio,
        create_speech_detector=_speech_detector,
        diarize=MagicMock(),
        get_min_silence_sec=lambda: 1.0,
    )

    # 検証
    assert len(pieces) == 1


def test_split_audio_when_diarize_failed(tmp_path: Path) -> None:
    """話者分離の失敗をそのまま送出する（異常系）。"""
    from voice_paste.features.transcription.splitter import split_audio

    from voice_paste.shared.errors import EngineError
    from voice_paste.shared.types import TranscriptionOptions

    # 準備
    load_audio = MagicMock(return_value=_audio((3.0, 0.0)))
    diarize = MagicMock(side_effect=EngineError("話者分離のモデルを読み込めません: 取得できない"))
    options = TranscriptionOptions(diarize=True, line_breaks=False)

    # 実行・検証
    with pytest.raises(EngineError, match="話者分離のモデルを読み込めません"):
        split_audio(
            tmp_path / "recording.wav",
            options,
            tmp_path,
            load_audio=load_audio,
            create_speech_detector=_speech_detector,
            diarize=diarize,
            get_min_silence_sec=lambda: 1.0,
        )
    assert list(tmp_path.glob("piece_*.wav")) == []


# === plan_pieces ===


def test_plan_pieces_when_overlap() -> None:
    """重なった時間は後に始まった話者にする（正常系）。"""
    from voice_paste.features.transcription.splitter import PiecePlan, plan_pieces

    from voice_paste.shared.types import SpeakerTurn

    # 準備
    turns = [SpeakerTurn(start=0.0, end=2.5, speaker=0), SpeakerTurn(start=2.0, end=4.0, speaker=1)]

    # 実行
    plans = plan_pieces(4.0, turns, [])

    # 検証
    assert plans == [
        PiecePlan(start=0.0, end=2.0, speaker=0, starts_line=False),
        PiecePlan(start=2.0, end=4.0, speaker=1, starts_line=True),
    ]


def test_plan_pieces_when_gap() -> None:
    """話者のいない時間は前の話者にする（正常系）。"""
    from voice_paste.features.transcription.splitter import PiecePlan, plan_pieces

    from voice_paste.shared.types import SpeakerTurn

    # 準備
    turns = [SpeakerTurn(start=0.5, end=2.0, speaker=0), SpeakerTurn(start=3.0, end=5.0, speaker=1)]

    # 実行
    plans = plan_pieces(5.0, turns, [])

    # 検証
    assert plans == [
        PiecePlan(start=0.0, end=3.0, speaker=0, starts_line=False),
        PiecePlan(start=3.0, end=5.0, speaker=1, starts_line=True),
    ]


def test_plan_pieces_when_short_turn() -> None:
    """MIN_PIECE_SEC より短い区切りを前へまとめ、MIN_PIECE_SEC 以上の相づちは残す（正常系）。"""
    from voice_paste.features.transcription.splitter import PiecePlan, plan_pieces

    from voice_paste.shared.types import SpeakerTurn

    # 準備
    turns = [
        SpeakerTurn(start=0.0, end=2.0, speaker=0),
        SpeakerTurn(start=2.0, end=2.1, speaker=1),
        SpeakerTurn(start=2.1, end=4.0, speaker=0),
        SpeakerTurn(start=4.0, end=4.5, speaker=1),
        SpeakerTurn(start=4.5, end=6.0, speaker=0),
    ]

    # 実行
    plans = plan_pieces(6.0, turns, [])

    # 検証
    assert plans == [
        PiecePlan(start=0.0, end=4.0, speaker=0, starts_line=False),
        PiecePlan(start=4.0, end=4.5, speaker=1, starts_line=True),
        PiecePlan(start=4.5, end=6.0, speaker=0, starts_line=True),
    ]


def test_plan_pieces_when_silence() -> None:
    """無音の中点で切り、同じ話者のまま行を改める（正常系）。"""
    from voice_paste.features.transcription.splitter import PiecePlan, plan_pieces

    from voice_paste.shared.types import SpeakerTurn

    # 準備
    turns = [SpeakerTurn(start=0.0, end=5.0, speaker=0)]

    # 実行
    plans = plan_pieces(5.0, turns, [(2.0, 3.0)])

    # 検証
    assert plans == [
        PiecePlan(start=0.0, end=2.5, speaker=0, starts_line=False),
        PiecePlan(start=2.5, end=5.0, speaker=0, starts_line=True),
    ]


def test_plan_pieces_when_no_turn() -> None:
    """話者の範囲が空なら全体を話者 0 にする（正常系）。"""
    from voice_paste.features.transcription.splitter import PiecePlan, plan_pieces

    # 実行
    plans = plan_pieces(3.0, [], [])

    # 検証
    assert plans == [PiecePlan(start=0.0, end=3.0, speaker=0, starts_line=False)]


def test_plan_pieces_when_no_diarize() -> None:
    """話者分離を指定していなければ話者を None にする（正常系）。"""
    from voice_paste.features.transcription.splitter import PiecePlan, plan_pieces

    # 実行
    plans = plan_pieces(3.0, None, [])

    # 検証
    assert plans == [PiecePlan(start=0.0, end=3.0, speaker=None, starts_line=False)]


# === find_silences ===


def test_find_silences() -> None:
    """話し声に挟まれた長い無音を返却する（正常系）。"""
    from voice_paste.features.transcription.splitter import find_silences

    # 準備
    probabilities = _probabilities((1.0, 0.9), (1.2, 0.1), (0.8, 0.9))

    # 実行
    silences = find_silences(probabilities, 1.0)

    # 検証
    assert silences == [
        (pytest.approx(1.0, abs=WINDOW_TOLERANCE_SEC), pytest.approx(2.2, abs=WINDOW_TOLERANCE_SEC))
    ]


def test_find_silences_when_short() -> None:
    """min_silence_sec 未満の無音は返却しない（正常系）。"""
    from voice_paste.features.transcription.splitter import find_silences

    # 準備
    probabilities = _probabilities((1.0, 0.9), (0.6, 0.1), (1.0, 0.9))

    # 実行
    silences = find_silences(probabilities, 1.0)

    # 検証
    assert silences == []


def test_find_silences_when_edges() -> None:
    """先頭と末尾の無音は返却しない（正常系）。"""
    from voice_paste.features.transcription.splitter import find_silences

    # 準備
    probabilities = _probabilities((2.0, 0.1), (1.0, 0.9), (2.0, 0.1))

    # 実行
    silences = find_silences(probabilities, 1.0)

    # 検証
    assert silences == []


def test_find_silences_when_hysteresis() -> None:
    """NEG_THRESHOLD 以上の確率では話し声を出ない（正常系）。"""
    from voice_paste.features.transcription.splitter import find_silences

    # 準備
    probabilities = _probabilities((1.0, 0.9), (1.5, 0.4), (1.0, 0.9))

    # 実行
    silences = find_silences(probabilities, 1.0)

    # 検証
    assert silences == []
