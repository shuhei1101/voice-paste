"""server/runner.py（ApiServerRunner の start・stop）の単体テスト。

127.0.0.1 の空きポートで本物の uvicorn を立てる（GET だけを返す小さな app）。
"""

from __future__ import annotations

import asyncio
import logging
import socket
import threading
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import httpx
import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.responses import StreamingResponse

from tests.support.timeouts import TEST_TIMEOUT_KEY, make_limit

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator

    from voice_paste.server.runner import ApiServerRunner

START_TIMEOUT_SEC = 10.0
STOP_GRACE_SEC = 1
STOP_TIMEOUT_SEC = 10.0
REQUEST_TIMEOUT_SEC = 10.0
LOOPBACK = "127.0.0.1"


def _free_port() -> int:
    """127.0.0.1 の空きポートを 1 つ返す。"""
    with socket.socket() as probe:
        probe.bind((LOOPBACK, 0))
        return int(probe.getsockname()[1])


def _make_app() -> FastAPI:
    """GET /ping だけを返す小さな app を作る。"""
    app = FastAPI()

    @app.get("/ping")
    def ping() -> dict[str, str]:
        """疎通の確認に応答する。"""
        return {"status": "ok"}

    return app


def _make_endless_app() -> FastAPI:
    """GET /endless が、1 行を返した後に応答を終えない小さな app を作る。"""
    app = FastAPI()

    async def endless() -> AsyncIterator[bytes]:
        """1 行を返した後、終わらずに待つ。"""
        yield b"started\n"
        await asyncio.Event().wait()

    @app.get("/endless")
    def stream() -> StreamingResponse:
        """終わらない応答を返す。"""
        return StreamingResponse(endless())

    return app


