"""features/transcription/service.py（transcribe）の単体テスト。"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable

    from voice_paste.features.transcription.types import AudioPiece, EngineOutput
    from voice_paste.shared.types import TranscriptionOptions

AUDIO_PATH = Path("recording.wav")


def _output(segments: list[str]) -> EngineOutput:
    """区間の文字を、始まりの時刻を持たない行にもした EngineOutput を作る。"""
    from voice_paste.features.transcription.types import EngineOutput
    from voice_paste.shared.types import TranscriptLine

    return EngineOutput(
        segments=segments, timed=[TranscriptLine(text=text, start_sec=None) for text in segments]
    )


def _engine_returning(output: EngineOutput) -> Callable[..., EngineOutput]:
    """決まった EngineOutput を返却するエンジンを作る。"""

    def engine(
        audio_path: Path,
        on_progress: Callable[[float, float], None] | None = None,
        *,
        hint: str | None = None,
        allow_focus: bool = False,
    ) -> EngineOutput:
        """区間ごとの文字と行を返却する。"""
        return output

    return engine


def _no_hint() -> str | None:
    """手がかりを返さない get_hint。"""
    return None


def _no_split(audio_path: Path, options: TranscriptionOptions, out_dir: Path) -> list[AudioPiece]:
    """呼ばれたらテストを落とす split_audio（オプションを指定しないテストで使用する）。"""
    msg = "オプションを指定していないのに音声を区切った"
    raise AssertionError(msg)


# === transcribe ===


def test_transcribe() -> None:
    """区間を改行でつなぐ（正常系）。"""
    from voice_paste.features.transcription.service import transcribe
    from voice_paste.features.transcription.types import EngineOutput
    from voice_paste.shared.types import Transcript, TranscriptLine

    # 準備
    engine = _engine_returning(
        EngineOutput(
            segments=["今日は", "晴れ"],
            timed=[
                TranscriptLine(text="今日は", start_sec=0.0),
                TranscriptLine(text="晴れ", start_sec=1.2),
            ],
        )
    )

    # 実行
    result = transcribe(AUDIO_PATH, engine=engine, get_hint=_no_hint, split_audio=_no_split)

    # 検証
    assert result == Transcript(
        text="今日は\n晴れ",
        lines=[
            TranscriptLine(text="今日は", start_sec=0.0),
            TranscriptLine(text="晴れ", start_sec=1.2),
        ],
    )


def test_transcribe_when_empty() -> None:
    """区間が無ければ空文字を返す（正常系）。"""
    from voice_paste.features.transcription.service import transcribe

    # 準備
    engine = _engine_returning(_output([]))

    # 実行
    result = transcribe(AUDIO_PATH, engine=engine, get_hint=_no_hint, split_audio=_no_split)

    # 検証
    assert result.text == ""


def test_transcribe_when_engine_failed() -> None:
    """エンジンの失敗を TranscriptionError にする（異常系）。"""
    from voice_paste.features.transcription.service import transcribe
    from voice_paste.shared.errors import EngineError, TranscriptionError

    # 準備
    failure = EngineError("文字起こしワーカーが落ちた")

    def engine(
        audio_path: Path,
        on_progress: Callable[[float, float], None] | None = None,
        *,
        hint: str | None = None,
        allow_focus: bool = False,
    ) -> EngineOutput:
        """EngineError を送出する。"""
        raise failure

    # 実行・検証
    with pytest.raises(TranscriptionError, match="文字起こしワーカーが落ちた") as exc_info:
        transcribe(AUDIO_PATH, engine=engine, get_hint=_no_hint, split_audio=_no_split)
    assert exc_info.value.__cause__ is failure


def test_transcribe_when_blank_segment() -> None:
    """区間の前後の空白と空白だけの区間を除く（正常系）。"""
    from voice_paste.features.transcription.service import transcribe

    # 準備
    engine = _engine_returning(_output([" 今日は ", "  ", "晴れ"]))

    # 実行
    result = transcribe(AUDIO_PATH, engine=engine, get_hint=_no_hint, split_audio=_no_split)

    # 検証
    assert result.text == "今日は\n晴れ"
    assert [line.text for line in result.lines] == ["今日は", "晴れ"]


def test_transcribe_when_hint() -> None:
    """今の手がかりをエンジンに渡す（正常系）。"""
    from voice_paste.features.transcription.service import transcribe

    # 準備
    engine = MagicMock(return_value=_output(["今日は"]))

    # 実行
    transcribe(
        AUDIO_PATH, engine=engine, get_hint=lambda: "voice-paste、Whisper", split_audio=_no_split
    )

    # 検証
    engine.assert_called_once()
    assert engine.call_args.kwargs["hint"] == "voice-paste、Whisper"


def test_transcribe_when_no_hint() -> None:
    """手がかりが無ければ渡さない（正常系）。"""
    from voice_paste.features.transcription.service import transcribe

    # 準備
    engine = MagicMock(return_value=_output(["今日は"]))

    # 実行
    transcribe(AUDIO_PATH, engine=engine, get_hint=_no_hint, split_audio=_no_split)

    # 検証
    engine.assert_called_once()
    assert engine.call_args.kwargs["hint"] is None


# === transcribe（話者分離・改行） ===


def _piece(name: str, speaker: int | None, *, starts_line: bool, start_sec: float = 0.0) -> object:
    """区切った音声を作る（パスは名前だけ。エンジンを差し替えるため実物を作らない）。"""
    from voice_paste.features.transcription.types import AudioPiece

    return AudioPiece(
        path=Path(name), speaker=speaker, starts_line=starts_line, start_sec=start_sec
    )


def _split_returning(pieces: list[object]) -> MagicMock:
    """決まった区切った音声を返す split_audio を作る。"""
    return MagicMock(return_value=pieces)


def test_transcribe_when_diarize_and_line_breaks() -> None:
    """話者のラベルと無音の位置の改行でつなぐ（正常系）。"""
    from voice_paste.features.transcription.service import transcribe
    from voice_paste.shared.types import Transcript, TranscriptionOptions, TranscriptLine

    # 準備
    split_audio = _split_returning(
        [
            _piece("piece_000.wav", 1, starts_line=False, start_sec=0.0),
            _piece("piece_001.wav", 1, starts_line=True, start_sec=2.5),
            _piece("piece_002.wav", 0, starts_line=True, start_sec=4.0),
        ]
    )
    engine = MagicMock(
        side_effect=[_output(["今日は", "晴れ"]), _output(["帰ろう"]), _output(["はい"])]
    )
    options = TranscriptionOptions(diarize=True, line_breaks=True)

    # 実行
    result = transcribe(
        AUDIO_PATH, None, options, engine=engine, get_hint=_no_hint, split_audio=split_audio
    )

    # 検証
    assert result == Transcript(
        text="話者A: 今日は晴れ\n帰ろう\n話者B: はい",
        lines=[
            TranscriptLine(text="話者A: 今日は晴れ", start_sec=0.0),
            TranscriptLine(text="帰ろう", start_sec=2.5),
            TranscriptLine(text="話者B: はい", start_sec=4.0),
        ],
        line_start_source="cut",
    )
    assert [call.args[0] for call in engine.call_args_list] == [
        Path("piece_000.wav"),
        Path("piece_001.wav"),
        Path("piece_002.wav"),
    ]


def test_transcribe_when_line_breaks_only() -> None:
    """改行だけならラベルを付けない（正常系）。"""
    from voice_paste.features.transcription.service import transcribe
    from voice_paste.shared.types import TranscriptionOptions

    # 準備
    split_audio = _split_returning(
        [
            _piece("piece_000.wav", None, starts_line=False),
            _piece("piece_001.wav", None, starts_line=True),
        ]
    )
    engine = MagicMock(side_effect=[_output(["今日は"]), _output(["晴れ"])])
    options = TranscriptionOptions(diarize=False, line_breaks=True)

    # 実行
    result = transcribe(
        AUDIO_PATH, None, options, engine=engine, get_hint=_no_hint, split_audio=split_audio
    )

    # 検証
    assert result.text == "今日は\n晴れ"


def test_transcribe_when_no_option() -> None:
    """指定が無ければ区切らない（正常系）。"""
    from voice_paste.features.transcription.service import transcribe
    from voice_paste.shared.types import TranscriptionOptions

    # 準備
    split_audio = MagicMock()
    engine = MagicMock(return_value=_output(["今日は", "晴れ"]))
    options = TranscriptionOptions(diarize=False, line_breaks=False)

    # 実行
    result = transcribe(
        AUDIO_PATH, None, options, engine=engine, get_hint=_no_hint, split_audio=split_audio
    )

    # 検証
    assert result.text == "今日は\n晴れ"
    split_audio.assert_not_called()
    engine.assert_called_once()
    assert engine.call_args.args[0] == AUDIO_PATH


def test_transcribe_when_split_failed() -> None:
    """話者分離の失敗を TranscriptionError にする（異常系）。"""
    from voice_paste.features.transcription.service import transcribe
    from voice_paste.shared.errors import EngineError, TranscriptionError
    from voice_paste.shared.types import TranscriptionOptions

    # 準備
    split_audio = MagicMock(
        side_effect=EngineError("話者分離のモデルを読み込めません: 取得できない")
    )
    engine = MagicMock()
    options = TranscriptionOptions(diarize=True, line_breaks=False)

    # 実行・検証
    with pytest.raises(TranscriptionError, match="話者分離のモデルを読み込めません"):
        transcribe(
            AUDIO_PATH, None, options, engine=engine, get_hint=_no_hint, split_audio=split_audio
        )
    engine.assert_not_called()


def test_transcribe_when_empty_piece() -> None:
    """文字が空の区切った音声を飛ばし、進みを通知する（正常系）。"""
    from voice_paste.features.transcription.service import transcribe
    from voice_paste.shared.types import TranscriptionOptions

    # 準備
    split_audio = _split_returning(
        [
            _piece("piece_000.wav", 0, starts_line=False),
            _piece("piece_001.wav", 1, starts_line=True),
            _piece("piece_002.wav", 0, starts_line=True),
        ]
    )
    engine = MagicMock(side_effect=[_output(["はい"]), _output([" "]), _output(["そうです"])])
    on_progress = MagicMock()
    options = TranscriptionOptions(diarize=True, line_breaks=False)

    # 実行
    result = transcribe(
        AUDIO_PATH, on_progress, options, engine=engine, get_hint=_no_hint, split_audio=split_audio
    )

    # 検証
    assert result.text == "話者A: はい\nそうです"
    assert [call.args for call in on_progress.call_args_list] == [(1, 3), (2, 3), (3, 3)]


# === transcribe（音声の出所） ===


def test_transcribe_when_microphone() -> None:
    """マイクの録音はフォーカスモードを適用してよい（正常系）。"""
    from voice_paste.features.transcription.service import transcribe

    # 準備
    engine = MagicMock(return_value=_output(["今日は"]))

    # 実行
    result = transcribe(
        AUDIO_PATH,
        None,
        None,
        "microphone",
        engine=engine,
        get_hint=_no_hint,
        split_audio=_no_split,
    )

    # 検証
    engine.assert_called_once()
    assert engine.call_args.kwargs["allow_focus"] is True
    assert result.line_start_source == "engine"


def test_transcribe_when_file() -> None:
    """音声ファイルはフォーカスモードを適用しない（正常系）。"""
    from voice_paste.features.transcription.service import transcribe

    # 準備
    engine = MagicMock(return_value=_output(["今日は"]))

    # 実行
    transcribe(AUDIO_PATH, engine=engine, get_hint=_no_hint, split_audio=_no_split)

    # 検証
    engine.assert_called_once()
    assert engine.call_args.kwargs["allow_focus"] is False


def test_transcribe_when_microphone_and_diarize() -> None:
    """話者分離を指定した録音はフォーカスモードを適用しない（正常系）。"""
    from voice_paste.features.transcription.service import transcribe
    from voice_paste.shared.types import TranscriptionOptions

    # 準備
    split_audio = _split_returning(
        [
            _piece("piece_000.wav", 0, starts_line=False),
            _piece("piece_001.wav", 1, starts_line=True),
        ]
    )
    engine = MagicMock(side_effect=[_output(["今日は"]), _output(["晴れ"])])
    options = TranscriptionOptions(diarize=True, line_breaks=False)

    # 実行
    result = transcribe(
        AUDIO_PATH,
        None,
        options,
        "microphone",
        engine=engine,
        get_hint=_no_hint,
        split_audio=split_audio,
    )

    # 検証
    assert [call.kwargs["allow_focus"] for call in engine.call_args_list] == [False, False]
    assert result.line_start_source == "cut"


def test_transcribe_when_microphone_and_line_breaks() -> None:
    """改行だけの録音はフォーカスモードを適用してよい（正常系）。"""
    from voice_paste.features.transcription.service import transcribe
    from voice_paste.shared.types import TranscriptionOptions

    # 準備
    split_audio = _split_returning(
        [
            _piece("piece_000.wav", None, starts_line=False),
            _piece("piece_001.wav", None, starts_line=True),
        ]
    )
    engine = MagicMock(side_effect=[_output(["今日は"]), _output(["晴れ"])])
    options = TranscriptionOptions(diarize=False, line_breaks=True)

    # 実行
    transcribe(
        AUDIO_PATH,
        None,
        options,
        "microphone",
        engine=engine,
        get_hint=_no_hint,
        split_audio=split_audio,
    )

    # 検証
    assert [call.kwargs["allow_focus"] for call in engine.call_args_list] == [True, True]
