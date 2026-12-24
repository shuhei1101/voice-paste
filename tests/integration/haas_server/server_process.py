"""偽のモデルのサーバー（fake_server.py）を別のプロセスで起動する、結合テストの部品。"""

from __future__ import annotations

import os
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import httpx

from tests.integration.haas_server.helpers import LOG_FILE_NAME, STDERR_FILE_NAME
from tests.integration.helpers import wait_until
from tests.support.real_service import free_port

if TYPE_CHECKING:
    from collections.abc import Generator

START_WAIT_SEC = 30.0
EXIT_WAIT_SEC = 30.0
HAAS_SERVER_SRC_DIR = Path(__file__).resolve().parents[3] / "haas_server" / "src"
"""別のプロセスのサーバーが haas_server を import するフォルダ（pytest の pythonpath は別のプロセスに伝わらない）。"""


@dataclass(frozen=True)
class ServerProcess:
    """別のプロセスで動くサーバー。"""

    process: subprocess.Popen[bytes]
    url: str
    work_dir: Path

    @property
    def log_file(self) -> Path:
        """サーバーのログ。"""
        return self.work_dir / LOG_FILE_NAME

    @property
    def stderr_file(self) -> Path:
        """標準エラー出力の記録。"""
        return self.work_dir / STDERR_FILE_NAME

    def responds(self) -> bool:
        """GET /health に接続できるかを返却する。"""
        try:
            return httpx.get(f"{self.url}/health", timeout=1.0).status_code == 200
        except httpx.HTTPError:
            return False


@contextmanager
def run_server(work_dir: Path, behavior: Literal["wait", "crash"]) -> Generator[ServerProcess]:
    """偽のモデルのサーバーを別のプロセスで起動し、抜けるときに残っていれば終わらせる。"""
    port = free_port()
    process = subprocess.Popen(  # noqa: S603 テストのサーバーを今の Python で起動する
        [
            sys.executable,
            "-m",
            "tests.integration.haas_server.fake_server",
            str(port),
            str(work_dir),
            behavior,
        ],
        env={
            **os.environ,
            "PYTHONPATH": os.pathsep.join(
                filter(None, [str(HAAS_SERVER_SRC_DIR), os.environ.get("PYTHONPATH")])
            ),
        },
    )
    server = ServerProcess(process, f"http://127.0.0.1:{port}", work_dir)
    try:
        assert wait_until(server.responds, START_WAIT_SEC)
        yield server
    finally:
        (work_dir / "released").touch()
        if process.poll() is None:
            process.terminate()
        process.wait(EXIT_WAIT_SEC)
