"""渡された処理を、1 本のデーモンスレッドで呼び出した順に実行する。"""

from __future__ import annotations

import logging
import queue
import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

logger = logging.getLogger(__name__)


class SerialWorker:
    """追加された処理を、待ち行列と 1 本のデーモンスレッドで順に実行する。

    標準ライブラリの ThreadPoolExecutor は、インタープリターの終了時に全てのスレッドを上限なしで join する。
    戻らない処理が残ってもプロセスが終了できるように、デーモンスレッドで実行する。
    """

    def __init__(self, name: str) -> None:
        """スレッドの名前を受ける。スレッドは最初の submit で始める。"""
        self._name = name
        # 実行する処理の待ち行列。None は終了のマーカー
        self._tasks: queue.Queue[Callable[[], None] | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._closed = False

    def submit(self, task: Callable[[], None]) -> None:
        """処理を待ち行列へ追加し、終了を待たずに戻る。"""
        if self._closed:
            logger.warning("終了した後のため処理を追加しない（スレッド: %s）", self._name)
            return
        # 最初の処理なら、スレッドを始める
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name=self._name, daemon=True)
            self._thread.start()
        self._tasks.put(task)

    def close(self, timeout_sec: float) -> bool:
        """以降の処理を受け付けず、追加済みの処理が上限までに終了したかを返却する。"""
        # 初回だけ終了のマーカーを追加する
        if not self._closed:
            self._closed = True
            self._tasks.put(None)
        if self._thread is None:
            return True
        self._thread.join(timeout=timeout_sec)
        return not self._thread.is_alive()

    def _run(self) -> None:
        """終了のマーカーを受けるまで、処理を 1 件ずつ実行する。"""
        while (task := self._tasks.get()) is not None:
            try:
                task()
            except Exception:
                logger.exception(
                    "順に実行する処理で想定外の例外が発生した（スレッド: %s）", self._name
                )
