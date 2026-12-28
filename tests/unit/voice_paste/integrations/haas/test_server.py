"""integrations/haas/server.py（HaasServer.ensure_started・stop）の単体テスト。

送信先は httpx.MockTransport に、wsl.exe の起動と時計は偽物に差し替える。
"""

from __future__ import annotations

import itertools
import logging
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import httpx
import pytest

from tests.support.timeouts import make_limit
from voice_paste.shared.errors import EngineError

if TYPE_CHECKING:
    from voice_paste.integrations.haas.server import HaasServer

PORT = 47824
TICK_SEC = 1.0
CONCURRENT_START_SEC = 0.2
THREAD_WAIT_SEC = 10.0

START_TIMEOUT_SEC = 60.0
CONNECT_TIMEOUT_SEC = 10.0
START_KEY = "test.timeouts.start_sec"

Handler = Callable[[httpx.Request], httpx.Response]


class FakeClock:
    """呼ぶたびに進む時計。"""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        """今の時刻を返して進める。"""
        self.now += TICK_SEC
        return self.now


class FakeProcess:
    """終了コードを差し替えられ、終わらせた回数を覚える wsl.exe の偽物。"""

    def __init__(self) -> None:
        self.exit_code: int | None = None
        self.terminate_count = 0

    def poll(self) -> int | None:
        """終了コードを返却する。動いていれば None。"""
        return self.exit_code

    def terminate(self) -> None:
        """終わらせた回数を増やす。"""
        self.terminate_count += 1


@pytest.fixture(autouse=True)
def no_interval(monkeypatch: pytest.MonkeyPatch) -> None:
    """応答の確認の間隔を 0 にする。"""
    monkeypatch.setattr("voice_paste.integrations.haas.server.HAAS_HEALTH_INTERVAL_SEC", 0.0)


def _ready() -> httpx.Response:
    """設定と同じ起動の引数の /health の応答を返す。"""
    return httpx.Response(
        200, json={"ok": True, "model": "x/model", "dtype": "auto", "device": "cuda"}
    )


def _health(*steps: bool) -> Handler:
    """/health に台本（True は応答・False は接続エラー）を順に当て（尽きたら最後を繰り返す）、ほかは 202 を返す。"""
    script: Iterator[bool] = iter(steps)
    last = {"step": steps[0]}

    def handler(request: httpx.Request) -> httpx.Response:
        """/health は台本のとおり、ほかは 202。"""
        if request.url.path != "/health":
            return httpx.Response(202)
        last["step"] = next(script, last["step"])
        if not last["step"]:
            msg = "refused"
            raise httpx.ConnectError(msg)
        return _ready()

    return handler


def _make_server(
    handler: Handler,
    *,
    distribution: str = "Ubuntu-24.04",
    clock: Callable[[], float] | None = None,
    connect_timeout_sec: float = CONNECT_TIMEOUT_SEC,
) -> tuple[HaasServer, MagicMock]:
    """差し替えた HaasServer と wsl.exe の起動の偽物を返す。"""
    from voice_paste.integrations.haas.server import HaasServer
    from voice_paste.integrations.haas.settings import HaasSettings

    popen = MagicMock()
    popen.return_value.poll.return_value = None
    server = HaasServer(
        settings=HaasSettings(
            distribution=distribution,
            port=PORT,
            model="x/model",
            dtype="auto",
            device="cuda",
            short_audio_limit_sec=30.0,
            batch_size=64,
            alpha=2.0,
            guard=True,
            chunk_sec=30.0,
            search_sec=2.0,
            window_sec=0.1,
            separator="",
        ),
        start_timeout=make_limit(START_TIMEOUT_SEC, START_KEY),
        connect_timeout=make_limit(connect_timeout_sec),
        popen=popen,
        clock=clock or FakeClock(),
        transport=httpx.MockTransport(handler),
    )
    return server, popen


def test_ensure_started_when_already_running() -> None:
    """接続先が応答すれば起動しない（正常系）。"""
    # 準備
    paths: list[str] = []
    inner = _health(True)

    def handler(request: httpx.Request) -> httpx.Response:
        """パスを覚えて台本へ渡す。"""
        paths.append(request.url.path)
        return inner(request)

    server, popen = _make_server(handler)

    # 実行
    result = server.ensure_started()
    server.stop()

    # 検証
    assert result == ()
    popen.assert_not_called()
    assert "/shutdown" not in paths


def test_ensure_started_when_not_running() -> None:
    """応答が無ければ起動して応答を待つ（正常系）。"""
    from voice_paste.integrations.haas.server import HAAS_SERVER_DIR

    # 準備
    server, popen = _make_server(_health(False, True))

    # 実行
    server.ensure_started()

    # 検証
    assert popen.call_args.args[0] == [
        "wsl.exe",
        "-d",
        "Ubuntu-24.04",
        "--cd",
        str(HAAS_SERVER_DIR),
        "-e",
        "bash",
        "start.sh",
        "47824",
        "x/model",
        "auto",
        "cuda",
    ]


