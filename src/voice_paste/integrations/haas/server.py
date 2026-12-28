"""WSL の中の Haas の文字起こしのサーバーを、必要なら wsl.exe で起動し、自分が起動したサーバーだけを止める。"""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
import time
from typing import TYPE_CHECKING, Literal, cast

import httpx

from voice_paste.integrations.haas.transcriber import HTTP_OK, describe_transport_error
from voice_paste.shared.constants import REPO_ROOT
from voice_paste.shared.errors import EngineError

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from voice_paste.integrations.haas.settings import HaasSettings
    from voice_paste.shared.timeouts import TimeoutLimit

logger = logging.getLogger(__name__)

HAAS_HEALTH_INTERVAL_SEC: float = 0.5
"""起動を待つ間に GET /health を送信する間隔（秒）。"""

HAAS_SERVER_DIR: Path = REPO_ROOT / "haas_server"
"""リポジトリの haas_server フォルダ。wsl.exe の --cd に渡す。"""

HAAS_STDERR_FILE: str = "~/.local/state/voice-paste/haas_server_stderr.log"
"""サーバーが標準エラー出力を記録する、WSL の中のファイル。異常終了の理由の確認先としてログに出す。"""

WSL_EXECUTABLE: str = "wsl.exe"
"""サーバーを起動するコマンド。"""

type StartupItem = Literal["model", "dtype", "device"]
"""サーバーの起動で決まる項目。"""

STARTUP_ITEMS: tuple[StartupItem, ...] = ("model", "dtype", "device")
"""動いているサーバーと設定で比べる項目（並びは通知に出す順）。"""


