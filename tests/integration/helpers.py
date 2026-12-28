"""結合テスト（常駐アプリの API と録音セッション）の偽物と組み立て。

本物の app（build_fastapi）を ApiServerRunner で 127.0.0.1 の空きポートに立て、httpx で叩く。
マイク・システム音量・文字起こしのエンジンは偽物にし、履歴は一時フォルダに書く。
コールバック先は、テストが 127.0.0.1 に立てる受信先にする。

外の端末のブラウザ向けの API（/web/）は、同じ app の ブラウザの音声のキュー（WebJobQueue）を本物のまま立て、
文字起こしのエンジンだけを同じ偽物（FakeEngine）に差し替える。履歴は一時フォルダに書く。

ホットキー・トレイの録音セッションが確定で選んだ出力先へ届く結合テストは、API を立てず、
main.py の配線（wire_outputs）で作った出力先を使い、キーボード・ブラウザのアダプタと間だけを偽物にする（build_output_stack）。
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import threading
import time
import wave
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from email.parser import BytesParser
from email.policy import HTTP
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import httpx
import numpy as np

import voice_paste.main as main_module
from tests.support.settings import load_test_default_settings
from tests.support.timeouts import make_limit
from tests.unit.voice_paste.features.recording.helpers import ScriptedDetector, windows
from voice_paste.features.correction import (
    apply_glossary_lines,
    pick_glossary_preset,
    resolve_glossary_presets,
    strip_edge_phrase_lines,
)
from voice_paste.features.history import (
    append_text,
    discard_temporary,
    save_recording,
    store_web_audio,
)
from voice_paste.features.outputs import OUTPUTS, PRESET_KINDS, deliver, is_callback_allowed
from voice_paste.features.outputs.callback.service import (
    CALLBACK_RETRY_COUNT,
    deliver_to_caller,
)
from voice_paste.features.outputs.paste_and_send import read_enter_delay_sec
from voice_paste.features.outputs.registry import CALLBACK_OUTPUT_ID
from voice_paste.features.outputs.types import OutputDeps
from voice_paste.features.recording import Recorder
from voice_paste.features.session import (
    Session,
    SessionApiDeps,
    SessionDeps,
    SessionManager,
)
from voice_paste.features.transcription import registry as registry_module
from voice_paste.features.transcription.engines.local_whisper import start_local_whisper
from voice_paste.features.transcription.line_start import align_line_starts
from voice_paste.features.transcription.registry import check_options, describe_engine
from voice_paste.features.transcription.service import transcribe
from voice_paste.features.transcription.splitter import split_audio
from voice_paste.features.transcription.types import EngineDeps, EngineOutput
from voice_paste.features.web_transcription import (
    GlossaryPresetChoices,
    WebApiDeps,
    WebJobQueue,
    WebTranscriptionDeps,
)
from voice_paste.features.web_transcription.service import (
    WEB_FINISHED_JOBS_KEPT,
    WEB_QUEUE_LIMIT,
)
from voice_paste.integrations.audio.decode import load_mono_16k
from voice_paste.integrations.audio.probe import probe_audio
from voice_paste.integrations.diarization import client as diarization_client_module
from voice_paste.integrations.diarization.client import DiarizationWorkerClient
from voice_paste.integrations.http.client import post_json
from voice_paste.integrations.whisper import client as whisper_client_module
from voice_paste.main import (
    deliver_session_outcome,
    make_paste,
    wire_outputs,
    wire_preset_kinds,
)
from voice_paste.server.app import build_fastapi
from voice_paste.server.runner import ApiServerRunner
from voice_paste.server.token import create_token
from voice_paste.server.web_page import WebPageSettings
from voice_paste.shared.constants import AppPaths, resolve_app_paths
from voice_paste.shared.errors import EngineError
from voice_paste.shared.os_kind import CURRENT_OS
from voice_paste.shared.timeouts import get_timeout
from voice_paste.shared.types import SpeakerTurn, TranscriptLine

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    import pytest
    from av.audio.stream import AudioStream
    from playwright.sync_api import Browser, Page, Route

    from voice_paste.features.recording.types import OpenInputFn
    from voice_paste.features.session.types import TranscribeFn as SessionTranscribeFn
    from voice_paste.features.transcription.types import DiarizeFn, EngineFn
    from voice_paste.shared.settings import PresetBase, Settings
    from voice_paste.shared.types import (
        AudioSource,
        GlossaryEntry,
        ProgressFn,
        Transcript,
        TranscriptionOptions,
        TranscriptionOutcome,
    )

SAMPLE_RATE = 16000
CHUNK_SEC = 0.1
START = datetime(2026, 10, 1, 12, 0, tzinfo=UTC)
SESSION_LIMIT = timedelta(seconds=2)
"""API の録音セッションの上限時間。テストで待たずに済むよう、時計を進める量に合わせて短くする。"""

CONTINUOUS_SESSION_LIMIT = timedelta(seconds=5)
"""連続録音の録音セッションの上限時間。1 回の録音の上限時間より長くし、時計を進める量で打ち切りを分ける。"""

SPEECH_SEC = 1.0
"""連続録音の区間の話し声の長さ（話し声の判定の偽物が返す）。"""

CUT_SILENCE_SEC = 2.5
"""区間を区切る無音の長さ。設定の区切る無音の長さ（既定 2 秒）を超える。"""

CUT_CYCLE_SEC = SPEECH_SEC + CUT_SILENCE_SEC
"""話し声から区切りまでの音の長さ。これだけ流すと区間が 1 つ区切れる。"""

SEGMENT_PHASES = ((0.9, windows(SPEECH_SEC)), (0.0, windows(CUT_SILENCE_SEC)))
"""区間が 1 つ区切れる話し声の確率の並び（話し声の後に区切りの無音）。"""

VOLUME_BEFORE = 0.8
"""録音前のシステム音量。"""

RETRY_BASE_SEC = 0.01
"""返送の再送の間隔の基数。テストで待てる短い値に差し替える。"""

WAIT_SEC = 10.0
"""ワーカースレッドの終わりなどを待つ上限。"""

START_TIMEOUT_SEC = 10.0
"""API の待ち受けの始まりを待つ上限。"""

REQUEST_TIMEOUT_SEC = 10.0
"""テストが API を叩くときのタイムアウト。"""

LOOPBACK = "127.0.0.1"

WEB_ORIGIN = "https://voice.example.com"
"""設定の許す Origin（api.allowed_web_origins）に入れる、ゲートウェイの公開のオリジン。"""

WEB_PAGE_URL = f"{WEB_ORIGIN}/web/"
"""ブラウザで開く画面の URL。ゲートウェイの公開のオリジンを横取りして、立てた app へ転送する。"""

BROWSER_ARGS = ("--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream")
"""Chromium の起動の引数。マイクの許可を自動で与え、実機のマイクの代わりに偽物の音を流す。"""

BROWSER_WAIT_MS = 10000
"""ブラウザの画面の状態を待つ上限（ミリ秒）。"""

FAKE_DIARIZATION_WORKER = "tests.integration.fake_diarization_worker"
"""話者分離ワーカーの代わりに子プロセスで動かすモジュール（fake_diarization_worker.py）。"""

FAKE_WHISPER_WORKER = "tests.integration.fake_whisper_worker"
"""文字起こしワーカーの代わりに子プロセスで動かすモジュール（fake_whisper_worker.py）。"""

DIARIZATION_RESULT_KEY = "diarization.timeouts.result_sec"
"""話者分離の結果を待つ上限の設定のキー。"""

DIARIZATION_STOP_KEY = "diarization.timeouts.stop_sec"
"""話者分離ワーカーの終了を待つ上限の設定のキー。"""

DIARIZATION_READY_TIMEOUT_SEC = 30.0
"""偽の話者分離ワーカーの ready を待つ上限（子プロセスの Python の起動を待てる長さ）。"""

DIARIZATION_RESULT_TIMEOUT_SEC = 30.0
"""偽の話者分離ワーカーの結果を待つ上限。"""

DIARIZATION_STOP_TIMEOUT_SEC = 1.0
"""偽の話者分離ワーカーの終了を待つ上限。終了の指示に応じないワーカーの強制終了を待たずに確かめられる短さにする。"""


class Clock:
    """進められる今の時刻。"""

    def __init__(self, current: datetime) -> None:
        self.current = current

    def __call__(self) -> datetime:
        """今の時刻を返す。"""
        return self.current


class FakeStream:
    """sounddevice.InputStream の偽物。止めて閉じたかを覚える。"""

    def __init__(self, on_frames: Callable[[np.ndarray], None]) -> None:
        self.on_frames = on_frames
        self.closed = False

    def stop(self) -> None:
        """入力を止める。"""

    def close(self) -> None:
        """入力を閉じたことを覚える。"""
        self.closed = True


class FakeMicrophone:
    """マイクの入力を開く関数の偽物。開いた回数を覚え、開けない状態にもできる。"""

    def __init__(self) -> None:
        self.streams: list[FakeStream] = []
        self.open_error: Exception | None = None

    def open_input(self, on_frames: Callable[[np.ndarray], None]) -> FakeStream:
        """入力を開く。open_error があれば例外にする。"""
        if self.open_error is not None:
            raise self.open_error
        stream = FakeStream(on_frames)
        self.streams.append(stream)
        return stream

    def feed(self, seconds: float) -> None:
        """今開いている入力へ、無音を seconds 秒分（0.1 秒ずつ）流す。閉じた入力には届かない。"""
        stream = self.streams[-1]
        if stream.closed:
            return
        chunk = np.zeros((int(SAMPLE_RATE * CHUNK_SEC), 1), dtype=np.int16)
        for _ in range(round(seconds / CHUNK_SEC)):
            stream.on_frames(chunk)


class FakeVolume:
    """システム音量の偽物。下げる・戻すを現在の音量に反映する。"""

    def __init__(self) -> None:
        self.level = VOLUME_BEFORE

    def lower_volume(self, ratio: float, fade_sec: float) -> float:
        """音量を ratio 倍に下げ、下げる前の音量を返す。"""
        before = self.level
        self.level = before * ratio
        return before

    def restore_volume(self, volume: float, fade_sec: float) -> None:
        """音量を volume へ戻す。"""
        self.level = volume


class FakeDisplay:
    """画面の消灯の抑止の偽物。抑止と解除の呼び出しを順に覚える（OS の抑止をかけない）。"""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def inhibit(self) -> None:
        """抑止したことを覚える。"""
        self.calls.append("inhibit")

    def release(self) -> None:
        """解除したことを覚える。"""
        self.calls.append("release")


class FakeEngine:
    """文字起こしのエンジンの偽物。渡された録音のパスを覚え、決めた区間か例外を返す。"""

    def __init__(self) -> None:
        self.segments: list[str] = ["てすと"]
        self.responses: list[list[str]] = []
        """呼び出しごとに先頭から 1 つずつ返す区間。尽きたら segments を返す。区切った音声ごとに違う文を返すのに使う。"""
        self.starts: list[float | None] = []
        """区間ごとの始まりの時刻（区間の順）。足りない区間の始まりは None。"""
        self.error: Exception | None = None
        self.error_on_calls: set[int] = set()
        """例外にする呼び出しの番号（1 始まり）。連続録音の区間のうち特定の区間だけを失敗させる。"""
        self.audio_paths: list[Path] = []
        self.hook: Callable[[Path, Callable[[float, float], None]], None] | None = None
        """呼び出しの最初に呼ぶ関数（録音のパスと進みを知らせる関数を受ける）。進みを返す・テストが放すまで待つ、に使う。"""
        self.release = threading.Event()
        """hook が待つ合図。テストが放す。後片付けでも放す。"""

    def __call__(
        self,
        audio_path: Path,
        *,
        on_progress: object = None,
        hint: str | None = None,
        allow_focus: bool = False,
    ) -> EngineOutput:
        """録音のパスを覚え、hook があれば呼び、error があれば（error_on_calls の番号の呼び出しなら）送出し、無ければ区間と始まりの時刻を返す。"""
        self.audio_paths.append(audio_path)
        if self.hook is not None:
            self.hook(audio_path, on_progress)  # pyright: ignore[reportArgumentType] 文字起こしが渡す進みを知らせる関数
        if self.error is not None:
            raise self.error
        if len(self.audio_paths) in self.error_on_calls:
            msg = "この区間の文字起こしに失敗した"
            raise EngineError(msg)
        segments = self.responses.pop(0) if self.responses else list(self.segments)
        return EngineOutput(
            segments=segments,
            timed=[
                TranscriptLine(
                    text=text, start_sec=self.starts[index] if index < len(self.starts) else None
                )
                for index, text in enumerate(segments)
            ],
        )


def transcribe_text(
    transcribe_lines: Callable[
        [Path, ProgressFn | None, TranscriptionOptions | None, AudioSource], Transcript
    ],
) -> SessionTranscribeFn:
    """文字と行を返す文字起こしを、録音セッションが使用する文字だけを返す文字起こしにする。"""

    def transcribe_fn(
        audio_path: Path,
        on_progress: ProgressFn | None = None,
        options: TranscriptionOptions | None = None,
        source: AudioSource = "file",
    ) -> str:
        """起こした文字だけを返す。"""
        return transcribe_lines(audio_path, on_progress, options, source).text

    return transcribe_fn


class FakeDiarizer:
    """話者分離ワーカーの窓口の偽物。呼び出しごとに、音声の長さに対する割合で決めた話者の範囲を返す。"""

    def __init__(self, turns_by_call: list[list[tuple[float, float, int]]]) -> None:
        """呼び出しの順に返す (始まりの割合, 終わりの割合, 話者) の並びを受ける。尽きたら最後の並びを返す。"""
        self.turns_by_call = turns_by_call
        self.audio_paths: list[Path] = []

    def __call__(self, audio_path: Path) -> list[SpeakerTurn]:
        """音声のパスを覚え、WAV の長さに割合を掛けた話者の範囲を返す。"""
        self.audio_paths.append(audio_path)
        with wave.open(str(audio_path), "rb") as reader:
            duration = reader.getnframes() / reader.getframerate()
        index = min(len(self.audio_paths), len(self.turns_by_call)) - 1
        return [
            SpeakerTurn(start=start * duration, end=end * duration, speaker=speaker)
            for start, end, speaker in self.turns_by_call[index]
        ]


def _diarize_unused(audio_path: Path) -> list[SpeakerTurn]:
    """話者分離を指定しない結合テストの配線で、話者分離の窓口の代わりに渡す（呼ばれたらテストを落とす）。"""
    msg = f"話者分離を指定していないのに話者分離を呼んだ（{audio_path}）"
    raise AssertionError(msg)


@dataclass
class DiarizationSlot:
    """一式の文字起こしが呼ぶ話者分離の窓口。テストが偽物か DiarizationWorkerClient.diarize に差し替える。"""

    diarize: DiarizeFn = _diarize_unused

    def __call__(self, audio_path: Path) -> list[SpeakerTurn]:
        """今差してある窓口で話者を分ける。"""
        return self.diarize(audio_path)


@dataclass
class WorkerEvents:
    """偽の話者分離ワーカー・文字起こしワーカーが、出来事を `{出来事} {pid}` の 1 行ずつ書き足すファイル。"""

    events_file: Path

    def events(self) -> list[tuple[str, int]]:
        """書き足された (出来事, プロセス ID) の並びを返す。"""
        if not self.events_file.exists():
            return []
        rows = [line.split() for line in self.events_file.read_text(encoding="utf-8").splitlines()]
        return [(name, int(pid)) for name, pid in rows]

    def pids(self, name: str) -> list[int]:
        """出来事 name を書いたプロセス ID を、書いた順に返す。"""
        return [pid for event, pid in self.events() if event == name]


@dataclass
class FakeDiarizationWorker(WorkerEvents):
    """偽の話者分離ワーカー（fake_diarization_worker.py）の動き方と、起動・依頼・終了の記録の置き場所。"""

    gate_file: Path
    """hold_result・hold_stop のワーカーが、在るまで待つ合図のファイル。"""

    def open_gate(self) -> None:
        """合図のファイルを作る。"""
        self.gate_file.touch()


def _let_workers_import_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    """子プロセスがリポジトリの直下から tests を import できるようにする。"""
    root = str(Path(__file__).resolve().parents[2])
    monkeypatch.setenv(
        "PYTHONPATH", os.pathsep.join(filter(None, [root, os.environ.get("PYTHONPATH")]))
    )


def _recording_popen[**P](
    popen: Callable[P, subprocess.Popen[str]], started: list[subprocess.Popen[str]]
) -> Callable[P, subprocess.Popen[str]]:
    """popen で起動し、起動した子プロセスを started へ追加する関数を返す。"""

    def _popen(*args: P.args, **kwargs: P.kwargs) -> subprocess.Popen[str]:
        """子プロセスを起動し、一覧へ追加する。"""
        process = popen(*args, **kwargs)
        started.append(process)
        return process

    return _popen


def record_processes(monkeypatch: pytest.MonkeyPatch) -> list[subprocess.Popen[str]]:
    """以降に起動した子プロセスを、起動した順に追加する一覧を返す（終わったかを確かめるのに使う）。"""
    started: list[subprocess.Popen[str]] = []
    monkeypatch.setattr(subprocess, "Popen", _recording_popen(subprocess.Popen, started))
    return started


def start_fake_whisper_engine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings: Settings, text: str
) -> tuple[EngineFn, Callable[[], None], WorkerEvents]:
    """本物のローカルの Whisper のエンジンを、偽の文字起こしワーカー（fake_whisper_worker.py）で起動する。

    起こす関数・止める関数・ワーカーの記録を返す。ワーカーは最初の依頼に応答せず、起動し直した後は text を返す。
    """
    events = WorkerEvents(events_file=tmp_path / "whisper_events.txt")
    monkeypatch.setattr(whisper_client_module, "WORKER_MODULE", FAKE_WHISPER_WORKER)
    # faster-whisper が入っていない環境でも起動させる
    monkeypatch.setattr(whisper_client_module, "LOCAL_WHISPER_PACKAGE", "json")
    _let_workers_import_tests(monkeypatch)
    monkeypatch.setenv("VOICE_PASTE_FAKE_WHISPER_EVENTS", str(events.events_file))
    monkeypatch.setenv("VOICE_PASTE_FAKE_WHISPER_TEXT", text)
    transcribe_fn, stop = start_local_whisper(
        EngineDeps(
            settings=settings,
            get_settings=lambda: settings,
            paths=resolve_app_paths(tmp_path),
            environ=os.environ,
            worker_creationflags=0,
            on_engine_created=lambda stop: None,
            get_vocabulary=list,
            notify=MagicMock(),
            os_kind=CURRENT_OS,
        )
    )
    return transcribe_fn, stop, events


def use_fake_diarization_worker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    turns: list[tuple[float, float, int]] | None = None,
) -> FakeDiarizationWorker:
    """DiarizationWorkerClient が起動する子プロセスを、mode の動き方の偽の話者分離ワーカーにする。

    mode は normal・load_fail・crash_once・crash_always・hang_once・hold_result・ignore_stop・hold_stop。
    turns は分離の結果に返す (始まりの割合, 終わりの割合, 話者) の並び（省けば 2 人で半分ずつ）。
    """
    worker = FakeDiarizationWorker(
        events_file=tmp_path / "diarization_events.txt", gate_file=tmp_path / "diarization_gate"
    )
    monkeypatch.setattr(diarization_client_module, "WORKER_MODULE", FAKE_DIARIZATION_WORKER)
    # torch・transformers が入っていない環境でも起動させる
    monkeypatch.setattr(diarization_client_module, "DIARIZATION_PACKAGES", ())
    _let_workers_import_tests(monkeypatch)
    monkeypatch.setenv("VOICE_PASTE_FAKE_DIARIZATION_MODE", mode)
    monkeypatch.setenv("VOICE_PASTE_FAKE_DIARIZATION_EVENTS", str(worker.events_file))
    monkeypatch.setenv("VOICE_PASTE_FAKE_DIARIZATION_GATE", str(worker.gate_file))
    monkeypatch.setenv(
        "VOICE_PASTE_FAKE_DIARIZATION_TURNS",
        json.dumps(turns if turns is not None else [(0.0, 0.5, 0), (0.5, 1.0, 1)]),
    )
    return worker


def use_engine_without_diarize(monkeypatch: pytest.MonkeyPatch) -> None:
    """設定のエンジン（ローカルの Whisper）の登録を、話者分離に対応せず改行に対応するものに差し替える。"""
    monkeypatch.setattr(
        registry_module,
        "ENGINES",
        tuple(
            replace(spec, supports_diarize=False, supports_line_breaks=True)
            if spec.name == "local_whisper"
            else spec
            for spec in registry_module.ENGINES
        ),
    )


def build_diarization_client(
    tmp_path: Path,
    *,
    idle_stop_sec: float = 60.0,
    result_timeout_sec: float = DIARIZATION_RESULT_TIMEOUT_SEC,
    now: Callable[[], float] = time.monotonic,
) -> DiarizationWorkerClient:
    """偽の話者分離ワーカーを起動する DiarizationWorkerClient を、テストで待てる上限で作る。"""
    return DiarizationWorkerClient(
        model_id="fake/diarization",
        log_dir=tmp_path / "logs",
        ready_timeout=make_limit(DIARIZATION_READY_TIMEOUT_SEC),
        result_timeout=make_limit(result_timeout_sec, DIARIZATION_RESULT_KEY),
        stop_timeout=make_limit(DIARIZATION_STOP_TIMEOUT_SEC, DIARIZATION_STOP_KEY),
        idle_stop_sec=idle_stop_sec,
        environ=os.environ,
        now=now,
    )


@dataclass
class VadScript:
    """連続録音を開始するたびに作る話し声の判定の偽物の、確率の並びと失敗の指定。"""

    phases: tuple[tuple[float, int], ...] = ()
    """(話し声の確率, 窓の数) の並び。"""
    tail: float = 0.0
    """並びを使い切った後の確率。"""
    fail_on_call: int | None = None
    """この番号（1 始まり）の窓の判定で error を送出する。"""
    error: Exception | None = None

    def create(self) -> ScriptedDetector:
        """今の並びで、状態を持たない新しい話し声の判定を作る。"""
        return ScriptedDetector(
            self.phases, tail=self.tail, fail_on_call=self.fail_on_call, error=self.error
        )


class CallbackReceiver:
    """コールバック先のテスト用の受信先。127.0.0.1 で待ち受け、届いた JSON を覚えて決めたステータスを返す。"""

    def __init__(self) -> None:
        self.received: list[dict[str, object]] = []
        self.headers: list[dict[str, str]] = []
        """届いた要求のヘッダー（小文字の名前）。received と同じ順。"""
        self.statuses: list[int] = []
        """先頭から順に返すステータス。尽きたら default_status を返す。"""
        self.default_status = 200
        self.delay_sec = 0.0
        """届いてからステータスを返すまで待つ秒数。"""
        self._lock = threading.Lock()
        receiver = self

        class _Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                with receiver._lock:
                    receiver.received.append(body)
                    receiver.headers.append(
                        {key.lower(): value for key, value in self.headers.items()}
                    )
                    status = (
                        receiver.statuses.pop(0) if receiver.statuses else receiver.default_status
                    )
                time.sleep(receiver.delay_sec)
                self.send_response(status)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, format: str, *args: object) -> None:
                """アクセスログを出さない。"""

        self._server = ThreadingHTTPServer((LOOPBACK, 0), _Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def port(self) -> int:
        """待ち受けのポート。"""
        return int(self._server.server_address[1])

    @property
    def url(self) -> str:
        """コールバック先として開始に渡す URL。"""
        return f"http://{LOOPBACK}:{self._server.server_address[1]}/result"

    def start(self) -> None:
        """待ち受けを始める。"""
        self._thread.start()

    def stop(self) -> None:
        """待ち受けを止める。"""
        self._server.shutdown()
        self._server.server_close()


@dataclass
class WebSettings:
    """ブラウザの音声のジョブが、起こすたびに引く設定（テストが途中で変えられる）。"""

    history_enabled: bool = True
    """履歴を残す設定か。"""
    glossary: list[GlossaryEntry] = field(default_factory=list)
    """補正に使う用語集の行（プリセットごとの行 `preset_glossaries` に無いプリセットで使う）。"""
    preset_glossaries: dict[str, list[GlossaryEntry]] = field(default_factory=dict)
    """用語集のプリセットの名前ごとの、補正に使う用語集の行。"""
    settings: Settings = field(default_factory=load_test_default_settings)
    """今の設定（用語集のプリセットの一覧と、設定で選んでいるプリセットを引く）。"""


@dataclass
class Stack:
    """立てた app と、差し替えた偽物。"""

    token: str
    port: int
    manager: SessionManager
    recorder: Recorder
    microphone: FakeMicrophone
    volume: FakeVolume
    display: FakeDisplay
    engine: FakeEngine
    receiver: CallbackReceiver
    clock: Clock
    paths: AppPaths
    notify: MagicMock
    runner: ApiServerRunner
    http: httpx.Client
    vad: VadScript
    web_queue: WebJobQueue
    web_tmp_dir: Path
    web: WebSettings
    settings: Settings
    """立てたときの設定（用語集のプリセットの一覧の確かめと、設定で選んでいるプリセットの確認に使う）。"""
    diarization: DiarizationSlot
    """文字起こしが呼ぶ話者分離の窓口。テストが偽物に差し替える。"""
    split_vad: VadScript
    """改行の無音を求める話し声の判定の偽物（録音の区切りの判定 vad とは別）。"""
    line_vad: VadScript
    """ブラウザの文字起こしで行の始まりを合わせる話し声の判定の偽物。"""
    glossary: list[GlossaryEntry]
    """録音セッションの補正に使用する用語集の行。テストが行を追加する。"""

    def finish_recording_tasks(self) -> None:
        """別のスレッドで進む音量と画面の消灯の操作の終わりを待つ（以降の操作は受け付けない）。"""
        self.recorder.close(
            volume_timeout=make_limit(WAIT_SEC), display_timeout=make_limit(WAIT_SEC)
        )

    def post(
        self,
        path: str,
        *,
        json_body: dict[str, object] | None = None,
        headers: dict[str, str] | None = None,
        authorized: bool = True,
    ) -> httpx.Response:
        """API へ POST する。authorized なら今回の起動のトークンを付ける。"""
        merged = {"Authorization": f"Bearer {self.token}"} if authorized else {}
        merged.update(headers or {})
        return self.http.post(path, json=json_body, headers=merged)

    def post_audio(
        self,
        data: bytes,
        *,
        filename: str = "recording.webm",
        content_type: str = "audio/webm",
        headers: dict[str, str] | None = None,
        field_name: str = "audio",
        origin: str | None = WEB_ORIGIN,
        glossary_preset: str | None = None,
        options: dict[str, bool] | None = None,
    ) -> httpx.Response:
        """ゲートウェイを通した構成（Host は localhost:{ポート}、許す Origin つき、トークン無し）で、音声を multipart で POST /web/transcriptions へ送信する。origin が None なら Origin を付けず、glossary_preset が None なら glossary_preset の項目を付けない。options は diarize・line_breaks の項目。"""
        merged = {"Host": f"localhost:{self.port}"}
        if origin is not None:
            merged["Origin"] = origin
        merged.update(headers or {})
        fields = {name: str(value).lower() for name, value in (options or {}).items()}
        if glossary_preset is not None:
            fields["glossary_preset"] = glossary_preset
        form = fields or None
        return self.http.post(
            "/web/transcriptions",
            files={field_name: (filename, data, content_type)},
            data=form,
            headers=merged,
        )

    def get_engine(self, *, origin: str | None = None) -> httpx.Response:
        """ゲートウェイを通した構成（Host は localhost:{ポート}、トークン無し）で、GET /web/engine を呼ぶ。origin が None なら Origin を付けない。"""
        merged = {"Host": f"localhost:{self.port}"}
        if origin is not None:
            merged["Origin"] = origin
        return self.http.get("/web/engine", headers=merged)

    def get_glossary_presets(self, *, origin: str | None = None) -> httpx.Response:
        """ゲートウェイを通した構成（Host は localhost:{ポート}、トークン無し）で、GET /web/glossary-presets を呼ぶ。origin が None なら Origin を付けない。"""
        merged = {"Host": f"localhost:{self.port}"}
        if origin is not None:
            merged["Origin"] = origin
        return self.http.get("/web/glossary-presets", headers=merged)

    def post_audio_chunked(
        self, data: bytes, *, filename: str = "recording.webm"
    ) -> httpx.Response:
        """Content-Length を付けず chunked で、音声を multipart で POST /web/transcriptions へ送信する（許す Origin つき）。"""
        boundary = "----chunked-boundary"
        head = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="audio"; filename="{filename}"\r\n'
            "Content-Type: audio/webm\r\n\r\n"
        ).encode()
        tail = f"\r\n--{boundary}--\r\n".encode()
        chunk = 4096

        def body() -> Iterator[bytes]:
            yield head
            for start in range(0, len(data), chunk):
                yield data[start : start + chunk]
            yield tail

        return self.http.post(
            "/web/transcriptions",
            content=body(),
            headers={
                "Host": f"localhost:{self.port}",
                "Origin": WEB_ORIGIN,
                "Content-Type": f"multipart/form-data; boundary={boundary}",
            },
        )

    def get_job(self, job_id: str, *, headers: dict[str, str] | None = None) -> httpx.Response:
        """ゲートウェイを通した構成（Host は localhost:{ポート}、Origin 無し、トークン無し）で、GET /web/transcriptions/{job_id} を呼ぶ。"""
        merged = {"Host": f"localhost:{self.port}"}
        merged.update(headers or {})
        return self.http.get(f"/web/transcriptions/{job_id}", headers=merged)

    def wait_for_job(self, job_id: str, state: str) -> bool:
        """そのジョブの state が state になるまで待ち、なったかを返す。"""
        return wait_until(lambda: self.get_job(job_id).json().get("state") == state)

    def submit_audio(
        self,
        data: bytes,
        *,
        filename: str = "recording.webm",
        glossary_preset: str | None = None,
        options: dict[str, bool] | None = None,
    ) -> str:
        """音声を（glossary_preset・options があればその指定で）受け付けさせ、202 を確かめてジョブの ID を返す。"""
        response = self.post_audio(
            data, filename=filename, glossary_preset=glossary_preset, options=options
        )
        assert response.status_code == 202
        return str(response.json()["job_id"])

    def start_session(
        self, *, continuous: bool = False, options: dict[str, bool] | None = None
    ) -> str:
        """コールバック先を受信先にして API の開始（continuous なら連続録音、options は diarize・line_breaks）を呼び、202 を確かめて録音セッションの ID を返す。"""
        body: dict[str, object] = {"callback_url": self.receiver.url, **(options or {})}
        if continuous:
            body["continuous"] = True
        response = self.post("/sessions", json_body=body)
        assert response.status_code == 202
        return str(response.json()["session_id"])

    def set_segments(self, count: int, *, tail: float = 0.0) -> None:
        """話し声の判定の偽物を、区間が count 個区切れる並び（話し声の後に区切りの無音）にする。tail は並びの後の確率。連続録音を開始する前に呼ぶ（判定は開始するたびに今の並びで作る）。"""
        self.vad.phases = SEGMENT_PHASES * count
        self.vad.tail = tail

    def feed_segments(self, count: int) -> None:
        """区間が count 個区切れるだけの音を、今開いている入力へ流す。"""
        self.microphone.feed(CUT_CYCLE_SEC * count)

    def session(self) -> Session:
        """今の録音セッションを返す。無ければ失敗させる。"""
        session = self.manager.current()
        assert session is not None, "録音セッションが無い"
        return session

    def state(self) -> str | None:
        """今の録音セッションの状態を返す。録音セッションが無ければ None。"""
        session = self.manager.current()
        return None if session is None else str(session.state)

    def recordings(self) -> list[Path]:
        """履歴に残った録音の WAV を返す。"""
        return sorted(self.paths.history_dir.rglob("*.wav"))

    def wait_for_idle(self) -> bool:
        """録音セッションが空（待機中）に戻るまで待ち、戻ったかを返す。"""
        return wait_until(lambda: self.manager.current() is None)

    def wait_for_received(self, count: int) -> bool:
        """コールバック先に count 件届くまで待ち、届いたかを返す。"""
        return wait_until(lambda: len(self.receiver.received) >= count)


def _start_cancel_timer(delay_sec: float, callback: Callable[[], None]) -> Callable[[], None]:
    """猶予の終わりを daemon の threading.Timer で予約し、予約を取りやめる関数を返す（取り消しの猶予を 0 にしているため使われない）。"""
    timer = threading.Timer(delay_sec, callback)
    timer.daemon = True
    timer.start()
    return timer.cancel


def make_audio(kind: str, tmp_path: Path, seconds: float = 1.0) -> bytes:
    """kind（webm・mp4・video_only_mp4）の seconds 秒の音声のバイト列を、PyAV で書き出して返す。"""
    import av

    path = tmp_path / f"audio_{kind}"
    if kind == "video_only_mp4":
        # 音声のストリームを持たない、映像だけの mp4
        with av.open(str(path), "w", format="mp4") as out:
            stream = out.add_stream("mpeg4", rate=10)  # pyright: ignore[reportUnknownMemberType] PyAV の add_stream の型の一部が Unknown
            stream.width = 64
            stream.height = 64
            stream.pix_fmt = "yuv420p"
            for _ in range(10):
                frame = av.VideoFrame.from_ndarray(
                    np.zeros((64, 64, 3), dtype=np.uint8), format="rgb24"
                )
                out.mux(stream.encode(frame))  # pyright: ignore[reportUnknownMemberType] PyAV の mux の型の一部が Unknown
            out.mux(stream.encode(None))  # pyright: ignore[reportUnknownMemberType] PyAV の mux の型の一部が Unknown
        return path.read_bytes()

    container, codec, rate, options = {
        "webm": ("webm", "libopus", 48000, {}),
        "mp4": ("mp4", "aac", 44100, {"movflags": "frag_keyframe+empty_moov+default_base_moof"}),
    }[kind]
    wav = tmp_path / "source.wav"
    from scipy.io import wavfile

    t = np.arange(round(SAMPLE_RATE * seconds)) / SAMPLE_RATE
    wavfile.write(wav, SAMPLE_RATE, (np.sin(2 * np.pi * 440 * t) * 10000).astype(np.int16))
    with (
        av.open(str(wav)) as src,
        av.open(str(path), "w", format=container, options=options) as dst,
    ):
        # 音声の形式の名前で作るため、音声のストリーム
        stream = cast("AudioStream", dst.add_stream(codec, rate=rate))  # pyright: ignore[reportUnknownMemberType] PyAV の add_stream の型の一部が Unknown
        stream.layout = "mono"
        resampler = av.AudioResampler(format=stream.format, layout="mono", rate=stream.rate)
        for frame in src.decode(audio=0):
            for resampled in resampler.resample(frame):
                dst.mux(stream.encode(resampled))  # pyright: ignore[reportUnknownMemberType] PyAV の mux の型の一部が Unknown
        for resampled in resampler.resample(None):
            dst.mux(stream.encode(resampled))  # pyright: ignore[reportUnknownMemberType] PyAV の mux の型の一部が Unknown
        dst.mux(stream.encode(None))  # pyright: ignore[reportUnknownMemberType] PyAV の mux の型の一部が Unknown
    return path.read_bytes()


def wait_until(condition: Callable[[], bool], timeout_sec: float = WAIT_SEC) -> bool:
    """condition が True になるか timeout_sec が過ぎるまで待ち、True になったかを返す。"""
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return condition()


def _free_port() -> int:
    """127.0.0.1 の空きポートを 1 つ返す。"""
    with socket.socket() as probe:
        probe.bind((LOOPBACK, 0))
        return int(probe.getsockname()[1])


def build_stack(
    tmp_path: Path,
    *,
    web_worker: bool = True,
    web_max_pending: int = WEB_QUEUE_LIMIT,
    web_max_finished: int = WEB_FINISHED_JOBS_KEPT,
    web_reports_progress: bool = True,
    settings: Settings | None = None,
    web_enabled: bool = True,
    engine_fn: EngineFn | None = None,
) -> Stack:
    """偽物を差し込んだ録音セッションを、本物の app と ApiServerRunner で立てる。

    ブラウザの音声のキューは本物で、web_worker が偽ならワーカースレッドを立てない（積んだジョブは取り出されない）。
    engine_fn があれば、偽物のエンジンの代わりにその関数で起こす。
    web_enabled が偽なら、外の端末のブラウザの機能を組み込まない app（Linux の常駐サービス）を立て、キューも始めない。
    """
    paths = resolve_app_paths(tmp_path)
    settings = settings if settings is not None else load_test_default_settings()
    clock = Clock(START)
    microphone = FakeMicrophone()
    volume = FakeVolume()
    display = FakeDisplay()
    engine = FakeEngine()
    receiver = CallbackReceiver()
    receiver.start()
    notify = MagicMock()
    vad = VadScript()
    diarization = DiarizationSlot()
    split_vad = VadScript()
    line_vad = VadScript()
    session_glossary: list[GlossaryEntry] = []

    # 話者分離・改行の指定で音声を区切る関数は本物で、音声の読み込みも本物、話者分離と話し声の判定だけを偽物にする
    split = partial(
        split_audio,
        load_audio=load_mono_16k,
        create_speech_detector=split_vad.create,
        diarize=diarization,
        get_min_silence_sec=lambda: settings.line_breaks.min_silence_sec,
    )

    # 録音機には偽物の音量と画面の消灯の抑止とマイクと、話し声の判定を作る関数を渡す
    recorder = Recorder(
        lower_volume=volume.lower_volume,
        restore_volume=volume.restore_volume,
        inhibit_display=display.inhibit,
        release_display=display.release,
        open_input=cast("OpenInputFn", microphone.open_input),
        get_settings=lambda: settings.recording,
        create_speech_detector=vad.create,
        segment_stop_timeout=make_limit(WAIT_SEC),
    )

    # 呼び出し元へ返す出力先は、本物のタイムアウトと再送の回数で、再送の間隔だけ短くする
    callback_spec = next(spec for spec in OUTPUTS if spec.id == CALLBACK_OUTPUT_ID)
    callback_handler = partial(
        deliver_to_caller,
        post=partial(post_json, timeout=get_timeout(settings, "api.timeouts.callback_sec")),
        allowed_hosts=frozenset(),
        retry_count=CALLBACK_RETRY_COUNT,
        retry_base_sec=RETRY_BASE_SEC,
        sleep=time.sleep,
        jitter=lambda upper: upper,
    )
    outputs = (replace(callback_spec, handler=callback_handler),)

    def deliver_session(session: Session, outcome: TranscriptionOutcome) -> None:
        """Session を入口・出力先・コールバック先に分けて出力先の deliver へ渡す。"""
        deliver(
            session.entry,
            session.output_id,
            session.output_preset,
            session.callback_url,
            outcome,
            enabled_ids=frozenset(),
            outputs=outputs,
            preset_kinds=(),
        )

    def session_correct(text: str, glossary_preset: str | None) -> str:
        """文字を行に分け、文頭・文末の文言を削除してから用語集の行で補正し、改行でつなぎ直す。"""
        lines = [TranscriptLine(text=line, start_sec=None) for line in text.split("\n")]
        stripped = strip_edge_phrase_lines(lines, settings.edge_phrases)
        return "\n".join(line.text for line in apply_glossary_lines(stripped, session_glossary))

    deps = SessionDeps(
        start_recording=recorder.start,
        pause_recording=recorder.pause,
        resume_recording=recorder.resume,
        stop_recording=recorder.stop,
        discard_recording=recorder.discard,
        save_recording=partial(save_recording, history_enabled=True, paths=paths, now=clock),
        transcribe=transcribe_text(
            partial(
                transcribe, engine=engine_fn or engine, get_hint=lambda: None, split_audio=split
            )
        ),
        correct=session_correct,
        append_text=partial(append_text, paths=paths),
        deliver=deliver_session,
        notify=notify,
        now=clock,
        discard_temporary=partial(discard_temporary, paths=paths),
        report_progress=lambda position_sec, duration_sec: None,
        start_continuous_recording=partial(
            recorder.start_continuous, min_silence_sec=settings.api.continuous.min_silence_sec
        ),
        stop_continuous_recording=recorder.stop_continuous,
        restore_recording_volume=recorder.restore_volume,
        lower_recording_volume=recorder.lower_volume,
        clear_recording=recorder.clear,
        get_cancel_grace=lambda: timedelta(0),
        start_cancel_timer=_start_cancel_timer,
        probe_audio_file=lambda audio_path: None,
    )
    manager = SessionManager(deps, SESSION_LIMIT, CONTINUOUS_SESSION_LIMIT)

    # 本物の app を空きポートに立てる
    token = create_token()
    port = _free_port()
    session_api = SessionApiDeps(
        session_manager=manager,
        is_callback_allowed=partial(is_callback_allowed, allowed_hosts=frozenset()),
        glossary_preset_exists=lambda name: any(
            preset.name == name
            for preset in resolve_glossary_presets(settings, paths.settings_file.parent)
        ),
        check_options=partial(check_options, settings),
    )
    web = WebSettings(settings=settings)
    settings_dir = paths.settings_file.parent

    def web_correct_lines(
        lines: list[TranscriptLine], glossary_preset: str | None
    ) -> list[TranscriptLine]:
        """文頭・文末の文言を削除してから、ジョブのプリセット（None は設定で選んでいるプリセット）の用語集の行で行ごとに補正する。"""
        stripped = strip_edge_phrase_lines(lines, web.settings.edge_phrases)
        name = pick_glossary_preset(web.settings, settings_dir, requested=glossary_preset).name
        return apply_glossary_lines(stripped, web.preset_glossaries.get(name, web.glossary))

    def web_glossary_preset_exists(name: str) -> bool:
        """今の設定の用語集のプリセットの一覧に、その名前があるか。"""
        return any(
            preset.name == name for preset in resolve_glossary_presets(web.settings, settings_dir)
        )

    def web_list_glossary_presets() -> GlossaryPresetChoices:
        """今の設定の用語集のプリセットの名前の一覧と、設定で選んでいるプリセットの名前を返す。"""
        presets = resolve_glossary_presets(web.settings, settings_dir)
        active = pick_glossary_preset(web.settings, settings_dir)
        return GlossaryPresetChoices(
            presets=[preset.name for preset in presets], active=active.name
        )

    web_queue = WebJobQueue(
        WebTranscriptionDeps(
            store_audio=lambda job_id, source: store_web_audio(
                job_id, source, history_enabled=web.history_enabled, paths=paths, now=clock
            ),
            transcribe=partial(
                transcribe, engine=engine_fn or engine, get_hint=lambda: None, split_audio=split
            ),
            correct_lines=web_correct_lines,
            append_text=partial(append_text, paths=paths),
            discard_temporary=partial(discard_temporary, paths=paths),
            align_line_starts=partial(
                align_line_starts, load_audio=load_mono_16k, create_speech_detector=line_vad.create
            ),
        ),
        max_pending=web_max_pending,
        max_finished=web_max_finished,
    )
    web_tmp_dir = paths.tmp_dir / "web"
    if web_worker and web_enabled:
        web_queue.start(web_tmp_dir)
    else:
        web_tmp_dir.mkdir(parents=True, exist_ok=True)
    web_api = WebApiDeps(
        queue=web_queue,
        probe_audio=probe_audio,
        tmp_dir=web_tmp_dir,
        glossary_preset_exists=web_glossary_preset_exists,
        list_glossary_presets=web_list_glossary_presets,
        reports_progress=web_reports_progress,
        check_options=partial(check_options, settings),
        get_engine_info=partial(describe_engine, settings),
    )
    app = build_fastapi(
        session_api,
        token,
        port,
        glossary_tools=MagicMock(),
        web_api=web_api if web_enabled else None,
        allowed_web_origins=[WEB_ORIGIN],
        web_page_settings=WebPageSettings(
            request_timeout_sec=settings.api.web.timeouts.request_sec,
            upload_timeout_sec=settings.api.web.timeouts.upload_sec,
        ),
    )
    runner = ApiServerRunner(app, port, stop_grace_sec=3, stop_timeout=make_limit(5.0))
    assert runner.start(make_limit(START_TIMEOUT_SEC))
    http = httpx.Client(base_url=f"http://{LOOPBACK}:{port}", timeout=REQUEST_TIMEOUT_SEC)
    return Stack(
        token=token.get_secret_value(),
        port=port,
        manager=manager,
        recorder=recorder,
        microphone=microphone,
        volume=volume,
        display=display,
        engine=engine,
        receiver=receiver,
        clock=clock,
        paths=paths,
        notify=notify,
        runner=runner,
        http=http,
        vad=vad,
        web_queue=web_queue,
        web_tmp_dir=web_tmp_dir,
        web=web,
        settings=settings,
        diarization=diarization,
        split_vad=split_vad,
        line_vad=line_vad,
        glossary=session_glossary,
    )


def stop_stack(stack: Stack) -> None:
    """立てた app・受信先・クライアントを止める。残った録音セッションの録音は捨てる。"""
    stack.engine.release.set()
    stack.http.close()
    stack.runner.stop()
    stack.manager.close()
    stack.web_queue.close()
    stack.receiver.stop()


@dataclass
class EngineReply:
    """画面が取りに行くエンジンの情報（GET /web/engine）に返す応答。"""

    status: int = 200
    supports_diarize: bool = True
    supports_line_breaks: bool = True


@dataclass
class UploadReply:
    """画面の音声の送信（POST /web/transcriptions）に返す応答。"""

    status: int = 202
    body: dict[str, str] = field(default_factory=lambda: {"job_id": "job-1"})


@dataclass
class WebPage:
    """ブラウザで開いた画面と、差し替えた応答・受けた要求。"""

    page: Page
    engine_replies: list[EngineReply]
    """エンジンの情報の要求に、先頭から順に返す応答（最後の応答は以降も返す）。"""
    upload_reply: UploadReply
    engine_requests: int = 0
    """エンジンの情報を取りに来た回数。"""
    uploads: list[dict[str, str]] = field(default_factory=list)
    """送信された音声の要求ごとの、音声の外の multipart の項目。"""
    hung_requests: dict[str, int] = field(default_factory=dict)
    """応答を返さないパスと、先頭から何回の要求に返さないか。"""
    requests: list[str] = field(default_factory=list)
    """受けた要求のパス。受けた順。"""

    def load(self, *, reload: bool = False) -> None:
        """画面を開く（reload なら開き直す）。エンジンの情報などの取得を反映し、通信が止むまで待つ。"""
        if reload:
            self.page.reload(wait_until="networkidle")
        else:
            self.page.goto(WEB_PAGE_URL, wait_until="networkidle")

    def wait_for_requests(self, path: str, count: int) -> bool:
        """path の要求を count 回受けるまで、画面を動かしながら待ち、受けたかを返す。"""
        deadline = time.monotonic() + BROWSER_WAIT_MS / 1000
        while self.requests.count(path) < count and time.monotonic() < deadline:
            self.page.wait_for_timeout(50)
        return self.requests.count(path) >= count

    def handle(self, route: Route, stack: Stack) -> None:
        """エンジンの情報と音声の送信は差し替えた応答を返し、それ以外は立てた app へ転送する。"""
        request = route.request
        path = request.url.removeprefix(WEB_ORIGIN)
        self.requests.append(path)
        # 応答しない指定の回数の内: 応答を返さず、画面の時間切れに任せる
        if self.requests.count(path) <= self.hung_requests.get(path, 0):
            return
        # エンジンの情報: 差し替えた応答を順に返す
        if path == "/web/engine":
            reply = self.engine_replies[min(self.engine_requests, len(self.engine_replies) - 1)]
            self.engine_requests += 1
            route.fulfill(
                status=reply.status,
                json={
                    "engine": "local_whisper",
                    "model": "large-v3",
                    "supports_diarize": reply.supports_diarize,
                    "supports_line_breaks": reply.supports_line_breaks,
                },
            )
        # 音声の送信: 音声の外の項目を覚えて、差し替えた応答を返す
        elif path == "/web/transcriptions" and request.method == "POST":
            self.uploads.append(
                _form_fields(request.headers["content-type"], request.post_data_buffer or b"")
            )
            route.fulfill(status=self.upload_reply.status, json=self.upload_reply.body)
        # 結果の取得: 受け付けた件を待ちのまま返す
        elif path.startswith("/web/transcriptions/"):
            route.fulfill(
                status=200,
                json={"state": "queued", "progress": 0, "reports_progress": False},
            )
        # それ以外（画面・素材・用語集のプリセット）: 立てた app へ転送する
        else:
            route.fulfill(response=route.fetch(url=f"http://{LOOPBACK}:{stack.port}{path}"))


def _form_fields(content_type: str, body: bytes) -> dict[str, str]:
    """multipart/form-data の本文から、ファイルでない項目の名前と値を引く。"""
    message = BytesParser(policy=HTTP).parsebytes(
        f"Content-Type: {content_type}\r\n\r\n".encode() + body
    )
    return {
        str(part.get_param("name", header="content-disposition")): part.get_content()
        for part in message.iter_parts()
        if part.get_filename() is None
    }


def open_web_page(
    browser: Browser,
    stack: Stack,
    *,
    engine: list[EngineReply] | None = None,
    upload: UploadReply | None = None,
    stored: dict[str, str] | None = None,
    hung: dict[str, int] | None = None,
) -> WebPage:
    """新しいコンテキストで画面を開く。stored は開く前に端末（localStorage）へ入れる値、hung は応答を返さないパスと回数。"""
    context = browser.new_context()
    page = context.new_page()
    page.set_default_timeout(BROWSER_WAIT_MS)
    web_page = WebPage(
        page=page,
        engine_replies=engine or [EngineReply()],
        upload_reply=upload or UploadReply(),
        hung_requests=hung or {},
    )
    context.route(f"{WEB_ORIGIN}/**", lambda route: web_page.handle(route, stack))
    # 端末に覚えた値は、画面のスクリプトより先に入れる
    if stored:
        context.add_init_script(
            f"if (!sessionStorage.getItem('seeded')) {{"
            f" for (const [k, v] of Object.entries({json.dumps(stored)})) localStorage.setItem(k, v);"
            f" sessionStorage.setItem('seeded', '1'); }}"
        )
    web_page.load()
    return web_page


@dataclass
class OutputStack:
    """ホットキーの録音セッションを、配線した出力先へ届ける一式。キーボード・ブラウザのアダプタと間は偽物。"""

    manager: SessionManager
    adapters: MagicMock
    """呼ばれた順を 1 本の列で持つ親の Mock。`copy_to_clipboard`・`send_paste`・`send_enter`・`open_app_window`・`sleep` が偽物。"""
    notify: MagicMock
    engine: FakeEngine

    def confirm(self, output_id: str | None = None, preset: PresetBase | None = None) -> None:
        """ホットキーの録音セッションを始め、固定の出力先かカスタムプリセットを選んで確定する。"""
        self.manager.start("hotkey")
        self.manager.complete(output_id=output_id, preset=preset)

    def wait_for_idle(self) -> bool:
        """録音セッションが空（待機中）に戻るまで待ち、戻ったかを返す。"""
        return wait_until(lambda: self.manager.current() is None)

    def events(self) -> list[str]:
        """notify に渡された知らせの種類を、渡された順に返す。"""
        return [call.args[0] for call in self.notify.call_args_list]


def build_output_stack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings: Settings | None = None
) -> OutputStack:
    """ホットキーの録音セッションが、main.py の配線で作った出力先へ届く SessionManager を作る。"""
    settings = settings if settings is not None else load_test_default_settings()
    paths = resolve_app_paths(tmp_path)
    clock = Clock(START)
    microphone = FakeMicrophone()
    volume = FakeVolume()
    engine = FakeEngine()
    notify = MagicMock()

    # キーボード・ブラウザのアダプタと間は、呼ばれた順を 1 本の列で見られる偽物に差し替える
    adapters = MagicMock()
    monkeypatch.setattr(main_module, "copy_to_clipboard", adapters.copy_to_clipboard)
    monkeypatch.setattr(main_module, "send_enter", adapters.send_enter)
    # main.py が出力先へ渡す time.sleep だけを差し替える（待つ側の time.sleep は本物のまま）
    monkeypatch.setattr(main_module, "time", SimpleNamespace(sleep=adapters.sleep))

    recorder = Recorder(
        lower_volume=volume.lower_volume,
        restore_volume=volume.restore_volume,
        inhibit_display=lambda: None,
        release_display=lambda: None,
        open_input=cast("OpenInputFn", microphone.open_input),
        get_settings=lambda: settings.recording,
        create_speech_detector=VadScript().create,
        segment_stop_timeout=make_limit(WAIT_SEC),
    )
    enabled_ids = frozenset(output.id for output in settings.outputs if output.enabled)
    # main.py の build_handlers と同じ束を、偽物にした外部連携で組む
    output_deps = OutputDeps(
        copy=adapters.copy_to_clipboard,
        paste=make_paste(lambda: settings, adapters.send_paste),
        send_enter=adapters.send_enter,
        sleep=adapters.sleep,
        jitter=lambda upper: upper,
        post=post_json,
        get_settings=lambda: settings,
        notify_copied=lambda text: None,
        open_window=adapters.open_app_window,
        get_enter_delay_sec=lambda: read_enter_delay_sec(settings),
    )
    deliver_session = partial(
        deliver_session_outcome,
        enabled_ids=enabled_ids,
        outputs=wire_outputs(output_deps, OUTPUTS),
        preset_kinds=wire_preset_kinds(output_deps, PRESET_KINDS),
    )
    deps = SessionDeps(
        start_recording=recorder.start,
        pause_recording=recorder.pause,
        resume_recording=recorder.resume,
        stop_recording=recorder.stop,
        discard_recording=recorder.discard,
        save_recording=partial(save_recording, history_enabled=True, paths=paths, now=clock),
        transcribe=transcribe_text(
            partial(
                transcribe,
                engine=engine,
                get_hint=lambda: None,
                split_audio=partial(
                    split_audio,
                    load_audio=load_mono_16k,
                    create_speech_detector=VadScript().create,
                    diarize=_diarize_unused,
                    get_min_silence_sec=lambda: settings.line_breaks.min_silence_sec,
                ),
            )
        ),
        correct=lambda text, glossary_preset: text,
        append_text=partial(append_text, paths=paths),
        deliver=deliver_session,
        notify=notify,
        now=clock,
        discard_temporary=partial(discard_temporary, paths=paths),
        report_progress=lambda position_sec, duration_sec: None,
        start_continuous_recording=partial(
            recorder.start_continuous, min_silence_sec=settings.api.continuous.min_silence_sec
        ),
        stop_continuous_recording=recorder.stop_continuous,
        restore_recording_volume=recorder.restore_volume,
        lower_recording_volume=recorder.lower_volume,
        clear_recording=recorder.clear,
        get_cancel_grace=lambda: timedelta(0),
        start_cancel_timer=_start_cancel_timer,
        probe_audio_file=lambda audio_path: None,
    )
    return OutputStack(
        manager=SessionManager(deps, SESSION_LIMIT, CONTINUOUS_SESSION_LIMIT),
        adapters=adapters,
        notify=notify,
        engine=engine,
    )
