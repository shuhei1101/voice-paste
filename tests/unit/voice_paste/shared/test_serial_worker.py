"""shared/serial_worker.py（SerialWorker の submit・close）の単体テスト。実物のスレッドで確かめる。"""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
import time
from typing import TYPE_CHECKING, NoReturn

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from voice_paste.shared.serial_worker import SerialWorker

CLOSE_TIMEOUT_SEC = 10.0
"""追加した処理の終わりを待つ上限。"""

PROCESS_TIMEOUT_SEC = 10.0
"""子プロセスの終わりを待つ上限。"""

BLOCKED_PROCESS_CODE = """
import threading

from voice_paste.shared.serial_worker import SerialWorker

worker = SerialWorker("test-worker")
worker.submit(threading.Event().wait)
assert worker.close(0.1) is False
"""
"""戻らない処理を追加し、上限で手放して終わる Python のコード。"""


@pytest.fixture
def release() -> Iterator[threading.Event]:
    """戻らない処理を終わらせる合図を返す。テストの後に必ず立てる。"""
    event = threading.Event()
    yield event
    event.set()


@pytest.fixture
def make_worker() -> Iterator[Callable[[], SerialWorker]]:
    """SerialWorker を作る関数を返す。作ったワーカーはテストの後に終わらせる。"""
    created: list[SerialWorker] = []

    def _make() -> SerialWorker:
        """名前を付けた SerialWorker を作る。"""
        from voice_paste.shared.serial_worker import SerialWorker

        worker = SerialWorker("test-worker")
        created.append(worker)
        return worker

    yield _make
    for worker in created:
        worker.close(0)


def _fail() -> NoReturn:
    """RuntimeError を送出する処理。"""
    msg = "処理に失敗した"
    raise RuntimeError(msg)


# === submit ===


def test_submit(make_worker: Callable[[], SerialWorker]) -> None:
    """追加した順に実行する（正常系）。"""
    # 準備
    worker = make_worker()
    executed: list[str] = []

    # 実行
    worker.submit(lambda: executed.append("first"))
    worker.submit(lambda: executed.append("second"))
    worker.submit(lambda: executed.append("third"))
    worker.close(CLOSE_TIMEOUT_SEC)

    # 検証
    assert executed == ["first", "second", "third"]


def test_submit_when_blocked(
    make_worker: Callable[[], SerialWorker], release: threading.Event
) -> None:
    """前の処理が戻らなくても、追加は待たない（正常系）。"""
    # 準備
    worker = make_worker()
    executed: list[str] = []
    worker.submit(lambda: executed.append(f"released={release.wait(CLOSE_TIMEOUT_SEC)}"))

    # 実行
    started = time.monotonic()
    worker.submit(lambda: executed.append("next"))
    elapsed_sec = time.monotonic() - started

    # 検証
    assert elapsed_sec < 1.0
    assert executed == []


def test_submit_when_task_raised(
    make_worker: Callable[[], SerialWorker], caplog: pytest.LogCaptureFixture
) -> None:
    """例外が発生しても、次の処理を実行する（正常系）。"""
    # 準備
    worker = make_worker()
    executed: list[str] = []

    # 実行
    worker.submit(_fail)
    worker.submit(lambda: executed.append("next"))
    worker.close(CLOSE_TIMEOUT_SEC)

    # 検証
    assert executed == ["next"]
    assert [record.levelno for record in caplog.records] == [logging.ERROR]


def test_submit_when_closed(
    make_worker: Callable[[], SerialWorker], caplog: pytest.LogCaptureFixture
) -> None:
    """終了した後は受け付けない（正常系）。"""
    # 準備
    worker = make_worker()
    executed: list[str] = []
    worker.close(CLOSE_TIMEOUT_SEC)

    # 実行
    worker.submit(lambda: executed.append("late"))

    # 検証
    assert executed == []
    assert [record.levelno for record in caplog.records] == [logging.WARNING]


# === close ===


def test_close(make_worker: Callable[[], SerialWorker]) -> None:
    """追加済みの処理の終了を待つ（正常系）。"""
    # 準備
    worker = make_worker()
    finished = threading.Event()

    def _slow() -> None:
        """0.1 秒かけて終わる処理。"""
        time.sleep(0.1)
        finished.set()

    worker.submit(_slow)

    # 実行
    closed = worker.close(CLOSE_TIMEOUT_SEC)

    # 検証
    assert closed is True
    assert finished.is_set()


def test_close_when_blocked(
    make_worker: Callable[[], SerialWorker], release: threading.Event
) -> None:
    """戻らない処理を上限で手放す（正常系）。"""
    # 準備
    worker = make_worker()

    def _wait_release() -> None:
        """合図まで戻らない処理。"""
        release.wait(CLOSE_TIMEOUT_SEC)

    worker.submit(_wait_release)

    # 実行
    started = time.monotonic()
    closed = worker.close(0.1)
    elapsed_sec = time.monotonic() - started

    # 検証
    assert closed is False
    assert elapsed_sec < 1.0


def test_close_when_process_exits() -> None:
    """戻らない処理が残っていても、プロセスが終了する（正常系）。"""
    # 実行
    result = subprocess.run(  # noqa: S603 テストの固定のコード
        [sys.executable, "-c", BLOCKED_PROCESS_CODE],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=PROCESS_TIMEOUT_SEC,
        check=False,
    )

    # 検証
    assert result.returncode == 0, result.stderr