def test_ensure_started_when_default_distribution() -> None:
    """ディストリビューションが空なら -d を付けない（正常系）。"""
    # 準備
    server, popen = _make_server(_health(False, True), distribution="")

    # 実行
    server.ensure_started()

    # 検証
    assert "-d" not in popen.call_args.args[0]


def test_ensure_started_when_wsl_missing() -> None:
    """wsl.exe を起動できない（異常系）。"""
    # 準備
    server, popen = _make_server(_health(False))
    popen.side_effect = FileNotFoundError("wsl.exe")

    # 実行・検証
    with pytest.raises(EngineError):
        server.ensure_started()


def test_ensure_started_when_script_failed() -> None:
    """起動スクリプトが失敗して終わる（異常系）。"""
    # 準備
    server, popen = _make_server(_health(False))
    popen.return_value.poll.return_value = 1

    # 実行・検証
    with pytest.raises(EngineError):
        server.ensure_started()


def test_ensure_started_when_timeout() -> None:
    """待ち時間までに応答が無い（異常系）。"""
    # 準備
    server, popen = _make_server(_health(False))

    # 実行・検証
    with pytest.raises(EngineError, match="60 秒") as exc_info:
        server.ensure_started()
    assert START_KEY in str(exc_info.value)
    popen.return_value.terminate.assert_called_once()


def test_ensure_started_when_health_hangs() -> None:
    """応答しない確認は、起動の残り時間で打ち切る（異常系）。"""
    # 準備: 起動した時刻は 0 秒、その後の時刻は常に 50 秒にする
    timeouts: list[object] = []
    inner = _health(False, True)

    def handler(request: httpx.Request) -> httpx.Response:
        """要求の待つ上限を覚えて台本へ渡す。"""
        timeouts.append(cast("object", request.extensions["timeout"]))
        return inner(request)

    clock = MagicMock(side_effect=itertools.chain([0.0], itertools.repeat(50.0)))
    server, _popen = _make_server(handler, clock=clock, connect_timeout_sec=60.0)

    # 実行
    server.ensure_started()

    # 検証
    assert timeouts == [
        {"connect": 60.0, "read": 60.0, "write": 60.0, "pool": 60.0},
        {"connect": 10.0, "read": 10.0, "write": 10.0, "pool": 10.0},
    ]


def test_stop() -> None:
    """起動したサーバーを止める（正常系）。"""
    # 準備
    calls: list[tuple[str, str]] = []
    inner = _health(False, True)

    def handler(request: httpx.Request) -> httpx.Response:
        """方法とパスを覚えて台本へ渡す。"""
        calls.append((request.method, request.url.path))
        return inner(request)

    server, popen = _make_server(handler)
    server.ensure_started()

    # 実行
    server.stop()

    # 検証
    assert calls.count(("POST", "/shutdown")) == 1
    popen.return_value.terminate.assert_not_called()


def test_stop_when_unreachable() -> None:
    """/shutdown が届かなくても例外を出さず、wsl.exe を終わらせる（正常系）。"""
    # 準備
    inner = _health(False, True)

    def handler(request: httpx.Request) -> httpx.Response:
        """/shutdown は接続エラー、/health は台本のとおり。"""
        if request.url.path == "/shutdown":
            msg = "refused"
            raise httpx.ConnectError(msg)
        return inner(request)

    server, popen = _make_server(handler)
    server.ensure_started()

    # 実行
    server.stop()

    # 検証
    popen.return_value.terminate.assert_called_once()


def test_stop_when_loading() -> None:
    """起動の待ちの間に止めると wsl.exe を終わらせる（正常系）。"""
    # 準備（2 回目の /health の間に別スレッドから stop を呼ぶ）
    health_count = 0
    servers: list[HaasServer] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """/health も /shutdown も接続エラー。"""
        nonlocal health_count
        if request.url.path == "/health":
            health_count += 1
            if health_count == 2:
                stopper = threading.Thread(target=servers[0].stop)
                stopper.start()
                stopper.join()
        msg = "refused"
        raise httpx.ConnectError(msg)

    server, popen = _make_server(handler)
    servers.append(server)

    # 実行・検証
    with pytest.raises(EngineError):
        server.ensure_started()
    popen.return_value.terminate.assert_called()


