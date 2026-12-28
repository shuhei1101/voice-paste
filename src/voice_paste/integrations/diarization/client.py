"""話者分離ワーカーの子プロセスの窓口。最初の依頼で起動し、音声を標準入出力の JSON Lines で渡して、使用されない時間が続いたら止める。"""

from __future__ import annotations

import importlib.util
import logging
import queue
import subprocess
import sys
import threading
import time
from typing import IO, TYPE_CHECKING, NoReturn, cast

from pydantic import JsonValue, ValidationError

from voice_paste.integrations.diarization.protocol import (
    DiarizationMessage,
    DiarizationMessageType,
)
from voice_paste.shared.errors import EngineError
from voice_paste.shared.types import SpeakerTurn

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from voice_paste.shared.timeouts import TimeoutLimit

logger = logging.getLogger(__name__)

DIARIZATION_MODEL_ID: str = "nvidia/Nemotron-3-Diarization"
"""話者分離のモデルの ID（Hugging Face Hub）。"""

WORKER_MODULE: str = "voice_paste.integrations.diarization.worker"
"""子プロセスで動かすモジュール（`python -m` で起動する）。"""

WORKER_ENCODING: str = "utf-8"
"""子プロセスとの標準入出力の文字コード。"""

DIARIZATION_PACKAGES: tuple[str, ...] = ("torch", "transformers")
"""話者分離の依存（`diarization` の extra）の import 名。"""


class _WorkerExitedError(Exception):
    """子プロセスが応答の途中で終わった（送信できない・標準出力が閉じた）。"""