def _error_logs(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    """アプリ（voice_paste）が出した ERROR のログを返す。"""
    return [
        record
        for record in caplog.records
        if record.levelno == logging.ERROR and record.name.startswith("voice_paste")
    ]


@pytest.fixture
def runners() -> Iterator[list[ApiServerRunner]]:
    """テストで作った ApiServerRunner を、テストの後に止める。"""
    created: list[ApiServerRunner] = []
    yield created
    for runner in created:
        runner.stop()


def test_start(runners: list[ApiServerRunner]) -> None:
    """空きポートなら待ち受けを始める（正常系）。"""
    from voice_paste.server.runner import ApiServerRunner

    # 準備
    port = _free_port()
    runner = ApiServerRunner(
        _make_app(), port, stop_grace_sec=STOP_GRACE_SEC, stop_timeout=make_limit(STOP_TIMEOUT_SEC)
    )
    runners.append(runner)

    # 実行
    started = runner.start(make_limit(START_TIMEOUT_SEC))

    # 検証
    assert started is True
    response = httpx.get(f"http://{LOOPBACK}:{port}/ping", timeout=REQUEST_TIMEOUT_SEC)
    assert response.status_code == 200


def test_start_when_port_in_use(
    runners: list[ApiServerRunner], caplog: pytest.LogCaptureFixture
) -> None:
    """ポートが使われていれば False（正常系）。"""
    from voice_paste.server.runner import ApiServerRunner

    # 準備
    caplog.set_level(logging.ERROR)
    port = _free_port()
    runner = ApiServerRunner(
        _make_app(), port, stop_grace_sec=STOP_GRACE_SEC, stop_timeout=make_limit(STOP_TIMEOUT_SEC)
    )
    runners.append(runner)

    # 実行・検証
    with socket.socket() as occupier:
        occupier.bind((LOOPBACK, port))
        occupier.listen()
        started = runner.start(make_limit(START_TIMEOUT_SEC))
    assert started is False
    assert len(_error_logs(caplog)) == 1


def test_start_when_timeout(
    runners: list[ApiServerRunner],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """上限までに始められなければ False（異常系）。"""
    from voice_paste.server.runner import ApiServerRunner

    # 準備: uvicorn が待ち受けを始めないまま、上限を過ぎても動き続ける
    async def _never_start(_self: uvicorn.Server, _sockets: object = None) -> None:
        """待ち受けを始めずに、上限より長い時間の後に終わる。"""
        await asyncio.sleep(0.5)

    caplog.set_level(logging.ERROR)
    monkeypatch.setattr(uvicorn.Server, "serve", _never_start)
    runner = ApiServerRunner(
        _make_app(),
        _free_port(),
        stop_grace_sec=STOP_GRACE_SEC,
        stop_timeout=make_limit(STOP_TIMEOUT_SEC),
    )
    runners.append(runner)

    # 実行
    started = runner.start(make_limit(0.1))

    # 検証
    assert started is False
    assert "0.1 秒" in caplog.text
    assert TEST_TIMEOUT_KEY in caplog.text


def test_stop(runners: list[ApiServerRunner]) -> None:
    """止めるとポートが空く（正常系）。"""
    from voice_paste.server.runner import ApiServerRunner

    # 準備
    port = _free_port()
    runner = ApiServerRunner(
        _make_app(), port, stop_grace_sec=STOP_GRACE_SEC, stop_timeout=make_limit(STOP_TIMEOUT_SEC)
    )
    runners.append(runner)
    assert runner.start(make_limit(START_TIMEOUT_SEC)) is True

    # 実行
    runner.stop()

    # 検証
    assert not runner.is_alive()
    with socket.socket() as reopened:
        reopened.bind((LOOPBACK, port))


def test_stop_when_connection_open(runners: list[ApiServerRunner]) -> None:
    """開いたままの接続があっても、上限の中で止まる（正常系）。"""
    from voice_paste.server.runner import ApiServerRunner

    # 準備
    port = _free_port()
    runner = ApiServerRunner(
        _make_endless_app(),
        port,
        stop_grace_sec=STOP_GRACE_SEC,
        stop_timeout=make_limit(STOP_TIMEOUT_SEC),
    )
    runners.append(runner)
    assert runner.start(make_limit(START_TIMEOUT_SEC)) is True

    # 実行: 応答の始まりを受け取り、接続を開いたまま止める
    with httpx.stream(
        "GET", f"http://{LOOPBACK}:{port}/endless", timeout=REQUEST_TIMEOUT_SEC
    ) as response:
        lines = response.iter_lines()  # 手放すと接続が閉じるため、止め終えるまで持つ
        first_line = next(lines)
        runner.stop()

    # 検証
    assert first_line == "started"
    assert not runner.is_alive()
    reopened = ApiServerRunner(
        _make_app(), port, stop_grace_sec=STOP_GRACE_SEC, stop_timeout=make_limit(STOP_TIMEOUT_SEC)
    )
    runners.append(reopened)
    assert reopened.start(make_limit(START_TIMEOUT_SEC)) is True


def test_stop_when_not_started() -> None:
    """始めていなければ何もしない（正常系）。"""
    from voice_paste.server.runner import ApiServerRunner

    # 準備
    runner = ApiServerRunner(
        _make_app(),
        _free_port(),
        stop_grace_sec=STOP_GRACE_SEC,
        stop_timeout=make_limit(STOP_TIMEOUT_SEC),
    )

    # 実行・検証
    runner.stop()


def test_stop_when_thread_hangs(
    runners: list[ApiServerRunner],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """スレッドが上限までに終わらなくても戻る（正常系）。"""
    from voice_paste.server.runner import ApiServerRunner

    # 準備: スレッドの終わりを待つ join が、終わらないまま戻る
    caplog.set_level(logging.WARNING)
    runner = ApiServerRunner(
        _make_app(), _free_port(), stop_grace_sec=STOP_GRACE_SEC, stop_timeout=make_limit(0.1)
    )
    runners.append(runner)
    assert runner.start(make_limit(START_TIMEOUT_SEC)) is True
    join = MagicMock()
    with monkeypatch.context() as patched:
        patched.setattr(threading.Thread, "join", join)
        patched.setattr(threading.Thread, "is_alive", MagicMock(return_value=True))

        # 実行（例外が出ない）
        runner.stop()

    # 検証
    join.assert_called_once_with(0.1)
    assert "0.1 秒" in caplog.text
    assert TEST_TIMEOUT_KEY in caplog.text