def test_ensure_started_when_running_differs(caplog: pytest.LogCaptureFixture) -> None:
    """動いているサーバーが設定と違う（正常系）。"""
    # 準備
    body = {"ok": True, "model": "x/model", "dtype": "float32", "device": "cpu"}
    server, popen = _make_server(lambda _request: httpx.Response(200, json=body))

    # 実行
    with caplog.at_level(logging.WARNING):
        result = server.ensure_started()

    # 検証
    assert result == ("dtype", "device")
    popen.assert_not_called()
    assert [record.levelno for record in caplog.records] == [logging.WARNING]


def test_ensure_started_when_running_without_fields() -> None:
    """動いているサーバーが dtype・device を返さない（正常系）。"""
    # 準備
    body = {"ok": True, "model": "x/model"}
    server, popen = _make_server(lambda _request: httpx.Response(200, json=body))

    # 実行
    result = server.ensure_started()

    # 検証
    assert result == ("dtype", "device")
    popen.assert_not_called()


def test_ensure_started_when_restarting(caplog: pytest.LogCaptureFixture) -> None:
    """起動したサーバーが終了していれば再起動する（正常系）。"""
    # 準備（1 回目の起動の後に wsl.exe が 134 で終わり、2 回目の起動では動き続ける）
    server, popen = _make_server(_health(False, True, False, True))
    first = FakeProcess()
    popen.side_effect = [first, FakeProcess()]
    server.ensure_started()
    first.exit_code = 134

    # 実行
    with caplog.at_level(logging.WARNING):
        result = server.ensure_started()

    # 検証
    assert result == ()
    assert popen.call_count == 2
    assert popen.call_args_list[0] == popen.call_args_list[1]
    assert [record.levelno for record in caplog.records] == [logging.WARNING]
    assert "134" in caplog.text
    assert first.terminate_count == 0


def test_ensure_started_when_previous_process_alive() -> None:
    """応答しないサーバーの wsl.exe が動いていれば、終わらせてから起動する（正常系）。"""
    # 準備（2 回目の起動の時点で、前の wsl.exe を終わらせた回数を覚える）
    server, popen = _make_server(_health(False, True, False, True))
    first = FakeProcess()
    terminated_at_start: list[int] = []

    def start(*_args: object, **_kwargs: object) -> FakeProcess:
        """1 回目は前の wsl.exe、2 回目は別の wsl.exe を返却する。"""
        terminated_at_start.append(first.terminate_count)
        return first if len(terminated_at_start) == 1 else FakeProcess()

    popen.side_effect = start
    server.ensure_started()

    # 実行
    server.ensure_started()

    # 検証
    assert terminated_at_start == [0, 1]
    assert first.terminate_count == 1


def test_ensure_started_when_stopped() -> None:
    """止めた後は起動しない（異常系）。"""
    # 準備
    server, popen = _make_server(_health(False))
    server.stop()

    # 実行・検証
    with pytest.raises(EngineError, match="止め"):
        server.ensure_started()
    popen.assert_not_called()


def test_ensure_started_when_concurrent() -> None:
    """同時に呼ばれても 1 つのみ起動する（正常系）。"""
    # 準備（2 つのスレッドがそろってから呼び、起動の途中にもう一方が確認へ進める間を作る）
    started = threading.Event()
    barrier = threading.Barrier(2)

    def handler(_request: httpx.Request) -> httpx.Response:
        """起動するまでは接続エラー、起動した後は 200。"""
        if not started.is_set():
            msg = "refused"
            raise httpx.ConnectError(msg)
        return _ready()

    server, popen = _make_server(handler)

    def start(*_args: object, **_kwargs: object) -> FakeProcess:
        """もう一方のスレッドが追い付く時間を置いてから、起動したことにする。"""
        time.sleep(CONCURRENT_START_SEC)
        started.set()
        return FakeProcess()

    popen.side_effect = start

    def ensure() -> tuple[str, ...]:
        """2 つのスレッドをそろえてから確認を呼ぶ。"""
        barrier.wait(THREAD_WAIT_SEC)
        return server.ensure_started()

    # 実行
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(ensure), executor.submit(ensure)]
        results = [future.result(THREAD_WAIT_SEC) for future in futures]

    # 検証
    assert results == [(), ()]
    popen.assert_called_once()


def test_stop_when_started_server_exited() -> None:
    """起動したサーバーが終了していれば、別に起動されたサーバーを止めない（正常系）。"""
    # 準備
    paths: list[str] = []
    inner = _health(False, True)

    def handler(request: httpx.Request) -> httpx.Response:
        """パスを覚えて台本へ渡す。"""
        paths.append(request.url.path)
        return inner(request)

    server, popen = _make_server(handler)
    process = FakeProcess()
    popen.side_effect = [process]
    server.ensure_started()
    process.exit_code = 134

    # 実行
    server.stop()

    # 検証
    assert "/shutdown" not in paths
    assert process.terminate_count == 0