class DiarizationWorkerClient:
    """話者分離ワーカーの子プロセスを持ち、最初の依頼で起動して音声を渡す。落ちたら 1 回だけ再起動して再送し、使用されない時間が続いたら止める。"""

    def __init__(
        self,
        *,
        model_id: str,
        log_dir: Path,
        ready_timeout: TimeoutLimit,
        result_timeout: TimeoutLimit,
        stop_timeout: TimeoutLimit,
        idle_stop_sec: float,
        environ: Mapping[str, str],
        creationflags: int = 0,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        """モデルの ID・ログの置き場所・ready・結果・終了を待つ上限・止めるまでの使用されない秒・子プロセスの環境の元にする環境変数・起動のフラグ・時計を受ける。"""
        self._process: subprocess.Popen[str] | None = None
        self._messages: queue.Queue[DiarizationMessage | None] = queue.Queue()
        self._model_id = model_id
        self._log_dir = log_dir
        self._ready_timeout = ready_timeout
        self._result_timeout = result_timeout
        self._stop_timeout = stop_timeout
        self._idle_stop_sec = idle_stop_sec
        self._environ = environ
        self._creationflags = creationflags
        self._now = now
        # 処理と停止を並べる（停止の最中に来た依頼は、止め終えてから起動した子プロセスで処理する）
        self._lock = threading.Lock()
        self._last_finished: float | None = None
        # close で止めたか。真なら起動せず、子プロセスが終わっても再起動しない
        self._closed = False

    # === 話者分離 ===

    def diarize(self, audio_path: Path) -> list[SpeakerTurn]:
        """音声を子プロセスへ送信し、話者の時間の範囲を受け取る。子プロセスが無ければ起動する。"""
        with self._lock:
            try:
                return self._diarize_locked(audio_path)
            finally:
                self._last_finished = self._now()

    def _diarize_locked(self, audio_path: Path) -> list[SpeakerTurn]:
        """ロックを持った状態で、起動・送信・1 回だけの再送を行う。"""
        self._raise_if_closed()
        self._ensure_installed()
        # 子プロセスが無ければ起動する
        if self._process is None:
            self._start()

        try:
            return self._exchange(audio_path)
        except _WorkerExitedError:
            self._raise_if_closed()
            logger.warning(
                "話者分離ワーカーが落ちたので再起動する（終了コード %s）", self._exit_code()
            )
            self._halt()
            self._start()

        # 再起動したワーカーへ同じ音声を再送する（再送は 1 回だけ）
        try:
            return self._exchange(audio_path)
        except _WorkerExitedError:
            self._raise_if_closed()
            # 再送も落ちた: 子プロセスを片付け、次の依頼で起動する
            exit_code = self._exit_code()
            self._halt()
            msg = f"再送した話者分離ワーカーも異常終了した（終了コード {exit_code}）"
            raise EngineError(msg) from None

    def _raise_if_closed(self) -> None:
        """close の後なら EngineError を送出する。"""
        if self._closed:
            msg = "話者分離ワーカーは止められています"
            raise EngineError(msg) from None

    @staticmethod
    def _ensure_installed() -> None:
        """torch・transformers が環境にあるかを import せずに確かめる。無ければ EngineError を送出する。"""
        if any(importlib.util.find_spec(name) is None for name in DIARIZATION_PACKAGES):
            logger.error("話者分離の依存が無い")
            msg = "話者分離の依存が入っていません（uv sync --extra diarization）"
            raise EngineError(msg)

    def _start(self) -> None:
        """子プロセスを起動し、config を送信して ready を待つ。届かなければ子プロセスを止めて EngineError を送出する。"""
        started = time.perf_counter()
        process = subprocess.Popen(  # noqa: S603 引数は固定で、シェルを通さない
            [sys.executable, "-u", "-m", WORKER_MODULE],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=self._build_environment(),
            text=True,
            encoding=WORKER_ENCODING,
            bufsize=1,
            creationflags=self._creationflags,
        )
        self._process = process
        self._messages = queue.Queue()
        # 標準出力は 1 行ずつキューへ、標準エラーはロガーへ流す
        threading.Thread(
            target=self._pump_stdout, args=(process, self._messages), daemon=True
        ).start()
        threading.Thread(target=self._forward_stderr, args=(process,), daemon=True).start()

        try:
            self._send("config", model=self._model_id, log_dir=str(self._log_dir))
            self._wait_ready()
        except _WorkerExitedError:
            # config を送信する前に子プロセスが終わっていた
            self._halt()
            msg = "話者分離のモデルを読み込めません: 話者分離ワーカーが起動の直後に終わった"
            raise EngineError(msg) from None
        except EngineError:
            # ready が届かない: 子プロセスを止めてから知らせる
            self._halt()
            raise
        logger.info(
            "話者分離ワーカーが立ち上がった（pid %s・%.1f 秒）",
            process.pid,
            time.perf_counter() - started,
        )

    def _build_environment(self) -> dict[str, str]:
        """子プロセスの環境を作る（標準入出力を UTF-8 にする）。"""
        environment = dict(self._environ)
        environment["PYTHONIOENCODING"] = WORKER_ENCODING
        environment["PYTHONUTF8"] = "1"
        return environment

    def _wait_ready(self) -> None:
        """ready・error・子プロセスの終了のどれかを待つ。ready 以外なら EngineError を送出する。"""
        deadline = time.monotonic() + self._ready_timeout.sec
        while True:
            try:
                message = self._messages.get(timeout=max(0.0, deadline - time.monotonic()))
            except queue.Empty:
                msg = (
                    "話者分離のモデルを読み込めません: "
                    f"ready を {self._ready_timeout} 待ったが届かない"
                )
                raise EngineError(msg) from None
            # 子プロセスが ready の前に終わった
            if message is None:
                msg = "話者分離のモデルを読み込めません: 話者分離ワーカーが ready の前に終わった"
                raise EngineError(msg)
            if message.type == "ready":
                return
            # モデルを読み込めない理由が届いた
            if message.type == "error":
                msg = f"話者分離のモデルを読み込めません: {message.payload.get('message')}"
                raise EngineError(msg)
            logger.warning("ready の待ちに知らない種類が届いた（%s）", message.type)

    def _exchange(self, audio_path: Path) -> list[SpeakerTurn]:
        """音声のパスを送信し、結果を読む。子プロセスが終わっていれば _WorkerExitedError を送出する。"""
        self._send("diarize", audio_path=str(audio_path))
        deadline = time.monotonic() + self._result_timeout.sec
        while True:
            try:
                message = self._messages.get(timeout=max(0.0, deadline - time.monotonic()))
            except queue.Empty:
                self._stop_hung_worker()
            if message is None:
                raise _WorkerExitedError
            if message.type == "result":
                # result の turns は start・end・speaker を持つ辞書の並び
                turns = cast("list[dict[str, float]]", message.payload["turns"])
                return [
                    SpeakerTurn(
                        start=float(turn["start"]),
                        end=float(turn["end"]),
                        speaker=int(turn["speaker"]),
                    )
                    for turn in turns
                ]
            if message.type == "error":
                # ワーカーがエラーを返した: 再起動せずに知らせる
                msg = f"話者分離ワーカーがエラーを返した（{message.payload.get('message')}）"
                raise EngineError(msg)
            logger.warning("知らない種類が届いた（%s）", message.type)

    def _stop_hung_worker(self) -> NoReturn:
        """応答しない子プロセスを止め、EngineError を送出する（同じ音声は再送せず、次の依頼で起動する）。"""
        self._raise_if_closed()
        logger.error(
            "話者分離ワーカーが応答しないため止めた（pid %s・結果の上限 %s）",
            None if self._process is None else self._process.pid,
            self._result_timeout,
        )
        self._halt()
        msg = f"話者分離の結果が {self._result_timeout} 以内に届かない"
        raise EngineError(msg)

    def _exit_code(self) -> int | None:
        """子プロセスの終了コード（まだ終わっていなければ None）。"""
        return None if self._process is None else self._process.poll()

    # === 停止 ===

    def stop_if_idle(self) -> bool:
        """最後の処理から上限の時間がたった子プロセスを止める。処理中は止めない。止めたかを返す。"""
        # 処理中（ロックを持たれている）なら止めない
        if not self._lock.acquire(blocking=False):
            return False
        try:
            process = self._process
            # 子プロセスが無い・まだ処理していない・上限の時間の前なら止めない
            if process is None or self._last_finished is None:
                return False
            idle_sec = self._now() - self._last_finished
            if idle_sec < self._idle_stop_sec:
                return False
            self._stop(process)
            self._process = None
            logger.info(
                "使用されない話者分離ワーカーを止めた（pid %s・最後の処理から %.0f 秒）",
                process.pid,
                idle_sec,
            )
            return True
        finally:
            self._lock.release()

    def close(self) -> None:
        """常駐の終了時に子プロセスを止め、以降は起動しない。処理中でも待たない。"""
        # 処理中の diarize が子プロセスの終了を「落ちた」と受けて再起動しないよう、先に立てる
        self._closed = True
        process = self._process
        if process is None:
            return
        self._stop(process)

    def _stop(self, process: subprocess.Popen[str]) -> None:
        """標準入力を閉じて終了を待ち、待ちきれなければ terminate・kill で止める。"""
        self._close_stdin(process)
        try:
            process.wait(timeout=self._stop_timeout.sec)
            return
        except subprocess.TimeoutExpired:
            logger.warning(
                "話者分離ワーカーが終了しないので止めた（terminate・%s）", self._stop_timeout
            )
        process.terminate()
        try:
            process.wait(timeout=self._stop_timeout.sec)
            return
        except subprocess.TimeoutExpired:
            logger.warning("話者分離ワーカーが終了しないので止めた（kill・%s）", self._stop_timeout)
        process.kill()

    def _halt(self) -> None:
        """子プロセスを terminate で止める（待ちきれなければ kill）。応答しない・落ちた子プロセスの片付け用。"""
        process = self._process
        if process is None:
            return
        self._process = None
        # まだ動いていれば止める
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=self._stop_timeout.sec)
            except subprocess.TimeoutExpired:
                logger.warning(
                    "話者分離ワーカーが終了しないので止めた（kill・%s）", self._stop_timeout
                )
                process.kill()
        self._close_stdin(process)

    @staticmethod
    def _close_stdin(process: subprocess.Popen[str]) -> None:
        """子プロセスの標準入力を閉じる（既に壊れていても気にしない）。"""
        if process.stdin is None:
            return
        try:
            process.stdin.close()
        except OSError:
            # 子プロセスが先に終わっていて閉じられない: 片付けるだけなので無視する
            logger.debug("標準入力を閉じられなかった")

    # === 子プロセスとのやり取り ===

    def _send(self, message_type: DiarizationMessageType, **payload: JsonValue) -> None:
        """子プロセスの標準入力へメッセージを 1 行書く。書けなければ _WorkerExitedError を送出する。"""
        process = self._process
        # 子プロセスが無い・終わっている
        if process is None or process.stdin is None or process.poll() is not None:
            raise _WorkerExitedError
        try:
            process.stdin.write(DiarizationMessage(type=message_type, payload=payload).to_line())
            process.stdin.flush()
        except (BrokenPipeError, OSError, ValueError) as error:
            # 書けない（パイプが壊れた・閉じた）: 落ちたものとして扱う
            raise _WorkerExitedError from error

    @staticmethod
    def _pump_stdout(
        process: subprocess.Popen[str], messages: queue.Queue[DiarizationMessage | None]
    ) -> None:
        """標準出力を 1 行ずつメッセージにしてキューへ入れる。終わったら None を入れる。"""
        stdout: IO[str] = process.stdout  # pyright: ignore[reportAssignmentType] stdout=PIPE で開いたため None にならない
        for line in iter(stdout.readline, ""):
            try:
                messages.put(DiarizationMessage.from_line(line))
            except ValidationError:
                # メッセージでない行（ライブラリが標準出力へ書いた文字など）は飛ばす
                logger.warning(
                    "話者分離ワーカーの標準出力にメッセージでない行があった（%s）", line.strip()
                )
        messages.put(None)

    @staticmethod
    def _forward_stderr(process: subprocess.Popen[str]) -> None:
        """標準エラーの行をロガーへ流す。"""
        stderr: IO[str] = process.stderr  # pyright: ignore[reportAssignmentType] stderr=PIPE で開いたため None にならない
        for line in stderr:
            if line.strip():
                logger.info("[話者分離ワーカー] %s", line.rstrip())
