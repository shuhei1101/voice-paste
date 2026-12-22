"""feature の間を渡る型。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Literal, Protocol

if TYPE_CHECKING:
    from datetime import datetime

    import numpy as np

type ProgressFn = Callable[[float, float], None]
"""文字起こしの区間の終わりの時刻と録音の長さ（秒）を知らせる関数。"""

type EnterModifier = Literal["ctrl", "alt", "shift"]
"""貼り付けて送信が Enter と一緒に押す修飾キー。出力先の設定と integrations/keyboard が使う。"""

type AudioSource = Literal["microphone", "file"]
"""起こす音声の出所。

microphone はこの端末のマイクの録音（連続録音の区間を含む）、file は指定した音声ファイルとブラウザから受けた音声。
録音セッションが文字起こしへ引き渡し、フォーカスモードを適用してよいかを決める。
"""

type LineStartSource = Literal["engine", "cut"]
"""行の始まりの時刻の求め方。

engine はエンジンが返却した時刻（話し始めより遅れることがある）、
cut は区切った位置（話者の変わり目か無音の中点で、話し始めより遅れない）。
"""


@dataclass(frozen=True, slots=True, kw_only=True)
class AudioProbe:
    """受けた音声を PyAV で開いて読んだ容れ物の形式・秒数・大きさ。"""

    container: str
    """容れ物の形式の名前（`matroska,webm`・`ogg`・`mov,mp4,m4a,3gp,3g2,mj2`・`mp3`・`wav` など）。"""

    suffix: str
    """一時のファイルと履歴に付ける拡張子（`.webm` など。container から決める）。"""

    duration_sec: float | None
    """音声の秒数。容れ物が持たず、パケットからも求まらないときは None。"""

    size_bytes: int
    """音声の大きさ。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class TranscriptionOptions:
    """依頼で指定した話者分離・改行。どちらも偽なら今までの出力にする。

    録音セッション・ブラウザの文字起こし・文字起こしの 3 つの feature が受け渡す。
    """

    diarize: bool = False
    """話者が変わるたびに行を改めて `話者A: ` からのラベルを付けるか。"""

    line_breaks: bool = False
    """設定の改行する無音の長さ以上の無音の位置で改行するか。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class EngineInfo:
    """今の文字起こしのエンジンの名前・モデルの名前と、話者分離・改行に対応しているか。"""

    engine: str
    """設定のエンジンの名前（EngineSpec.name）。"""

    model: str
    """そのエンジンの設定のモデルの名前。"""

    supports_diarize: bool
    """話者分離を指定できるか。"""

    supports_line_breaks: bool
    """改行を指定できるか。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class SpeakerTurn:
    """話者分離の結果の 1 つの話者の時間の範囲。"""

    start: float
    """話し始め（音声の先頭からの秒）。"""

    end: float
    """話し終わり（秒）。"""

    speaker: int
    """話者の番号（0 から。モデルが返す番号で、出た順とは限らない）。"""


class SendEnterFn(Protocol):
    """渡した修飾キーを押したまま Enter を送信する関数。修飾キーを省くと Enter だけを送信する。"""

    def __call__(self, modifiers: Sequence[EnterModifier] = ()) -> None:
        """修飾キーを押したまま Enter を送信する。"""
        ...


