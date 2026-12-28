"""子プロセスのワーカー（文字起こし・話者分離）の窓口の単体テストで使用する、subprocess.Popen の偽物。

偽物の子プロセスは、標準入力へ届いた JSON Lines を台本へ渡し、台本の応答を標準出力へ書く。
"""

from __future__ import annotations

import json
import queue
import subprocess
import threading
import time
from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pydantic import JsonValue

END_OF_STREAM = None

# 子プロセスが、受け取った 1 件のメッセージに応じて何を返すか
type Script = Callable[[FakeProcess, dict[str, JsonValue]], None]


class FakePipe:
    """子プロセスの標準出力・標準エラー。EOF が来るまで readline が待つ。"""

    def __init__(self) -> None:
        self._lines: queue.Queue[str | None] = queue.Queue()

    def push(self, line: str | None) -> None:
        """1 行（None なら EOF）を読めるようにする。"""
        self._lines.put(line)

    def readline(self) -> str:
        """次の 1 行を返す。EOF なら空文字を返し続ける。"""
        line = self._lines.get()
        if line is None:
            self._lines.put(END_OF_STREAM)
            return ""
        return line

    def __iter__(self) -> FakePipe:
        """行の反復（EOF で終わる）。"""
        return self

    def __next__(self) -> str:
        """次の 1 行。EOF なら反復を終える。"""
        line = self.readline()
        if not line:
            raise StopIteration
        return line


class FakeStdin:
    """子プロセスの標準入力。書かれた行を JSON として読み、台本へ渡す。"""

    def __init__(self, process: FakeProcess) -> None:
        self._process = process
        self._buffer = ""
        self.closed = False

    def write(self, text: str) -> int:
        """書かれた文字のうち、改行で終わった行を 1 件ずつ子プロセスへ渡す。"""
        self._buffer += text
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            self._process.receive(json.loads(line))
        return len(text)

    def flush(self) -> None:
        """何もしない。"""

    def close(self) -> None:
        """閉じる。標準入力が閉じたら終わる子プロセスなら、ここで終わる。"""
        self.closed = True
        if not self._process.hangs_on_close:
            self._process.finish(0)


class FakeProcess:
    """subprocess.Popen の偽物。台本のとおりに応答し、止められたら EOF を返して終わる。"""

    pid = 4321

    def __init__(
        self, script: Script, *, hangs_on_close: bool = False, terminate_ends: bool = True
    ) -> None:
        self._script = script
        self.hangs_on_close = hangs_on_close
        self._terminate_ends = terminate_ends
        self.stdin = FakeStdin(self)
        self.stdout = FakePipe()
        self.stderr = FakePipe()
        self.returncode: int | None = None
        self.received: list[dict[str, JsonValue]] = []
        self.signals: list[str] = []
        self.wait_timeouts: list[float | None] = []

    def receive(self, message: dict[str, JsonValue]) -> None:
        """標準入力へ届いたメッセージを記録し、台本へ渡す。"""
        self.received.append(message)
        self._script(self, message)

    def reply(self, message_type: str, **payload: object) -> None:
        """標準出力へメッセージを 1 行書く。"""
        line = json.dumps({"type": message_type, "payload": payload}, ensure_ascii=False)
        self.stdout.push(line + "\n")

    def finish(self, returncode: int) -> None:
        """子プロセスが終わった状態にする（標準出力・標準エラーは EOF になる）。"""
        if self.returncode is None:
            self.returncode = returncode
            self.stdout.push(END_OF_STREAM)
            self.stderr.push(END_OF_STREAM)

    def poll(self) -> int | None:
        """終わっていれば終了コード、動いていれば None を返す。"""
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        """終わるのを待つ。動いたままなら TimeoutExpired を送出する。"""
        self.wait_timeouts.append(timeout)
        if self.returncode is None:
            raise subprocess.TimeoutExpired(cmd="worker", timeout=timeout or 0.0)
        return self.returncode

    def terminate(self) -> None:
        """終了を求める。terminate_ends が False なら無視して動き続ける。"""
        self.signals.append("terminate")
        if self._terminate_ends:
            self.finish(-15)

    def kill(self) -> None:
        """強制的に終わらせる。"""
        self.signals.append("kill")
        self.finish(-9)

    @property
    def was_stopped(self) -> bool:
        """terminate か kill が呼ばれたか。"""
        return bool(self.signals)


class FakePopen:
    """subprocess.Popen の差し替え。呼ばれるたびに、用意した子プロセスを順に返す。"""

    def __init__(self, *processes: FakeProcess) -> None:
        self._processes = list(processes)
        self.calls: list[tuple[tuple[object, ...], dict[str, object]]] = []

    def __call__(self, *args: object, **kwargs: object) -> FakeProcess:
        """起動の引数を記録し、次の子プロセスを返す（用意した数を超えて起動したらテストを落とす）。"""
        self.calls.append((args, kwargs))
        if len(self.calls) > len(self._processes):
            msg = "用意した数を超えて子プロセスを起動した"
            raise AssertionError(msg)
        return self._processes[len(self.calls) - 1]


class BackgroundCall:
    """別のスレッドで関数を呼び、戻りか例外を持つ（固まる実装でもテストが止まらないよう、待ちに上限をかける）。"""

    def __init__(self, function: Callable[[], object]) -> None:
        self.result: object = None
        self.error: BaseException | None = None
        self._thread = threading.Thread(target=self._run, args=(function,), daemon=True)
        self._thread.start()

    def _run(self, function: Callable[[], object]) -> None:
        """関数を呼び、戻りか例外を記録する。"""
        try:
            self.result = function()
        except BaseException as error:  # noqa: BLE001 テストの別スレッドで起きた例外を持ち帰る
            self.error = error

    def finished_within(self, timeout_sec: float) -> bool:
        """上限の間に呼びが終わったか。"""
        self._thread.join(timeout=timeout_sec)
        return not self._thread.is_alive()


def wait_until_received(
    process: FakeProcess, message_type: str, timeout_sec: float = 10.0, *, count: int = 1
) -> None:
    """子プロセスが指定した種類のメッセージを count 件受け取るまで待つ（上限を過ぎたらテストを落とす）。"""
    deadline = time.monotonic() + timeout_sec
    while sum(message["type"] == message_type for message in process.received) < count:
        assert time.monotonic() < deadline, f"{message_type} が子プロセスへ届かない"
        time.sleep(0.01)
