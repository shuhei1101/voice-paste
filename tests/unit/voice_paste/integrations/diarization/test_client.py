"""integrations/diarization/client.py（DiarizationWorkerClient の diarize・stop_if_idle・close）の単体テスト。

子プロセス（subprocess.Popen）は、標準入出力の JSON Lines で応答する偽物に差し替える。
torch・transformers が環境にあるかの確認（importlib.util.find_spec）は、既定で「ある」に差し替える。
"""

from __future__ import annotations

import importlib.util
import logging
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import pytest

from tests.support.timeouts import TEST_TIMEOUT_KEY, make_limit
from tests.unit.voice_paste.integrations.worker_fakes import (
    BackgroundCall,
    FakePopen,
    FakeProcess,
    wait_until_received,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from pydantic import JsonValue

    from voice_paste.integrations.diarization.client import DiarizationWorkerClient

BASE_ENVIRON: Mapping[str, str] = {"PATH": "C:/base"}
"""窓口へ引き渡す、子プロセスの環境の元にする環境変数の既定。"""

PASSED_ENV_KEY = "VOICE_PASTE_TEST_PASSED"
"""引き渡した環境変数が子プロセスの環境に残ることを確かめるキー。"""

PASSED_ENV_VALUE = "passed"
"""PASSED_ENV_KEY の値。"""

READY_TIMEOUT_SEC = 10.0
RESULT_TIMEOUT_SEC = 10.0
RESULT_KEY = "test.timeouts.result_sec"
SHORT_TIMEOUT_SEC = 0.1
STOP_TIMEOUT_SEC = 0.1
IDLE_STOP_SEC = 60.0
CALL_TIMEOUT_SEC = 10.0
AUDIO_PATH = Path("whole.wav")
TURNS: list[JsonValue] = [
    {"start": 0.0, "end": 1.5, "speaker": 0},
    {"start": 1.5, "end": 3.0, "speaker": 1},
]


class FakeClock:
    """単調時計の偽物。advance で進める。"""

    def __init__(self) -> None:
        self._now = 1000.0

    def now(self) -> float:
        """今の秒を返す。"""
        return self._now

    def advance(self, seconds: float) -> None:
        """秒を進める。"""
        self._now += seconds


# === 子プロセスの台本 ===


def ready_worker(process: FakeProcess, message: dict[str, JsonValue]) -> None:
    """config に ready、diarize に 2 つの話者の範囲を返す、正常なワーカー。"""
    if message["type"] == "config":
        process.reply("ready")
    elif message["type"] == "diarize":
        process.reply("result", turns=TURNS)


def crash_on_diarize_worker(process: FakeProcess, message: dict[str, JsonValue]) -> None:
    """ready は返すが、diarize の応答の途中で終わる（落ちる）ワーカー。"""
    if message["type"] == "config":
        process.reply("ready")
    elif message["type"] == "diarize":
        process.finish(1)


def error_on_diarize_worker(process: FakeProcess, message: dict[str, JsonValue]) -> None:
    """ready は返すが、diarize に error を返して動き続けるワーカー。"""
    if message["type"] == "config":
        process.reply("ready")
    elif message["type"] == "diarize":
        process.reply("error", message="分けられない")


def silent_on_diarize_worker(process: FakeProcess, message: dict[str, JsonValue]) -> None:
    """ready は返すが、diarize に何も返さないワーカー。"""
    if message["type"] == "config":
        process.reply("ready")


def model_load_failed_worker(process: FakeProcess, message: dict[str, JsonValue]) -> None:
    """config に ready ではなく error を返して終わるワーカー。"""
    if message["type"] == "config":
        process.reply("error", message="モデルを取得できない")
        process.finish(1)


def silent_worker(process: FakeProcess, message: dict[str, JsonValue]) -> None:
    """何も返さないワーカー。"""


def gated_worker(gate: threading.Event, *, gated_from: int = 1) -> Callable[..., None]:
    """gated_from 件目以降の diarize には、gate が立つまで結果を返さないワーカーを作る。"""
    received: list[int] = []

    def script(process: FakeProcess, message: dict[str, JsonValue]) -> None:
        """config に ready を返し、diarize の結果を gate で止める。"""
        if message["type"] == "config":
            process.reply("ready")
        elif message["type"] == "diarize":
            received.append(1)
            if len(received) < gated_from:
                process.reply("result", turns=TURNS)
                return

            def reply_after_gate() -> None:
                """gate が立ったら結果を返す（その前に終わっていれば何もしない）。"""
                gate.wait(CALL_TIMEOUT_SEC)
                if process.returncode is None:
                    process.reply("result", turns=TURNS)

            threading.Thread(target=reply_after_gate, daemon=True).start()

    return script


# === 共通の準備 ===


def _find_nothing(name: str, package: str | None = None) -> None:
    """どのパッケージも環境に無いことにする find_spec。"""


@pytest.fixture(autouse=True)
def installed_dependencies(monkeypatch: pytest.MonkeyPatch) -> None:
    """torch・transformers が環境にあることにする（それ以外の名前は本物の find_spec に任せる）。"""
    real_find_spec = importlib.util.find_spec

    def find_spec(name: str, package: str | None = None) -> object:
        """torch・transformers なら仕様があることにする。"""
        if name in {"torch", "transformers"}:
            return SimpleNamespace(name=name)
        return real_find_spec(name, package)

    monkeypatch.setattr(importlib.util, "find_spec", find_spec)


@pytest.fixture
def clock() -> FakeClock:
    """単調時計の偽物を返す。"""
    return FakeClock()


@pytest.fixture
def make_client(tmp_path: Path, clock: FakeClock) -> Callable[..., DiarizationWorkerClient]:
    """DiarizationWorkerClient を作る関数を返す（待つ時間は短くし、時計は偽物にする）。"""

    def _make_client(
        *,
        ready_timeout_sec: float = READY_TIMEOUT_SEC,
        result_timeout_sec: float = RESULT_TIMEOUT_SEC,
        stop_timeout_sec: float = STOP_TIMEOUT_SEC,
        environ: Mapping[str, str] = BASE_ENVIRON,
    ) -> DiarizationWorkerClient:
        """既定の引数に、渡した待つ時間と環境変数を重ねて DiarizationWorkerClient を作る。"""
        from voice_paste.integrations.diarization.client import DiarizationWorkerClient

        return DiarizationWorkerClient(
            model_id="nvidia/Nemotron-3-Diarization",
            log_dir=tmp_path / "log",
            ready_timeout=make_limit(ready_timeout_sec),
            result_timeout=make_limit(result_timeout_sec, RESULT_KEY),
            stop_timeout=make_limit(stop_timeout_sec),
            idle_stop_sec=IDLE_STOP_SEC,
            environ=environ,
            now=clock.now,
        )

    return _make_client


@pytest.fixture
def install_popen(monkeypatch: pytest.MonkeyPatch) -> Callable[..., FakePopen]:
    """subprocess.Popen を、渡した子プロセスを順に返す偽物に差し替える関数を返す。"""

    def _install(*processes: FakeProcess) -> FakePopen:
        """差し替えて、起動の記録を持つ偽物を返す。"""
        fake_popen = FakePopen(*processes)
        monkeypatch.setattr(subprocess, "Popen", fake_popen)
        return fake_popen

    return _install


# === diarize ===


def test_diarize(
    make_client: Callable[..., DiarizationWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """最初の依頼で起動し、範囲を返却する（正常系）。"""
    from voice_paste.shared.types import SpeakerTurn

    # 準備
    process = FakeProcess(ready_worker)
    fake_popen = install_popen(process)
    client = make_client(environ={**BASE_ENVIRON, PASSED_ENV_KEY: PASSED_ENV_VALUE})

    # 実行
    turns = client.diarize(AUDIO_PATH)

    # 検証
    assert turns == [
        SpeakerTurn(start=0.0, end=1.5, speaker=0),
        SpeakerTurn(start=1.5, end=3.0, speaker=1),
    ]
    assert process.received[0]["type"] == "config"
    assert len(fake_popen.calls) == 1
    environment = cast("dict[str, str]", fake_popen.calls[0][1]["env"])
    assert environment[PASSED_ENV_KEY] == PASSED_ENV_VALUE


def test_diarize_when_started(
    make_client: Callable[..., DiarizationWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """起動済みなら起動しない（正常系）。"""
    # 準備
    fake_popen = install_popen(FakeProcess(ready_worker))
    client = make_client()

    # 実行
    client.diarize(AUDIO_PATH)
    client.diarize(AUDIO_PATH)

    # 検証
    assert len(fake_popen.calls) == 1


def test_diarize_when_not_installed(
    monkeypatch: pytest.MonkeyPatch,
    make_client: Callable[..., DiarizationWorkerClient],
    install_popen: Callable[..., FakePopen],
) -> None:
    """依存が無ければ起動せずに EngineError（異常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備
    monkeypatch.setattr(importlib.util, "find_spec", _find_nothing)
    fake_popen = install_popen(FakeProcess(ready_worker))
    client = make_client()

    # 実行・検証
    with pytest.raises(EngineError, match="uv sync --extra diarization"):
        client.diarize(AUDIO_PATH)
    assert fake_popen.calls == []


def test_diarize_when_model_load_failed(
    make_client: Callable[..., DiarizationWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """ready の代わりに error が届いたら EngineError（異常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備
    install_popen(FakeProcess(model_load_failed_worker))
    client = make_client()

    # 実行・検証
    with pytest.raises(EngineError, match="モデルを取得できない"):
        client.diarize(AUDIO_PATH)


def test_diarize_when_worker_crashed_once(
    make_client: Callable[..., DiarizationWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """1 回落ちても再起動で結果を得る（正常系）。"""
    # 準備
    fake_popen = install_popen(FakeProcess(crash_on_diarize_worker), FakeProcess(ready_worker))
    client = make_client()

    # 実行
    turns = client.diarize(AUDIO_PATH)

    # 検証
    assert len(turns) == 2
    assert len(fake_popen.calls) == 2


def test_diarize_when_retry_crashed(
    make_client: Callable[..., DiarizationWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """再送も異常終了したら EngineError（異常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備
    fake_popen = install_popen(
        FakeProcess(crash_on_diarize_worker), FakeProcess(crash_on_diarize_worker)
    )
    client = make_client()

    # 実行・検証
    with pytest.raises(EngineError):
        client.diarize(AUDIO_PATH)
    assert len(fake_popen.calls) == 2


def test_diarize_when_worker_error(
    make_client: Callable[..., DiarizationWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """ワーカーが error を返却したら再起動せずに EngineError（異常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備
    fake_popen = install_popen(FakeProcess(error_on_diarize_worker))
    client = make_client()

    # 実行・検証
    with pytest.raises(EngineError, match="分けられない"):
        client.diarize(AUDIO_PATH)
    assert len(fake_popen.calls) == 1


def test_diarize_when_closed(
    make_client: Callable[..., DiarizationWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """close の後は起動しない（異常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備
    fake_popen = install_popen(FakeProcess(ready_worker))
    client = make_client()
    client.close()

    # 実行・検証
    with pytest.raises(EngineError, match="止められています"):
        client.diarize(AUDIO_PATH)
    assert fake_popen.calls == []


def test_diarize_when_ready_timeout(
    make_client: Callable[..., DiarizationWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """ready が上限までに届かなければ子プロセスを止めて EngineError（異常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備
    process = FakeProcess(silent_worker)
    install_popen(process)
    client = make_client(ready_timeout_sec=SHORT_TIMEOUT_SEC)

    # 実行・検証
    with pytest.raises(EngineError, match=r"0\.1 秒") as exc_info:
        client.diarize(AUDIO_PATH)
    assert TEST_TIMEOUT_KEY in str(exc_info.value)
    assert process.poll() is not None


def test_diarize_when_result_timeout(
    make_client: Callable[..., DiarizationWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """結果が上限までに届かなければ、止めて再送しない（異常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備（1 つ目の子プロセスは ready の後に何も返さない）
    hung = FakeProcess(silent_on_diarize_worker)
    fake_popen = install_popen(hung, FakeProcess(ready_worker))
    client = make_client(result_timeout_sec=SHORT_TIMEOUT_SEC)

    # 実行
    with pytest.raises(EngineError, match=r"0\.1 秒") as exc_info:
        client.diarize(AUDIO_PATH)
    started_after_timeout = len(fake_popen.calls)
    turns = client.diarize(AUDIO_PATH)

    # 検証
    assert RESULT_KEY in str(exc_info.value)
    assert hung.poll() is not None
    assert started_after_timeout == 1
    assert len(turns) == 2
    assert len(fake_popen.calls) == 2


def test_diarize_when_hung_worker_ignores_terminate(
    make_client: Callable[..., DiarizationWorkerClient],
    install_popen: Callable[..., FakePopen],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """応答しない子プロセスが terminate でも終了しなければ、上限をログに書いて kill する（異常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備（子プロセスは ready の後に何も返さず、terminate しても終了しない）
    caplog.set_level(logging.WARNING)
    hung = FakeProcess(silent_on_diarize_worker, terminate_ends=False)
    install_popen(hung)
    client = make_client(result_timeout_sec=SHORT_TIMEOUT_SEC, stop_timeout_sec=0.2)

    # 実行
    with pytest.raises(EngineError, match=r"0\.1 秒"):
        client.diarize(AUDIO_PATH)

    # 検証
    assert hung.signals == ["terminate", "kill"]
    assert "0.2 秒" in caplog.text
    assert TEST_TIMEOUT_KEY in caplog.text


# === stop_if_idle ===


def test_stop_if_idle(
    clock: FakeClock,
    make_client: Callable[..., DiarizationWorkerClient],
    install_popen: Callable[..., FakePopen],
) -> None:
    """上限の時間がたった子プロセスを止める（正常系）。"""
    # 準備
    first = FakeProcess(ready_worker)
    fake_popen = install_popen(first, FakeProcess(ready_worker))
    client = make_client()
    client.diarize(AUDIO_PATH)
    clock.advance(60.0)

    # 実行
    stopped = client.stop_if_idle()

    # 検証
    assert stopped is True
    assert first.stdin.closed is True
    client.diarize(AUDIO_PATH)
    assert len(fake_popen.calls) == 2


def test_stop_if_idle_when_not_elapsed(
    clock: FakeClock,
    make_client: Callable[..., DiarizationWorkerClient],
    install_popen: Callable[..., FakePopen],
) -> None:
    """上限の時間の前は止めない（正常系）。"""
    # 準備
    process = FakeProcess(ready_worker)
    install_popen(process)
    client = make_client()
    client.diarize(AUDIO_PATH)
    clock.advance(59.0)

    # 実行
    stopped = client.stop_if_idle()

    # 検証
    assert stopped is False
    assert process.stdin.closed is False


def test_stop_if_idle_when_processing(
    clock: FakeClock,
    make_client: Callable[..., DiarizationWorkerClient],
    install_popen: Callable[..., FakePopen],
) -> None:
    """処理中は止めない（正常系）。"""
    # 準備（1 件目は処理を終え、2 件目は gate が立つまで結果を返さない）
    gate = threading.Event()
    process = FakeProcess(gated_worker(gate, gated_from=2))
    install_popen(process)
    client = make_client()
    client.diarize(AUDIO_PATH)
    call = BackgroundCall(lambda: client.diarize(AUDIO_PATH))
    wait_until_received(process, "diarize", count=2)
    clock.advance(120.0)

    # 実行
    stopped = client.stop_if_idle()

    # 検証
    gate.set()
    assert stopped is False
    assert call.finished_within(CALL_TIMEOUT_SEC)
    assert call.error is None
    assert call.result is not None


def test_stop_if_idle_when_not_started(
    make_client: Callable[..., DiarizationWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """起動していなければ何もしない（正常系）。"""
    # 準備
    fake_popen = install_popen(FakeProcess(ready_worker))
    client = make_client()

    # 実行
    stopped = client.stop_if_idle()

    # 検証
    assert stopped is False
    assert fake_popen.calls == []


def test_stop_if_idle_when_worker_hangs(
    clock: FakeClock,
    make_client: Callable[..., DiarizationWorkerClient],
    install_popen: Callable[..., FakePopen],
) -> None:
    """標準入力を閉じても終了しなければ terminate・kill する（正常系）。"""
    # 準備
    process = FakeProcess(ready_worker, hangs_on_close=True, terminate_ends=False)
    install_popen(process)
    client = make_client(stop_timeout_sec=STOP_TIMEOUT_SEC)
    client.diarize(AUDIO_PATH)
    clock.advance(60.0)

    # 実行
    stopped = client.stop_if_idle()

    # 検証
    assert process.signals == ["terminate", "kill"]
    assert stopped is True


# === close ===


def test_close(
    make_client: Callable[..., DiarizationWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """子プロセスを止める（正常系）。"""
    # 準備
    process = FakeProcess(ready_worker)
    install_popen(process)
    client = make_client()
    client.diarize(AUDIO_PATH)

    # 実行
    client.close()

    # 検証
    assert process.stdin.closed is True


def test_close_when_diarizing(
    make_client: Callable[..., DiarizationWorkerClient], install_popen: Callable[..., FakePopen]
) -> None:
    """処理中に止めても再起動しない（正常系）。"""
    from voice_paste.shared.errors import EngineError

    # 準備
    gate = threading.Event()
    process = FakeProcess(gated_worker(gate))
    fake_popen = install_popen(process)
    client = make_client()
    call = BackgroundCall(lambda: client.diarize(AUDIO_PATH))
    wait_until_received(process, "diarize")

    # 実行
    client.close()

    # 検証
    assert call.finished_within(CALL_TIMEOUT_SEC)
    assert isinstance(call.error, EngineError)
    assert len(fake_popen.calls) == 1
    gate.set()