class Entry(StrEnum):
    """録音セッションを始めた入口。"""

    HOTKEY = "hotkey"
    """録音開始のホットキー。"""

    TRAY = "tray"
    """トレイのメニュー。"""

    API = "api"
    """POST /sessions。"""

    AUDIO_FILE = "audio_file"
    """トレイのメニューから指定した音声ファイル（録音せずに、そのファイルを文字に起こす）。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class TranscriptionOutcome:
    """出力先へ渡す文字起こしの結果。"""

    session_id: str
    """録音セッションの ID。"""

    result: Literal["transcribed", "failed", "truncated", "completed"]
    """結果の種類。completed は連続録音を完了し、全ての区間を届け終えたときだけ。"""

    text: str
    """用語集で補正した文字。空・失敗・打ち切り・完了は空文字。"""

    error: str | None
    """失敗の理由。"""

    segment_number: int | None = None
    """連続録音の区間の通し番号（1 始まり）。連続録音の transcribed・failed だけが持つ。"""

    segment_count: int | None = None
    """連続録音で区切った区間の数。連続録音の終わり（completed・truncated、区切りに失敗して止めたときの failed）だけが持つ。"""

    started_at: datetime | None = None
    """連続録音の区間の話し始めの時刻（UTC の aware な datetime）。segment_number を持つときだけ持ち、区間の started_at を写す。"""

    ended_at: datetime | None = None
    """連続録音の区間の話し終わりの時刻（UTC の aware な datetime）。started_at と同じく区間の ended_at を写す。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class TranscriptLine:
    """起こした文字の 1 行の文字と、音声の先頭からの発話の始まりの時刻。"""

    text: str
    """行の文字。"""

    start_sec: float | None
    """音声の先頭からの、行の発話の始まり（秒）。エンジンが時刻を返却しない行は None。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class Transcript:
    """録音を起こした文字と、行ごとの文字と始まりの時刻（どちらも補正の前）。"""

    text: str
    """区間を改行でつないだ文字（話者分離・改行を指定したら、話者のラベルと無音の位置の改行でつないだ文字）。無音なら空文字。"""

    lines: list[TranscriptLine]
    """行ごとの文字と、エンジンが返却した始まりの時刻（話し声の始まりへ合わせる前）。無音なら空の配列。

    行の文字を改行でつなぐと text と一致する。例外は Haas で話者分離・改行を指定しないときで、
    lines はサーバーの文ごとの行、text はサーバーの text（区切りを separator でつないだ文字）。
    """

    line_start_source: LineStartSource = "engine"
    """lines の始まりの時刻の求め方。行の始まりの合わせが、直前に始まった話し声へも合わせるかを決める。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class GlossaryEntry:
    """用語集の行（誤変換と正しい表記の組と、補正に使うか）。補正と設定画面の間を渡る。"""

    wrong: str
    """誤変換（CSV の列 `誤変換`）。"""

    right: str
    """正しい表記（CSV の列 `正しい表記`）。"""

    enabled: bool = True
    """補正に使うか（CSV の列 `使う`。`0` がオフ）。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class HistoryText:
    """起こした文字の履歴 1 件。履歴が読み込み、補正が影響の確認に使用する。"""

    recorded_at: datetime
    """録音の日時（ファイル名の日時。端末の時刻で、タイムゾーンを持たない）。"""

    text: str
    """補正した後の文。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class RecentTexts:
    """新しい順に、上限の件数まで読み込んだ履歴の文。"""

    texts: tuple[HistoryText, ...]
    """新しい順の文。"""

    truncated: bool
    """上限を超えて、読み込んでいない古い履歴があるか。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class Recording:
    """止めた録音の音と形式。"""

    samples: np.ndarray
    """モノラルの 16 bit の音。"""

    sample_rate: int
    """サンプルレート（Hz）。"""

    duration_sec: float
    """録音の長さ（一時停止の間を除く）。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class Segment:
    """連続録音で区切った 1 区間の音。録音が作り、録音セッションが受ける。"""

    recording: Recording
    """区間の音（16 kHz・モノラル・int16）。"""

    reason: Literal["silence", "max_length", "flush"]
    """区切った理由。silence: 話し声の後の無音、max_length: 区間の最大の長さ、flush: 録音を止めたときの残り。"""

    started_at: datetime
    """話し声と判定した最初の時刻（UTC の aware な datetime。前の余白を含まない。最大の長さで区切った次の区間は区切った時刻）。"""

    ended_at: datetime
    """話し声と判定した最後の時刻（UTC の aware な datetime。後ろの余白を含まない。max_length は区切った時刻、話し声の途中の flush は届いた音の末尾の時刻）。"""


type OnSegmentFn = Callable[[Segment], None]
"""区切った区間を区切った順に受け取る関数。録音の区切りのスレッドから呼ばれる。"""

type OnContinuousFailedFn = Callable[[str], None]
"""区切りに失敗して連続録音を止めたことを、理由を添えて受け取る関数。録音の区切りのスレッドから呼ばれる。"""
