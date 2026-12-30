"""文字起こしのエンジンの関数型と、エンジンの定義・起動に引き渡すもの。"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Protocol

if TYPE_CHECKING:
    from pathlib import Path

    from voice_paste.shared.constants import AppPaths
    from voice_paste.shared.os_kind import OsKind
    from voice_paste.shared.settings import EngineSettingsBase, HintVocabularyWord, Settings
    from voice_paste.shared.types import (
        ProgressFn,
        SpeakerTurn,
        TranscriptionOptions,
        TranscriptLine,
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class EngineOutput:
    """1 つのエンジンが起こした区間ごとの文字と、行にする時刻つきの文字。"""

    segments: list[str]
    """区間ごとの文字（Haas はサーバーの text を 1 つ。空なら空の配列）。transcribe が Transcript.text を組み立てる。"""

    timed: list[TranscriptLine]
    """行にする文字と、音声の先頭からの始まりの時刻。transcribe が Transcript.lines を組み立てる。

    ローカルの Whisper は segments と同じ区間に faster-whisper の区間の始まりを添える。
    Haas はサーバーの文（sentences）。OpenAI API は segments の文字に始まりを None にしたもの。
    """


class EngineFn(Protocol):
    """1 つのエンジンで録音を起こす関数。"""

    def __call__(
        self,
        audio_path: Path,
        *,
        on_progress: ProgressFn | None = None,
        hint: str | None = None,
        allow_focus: bool = False,
    ) -> EngineOutput:
        """録音の WAV を起こして区間ごとの文字と時刻つきの文字を返却する。

        hint は文字起こしの手がかりで、None なら渡さずに起こす。
        allow_focus はフォーカスモードを適用してよい録音か（フォーカスモードを持たないエンジンは使用しない）。
        """
        ...


@dataclass(frozen=True, slots=True, kw_only=True)
class EngineDeps:
    """main.py が組み、各エンジンの start が使用するものを選ぶ、起動時の設定・配置先・外部連携の関数の束。"""

    settings: Settings
    """起動時の設定（エンジンの設定は get_engine_settings で取得する）。"""

    get_settings: Callable[[], Settings]
    """今の設定を返却する（SettingsStore.get。起こすたびに設定を参照するエンジンが使用する）。"""

    paths: AppPaths
    """配置先（ログのフォルダ・OpenAI の API キーのファイル）。"""

    environ: Mapping[str, str]
    """環境変数（OpenAI の API キーを参照する）。"""

    worker_creationflags: int
    """文字起こしワーカーの子プロセスを作るときのフラグ（PlatformAdapters.worker_creationflags）。"""

    on_engine_created: Callable[[Callable[[], None]], None]
    """エンジンを止める関数を、準備（ワーカーの ready の待ち）を始める前に受け取る関数。"""

    get_vocabulary: Callable[[], list[HintVocabularyWord]]
    """今の設定の表記のヒントから表記と読みの組を集める。"""

    notify: Callable[[Literal["engine_fallback", "engine_settings_mismatch"], str | None], None]
    """利用者への通知（engine_fallback・engine_settings_mismatch に使用する）。"""

    os_kind: OsKind
    """動いている OS（build_engine が EngineSpec.unavailable_on と比べる）。"""


type EngineStartFn = Callable[[EngineDeps], tuple[EngineFn, Callable[[], None]]]
"""1 つのエンジンを準備して、起こす関数と止める関数を返却する。準備できなければ StartupError（起動を止める）か EngineError（fallback のエンジンへ切り戻す）。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class EngineSpec:
    """エンジンの名前・画面の名前・設定のモデル・起動する関数・進みを通知するか・切り戻す先の組。"""

    name: str
    """エンジンの名前。設定の transcription.engine の値と、そのエンジンの設定を持つ transcription の項目の名前。"""

    title: str
    """画面に出す名前（設定画面の transcription.engine の選択肢とエンジンのタブの名前）。"""

    settings_model: type[EngineSettingsBase]
    """エンジンの設定のモデル。設定の transcription のエンジンの名前の項目の型と既定値になる。"""

    start: EngineStartFn
    """エンジンを準備して、起こす関数と止める関数を返却する。"""

    reports_progress: bool
    """起こしている途中の進み（on_progress）を通知するか。"""

    supports_diarize: bool
    """話者分離（TranscriptionOptions.diarize）を指定できるか。偽のエンジンへの指定は check_options が断る。

    話者分離・改行は音声を区切ってからエンジンへ引き渡すため、区切った音声を受けられないエンジンのみ偽にする。
    """

    supports_line_breaks: bool
    """改行（TranscriptionOptions.line_breaks）を指定できるか。偽のエンジンへの指定は check_options が断る。"""

    fallback: str | None = None
    """start が EngineError を送出したときに代わりに起動するエンジンの名前。None なら起動を止める。"""

    fallback_message: str | None = None
    """fallback へ切り戻すときに通知する文。"""

    unavailable_on: frozenset[OsKind] = frozenset()
    """エンジンを使用できない OS。その OS では start を呼ばずに fallback へ切り戻し、設定画面にそのエンジンの欄を出さない。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class AudioPiece:
    """話者の変わり目と無音の位置で区切った音声 1 つの WAV と、話者・行を改めるか。"""

    path: Path
    """区切った音声の WAV（16 kHz・モノラル・16 bit）。"""

    speaker: int | None
    """話者分離の話者の番号（0 から）。話者分離を指定していなければ None。"""

    starts_line: bool
    """この音声の文字を行を改めて始めるか（前の音声との間の無音が改行する長さ以上か、話者が変わった）。最初の音声は偽。"""

    start_sec: float
    """区切った音声の、元の音声の先頭からの始まり（秒。区切りの範囲の始まり）。行の始まりの時刻に使用する。"""


type SplitAudioFn = Callable[[Path, TranscriptionOptions, Path], list[AudioPiece]]
"""音声を話者の変わり目と無音の位置で区切り、区切った音声を一時のフォルダ（3 番目の引数）へ書き込んで時刻の順に返す。"""

type DiarizeFn = Callable[[Path], list[SpeakerTurn]]
"""16 kHz・モノラルの WAV を話者ごとの時間の範囲に分ける。失敗は EngineError。"""