class HaasServer:
    """Haas の文字起こしのサーバーの起動と停止。起動の前から応答するサーバーは使うだけで止めない。"""

    def __init__(
        self,
        *,
        settings: HaasSettings,
        start_timeout: TimeoutLimit,
        connect_timeout: TimeoutLimit,
        popen: Callable[..., subprocess.Popen[bytes]] = subprocess.Popen,
        clock: Callable[[], float] = time.monotonic,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        """ディストリビューション・ポート・モデル・計算の精度・装置と、起動してから応答するまで・接続と応答のそれぞれを待つ上限を受ける。popen・clock・transport はテストで差し替える。"""
        self._settings = settings
        self._start_timeout = start_timeout
        self._connect_timeout = connect_timeout
        self._popen = popen
        self._clock = clock
        self._transport = transport
        self._stopped = threading.Event()
        self._process: subprocess.Popen[bytes] | None = None
        # 別々のスレッドの録音が同時に失敗しても、サーバーを 1 つだけ起動する。stop は起動の待ちを打ち切るため取らない
        self._lock = threading.Lock()

    def ensure_started(self) -> tuple[StartupItem, ...]:
        """接続先が応答すれば設定と起動の引数を比べてそのまま使い、応答が無ければ wsl.exe で起動して応答を待つ。

        起動の前から動いていたサーバーのうち設定と違う項目を model・dtype・device の順で返す（起動したときは空）。
        起動の後に、サーバーへ届かなくなった場合にも呼ぶ。別のスレッドが起動を待っていれば、終わるまで待つ。
        """
        with self._lock:
            # 1. 動いているサーバーがあれば、設定と比べてそのまま使う
            health = self._read_health(self._connect_timeout.sec)
            if health is not None:
                logger.info("動いている Haas のサーバーを使う（ポート %s）", self._settings.port)
                return self._compare_with_settings(health)

            # 2. 止めた後は起動しない。前に起動したサーバーが応答しなければ、wsl.exe を残さない
            if self._stopped.is_set():
                msg = "Haas のサーバーを止めた後のため起動しない"
                raise EngineError(msg)
            if self._process is not None:
                return_code = self._process.poll()
                logger.warning(
                    "起動した Haas のサーバーが応答しないため再起動する"
                    "（wsl.exe の終了コード %s・標準エラー出力の記録は WSL の中の %s）",
                    return_code,
                    HAAS_STDERR_FILE,
                )
                # 応答しないサーバーが、GPU とポートを使い続けないようにする
                if return_code is None:
                    self._process.terminate()

            # 3. wsl.exe でサーバーを起動する
            process = self._start_process()

            # 4. 応答を待つ。起動スクリプトの失敗と stop で打ち切る
            started = self._clock()
            while (elapsed_sec := self._clock() - started) < self._start_timeout.sec:
                if self._stopped.wait(HAAS_HEALTH_INTERVAL_SEC):
                    process.terminate()
                    msg = "Haas のサーバーの起動を待つ間に止められた"
                    raise EngineError(msg)
                # 応答しない確認が起動の上限を超えて待たせないよう、残り時間との短い方を上限にする
                remaining_sec = self._start_timeout.sec - elapsed_sec
                if self._read_health(min(self._connect_timeout.sec, remaining_sec)) is not None:
                    logger.info(
                        "Haas のサーバーを起動した（%.1f 秒・ポート %s）",
                        self._clock() - started,
                        self._settings.port,
                    )
                    return ()
                return_code = process.poll()
                if return_code:
                    msg = f"Haas のサーバーの起動に失敗した（終了コード {return_code}）"
                    raise EngineError(msg)

            # 5. 読み込み中のサーバーが残って GPU を使い続けないよう、wsl.exe を終わらせる
            process.terminate()
            msg = f"Haas のサーバーが {self._start_timeout} 以内に応答しない"
            raise EngineError(msg)

    def stop(self) -> None:
        """このインスタンスが起動したサーバーを止める。起動の待ちも打ち切る。応答は待たない。"""
        self._stopped.set()
        process = self._process
        # 起動の前から動いていたサーバーと、起動したサーバーの終了後に別に起動されたサーバーは止めない
        if process is None or process.poll() is not None:
            return
        try:
            with self._client(self._connect_timeout.sec) as client:
                client.post(self._url("/shutdown"))
        except httpx.HTTPError as error:
            process.terminate()
            logger.warning(
                "Haas のサーバーへ /shutdown が届かないため wsl.exe を終わらせた（%s）",
                describe_transport_error(error, self._connect_timeout, self._connect_timeout),
            )

    def _start_process(self) -> subprocess.Popen[bytes]:
        """wsl.exe でサーバーの起動スクリプトを起動し、控える。"""
        settings = self._settings
        distribution = ["-d", settings.distribution] if settings.distribution else []
        args = [
            WSL_EXECUTABLE,
            *distribution,
            "--cd",
            str(HAAS_SERVER_DIR),
            "-e",
            "bash",
            "start.sh",
            str(settings.port),
            settings.model,
            settings.dtype,
            settings.device,
        ]
        creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        try:
            self._process = self._popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
        except OSError as error:
            msg = f"wsl.exe を起動できない（{type(error).__name__}）"
            raise EngineError(msg) from error
        return self._process

    def _read_health(self, timeout_sec: float) -> dict[str, object] | None:
        """接続と応答のそれぞれを timeout_sec 秒まで待って GET /health を送信し、200 なら応答の JSON を返す。接続できない・200 以外・JSON でなければ None。"""
        try:
            with self._client(timeout_sec) as client:
                response = client.get(self._url("/health"))
        except httpx.HTTPError:
            return None
        if response.status_code != HTTP_OK:
            return None
        try:
            body = response.json()
        except ValueError:
            return None
        return cast("dict[str, object]", body) if isinstance(body, dict) else None

    def _compare_with_settings(self, health: dict[str, object]) -> tuple[StartupItem, ...]:
        """動いているサーバーの起動の引数を設定の値と文字列で比べ、違う項目を返す。応答に無い項目も違うとする。"""
        settings = self._settings
        expected: dict[StartupItem, str] = {
            "model": settings.model,
            "dtype": settings.dtype,
            "device": settings.device,
        }
        differs: tuple[StartupItem, ...] = tuple(
            item for item in STARTUP_ITEMS if health.get(item) != expected[item]
        )
        if differs:
            detail = "・".join(f"{item} {health.get(item)} → {expected[item]}" for item in differs)
            logger.warning(
                "動いている Haas のサーバーが設定と違う（%s。設定の値で動かすにはサーバーを止めてから起動し直す）",
                detail,
            )
        return differs

    def _client(self, timeout_sec: float) -> httpx.Client:
        """接続と応答のそれぞれを timeout_sec 秒まで待つ、サーバーへの接続を作る。"""
        return httpx.Client(timeout=timeout_sec, transport=self._transport)

    def _url(self, path: str) -> str:
        """サーバーのパスの URL を返す。"""
        return f"http://127.0.0.1:{self._settings.port}{path}"
