"""uvicorn を専用のスレッドで動かし、待ち受けを始められたかを確かめる。"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from typing import TYPE_CHECKING

import uvicorn

if TYPE_CHECKING:
    from fastapi import FastAPI

    from voice_paste.shared.timeouts import TimeoutLimit

logger = logging.getLogger(__name__)

LISTEN_HOST: str = "127.0.0.1"
"""待ち受けるホスト。外部から届かないよう loopback に固定する。"""

POLL_INTERVAL_SEC: float = 0.01
"""待ち受けの開始を確かめる間隔。"""

THREAD_NAME: str = "api-server"
"""uvicorn を動かすスレッドの名前。"""


class ApiServerRunner:
    """uvicorn.Server を専用のスレッドで動かす。"""

    def __init__(
        self, app: FastAPI, port: int, *, stop_grace_sec: int, stop_timeout: TimeoutLimit
    ) -> None:
        """app と待ち受けのポートと、止めるときに uvicorn が接続の終わりを待つ秒数・スレッドの終わりを待つ上限から、127.0.0.1 固定でアクセスログを出さない uvicorn のサーバーを作る。"""
        self._port = port
        self._stop_timeout = stop_timeout
        # log_config=None: uvicorn のログの設定は使わず、アプリのログの設定（setup_logging）に任せる
        config = uvicorn.Config(
            app,
            host=LISTEN_HOST,
            port=port,
            access_log=False,
            log_config=None,
            timeout_graceful_shutdown=stop_grace_sec,
        )
        self._server = uvicorn.Server(config)
        self._thread: threading.Thread | None = None

    def is_alive(self) -> bool:
        """待ち受けのスレッドが動いているかを返す。始めていなければ False。"""
        return self._thread is not None and self._thread.is_alive()

    def start(self, timeout: TimeoutLimit) -> bool:
        """スレッドで serve() を始め、started が True になるかスレッドが終わるまで待ち、待ち受けを始められたかを返す。"""
        # 1. スレッドで serve() を始める
        thread = threading.Thread(target=self._serve, name=THREAD_NAME, daemon=True)
        self._thread = thread
        thread.start()

        # 2. started が True になるか、スレッドが終わるか、上限が過ぎるまで待つ
        deadline = time.monotonic() + timeout.sec
        while not self._server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(POLL_INTERVAL_SEC)
        if self._server.started:
            return True

        # 3. 始められなかった（uvicorn は待ち受けに失敗しても例外を出さずスレッドを終える）
        if thread.is_alive():
            logger.error(
                "API の待ち受けを %s 以内に始められなかった（ポート: %s）", timeout, self._port
            )
        else:
            logger.error("API の待ち受けを始められなかった（ポート: %s）", self._port)
        self._server.should_exit = True
        return False

    def _serve(self) -> None:
        """スレッドの中で uvicorn を動かす。待ち受けに失敗すると uvicorn が SystemExit で終わるため、握ってスレッドを終える。"""
        try:
            asyncio.run(self._server.serve())
        except SystemExit:
            # 待ち受けの失敗は uvicorn がログに書き済みで、start が started で判断する
            return

    def stop(self) -> None:
        """should_exit を立ててスレッドの終わりを上限まで待つ。始めていなければ何もしない。"""
        thread = self._thread
        if thread is None:
            return
        self._server.should_exit = True
        thread.join(self._stop_timeout.sec)
        if thread.is_alive():
            logger.warning("API の待ち受けのスレッドが %s 待っても終わらない", self._stop_timeout)
            return
        logger.info("API の待ち受けを止めた（ポート: %s）", self._port)
