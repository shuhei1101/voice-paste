"""文字起こしワーカーの子プロセスの窓口。録音を標準入出力の JSON Lines で渡し、落ちたら 1 回だけ立て直してやり直す。"""

from __future__ import annotations

import importlib.util
import logging
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import IO, TYPE_CHECKING, NoReturn, cast

from pydantic import JsonValue, ValidationError

from voice_paste.integrations.whisper.protocol import WorkerMessage, WorkerMessageType
from voice_paste.shared.errors import EngineError, StartupError
from voice_paste.shared.types import TranscriptLine

if TYPE_CHECKING:
    from collections.abc import Mapping

    from voice_paste.integrations.whisper.settings import LocalWhisperSettings
    from voice_paste.shared.timeouts import TimeoutLimit
    from voice_paste.shared.types import ProgressFn

logger = logging.getLogger(__name__)

WORKER_MODULE: str = "voice_paste.integrations.whisper.worker"
"""子プロセスで動かすモジュール（`python -m` で起動する）。"""

CUDA_DLL_PACKAGES: tuple[str, ...] = ("cublas", "cudnn", "cuda_nvrtc")
"""CUDA の DLL を持つ nvidia-* パッケージ（venv の `Lib/site-packages/nvidia/{名前}/bin`）。"""

CREATE_NO_WINDOW: int = 0x08000000
"""Windows でコンソールを出さずに子プロセスを起動するフラグ（subprocess.CREATE_NO_WINDOW）。"""

WORKER_ENCODING: str = "utf-8"
"""子プロセスとの標準入出力の文字コード。"""

LOCAL_WHISPER_PACKAGE: str = "faster_whisper"
"""ローカルの Whisper の依存（`local-whisper` の extra に入る faster-whisper）の import 名。"""


def ensure_local_whisper_installed() -> None:
    """faster-whisper のパッケージが仮想環境にあるかを、import せずに確かめる。無ければ起動の失敗にする。"""
    # find_spec は __init__ を実行しない（faster_whisper の import は ctranslate2 と CUDA の DLL を読み込むため、常駐サービスでは行わない）
    if importlib.util.find_spec(LOCAL_WHISPER_PACKAGE) is None:
        logger.error("ローカルの Whisper の依存が無い")
        msg = (
            "ローカルの Whisper の依存（faster-whisper）が入っていません: "
            "local-whisper の extra を含めて環境を作り直してください（uv sync --extra local-whisper）"
        )
        raise StartupError(msg)


class _WorkerExitedError(Exception):
    """子プロセスが応答の途中で終わった（送信できない・標準出力が閉じた）。"""


class WhisperWorkerClient:
    """文字起こしワーカーの子プロセスを持ち、録音を渡して区間ごとの文字を受け取る。"""

    def __init__(
        self,
        *,
        settings: LocalWhisperSettings,
        first_ready_timeout: TimeoutLimit,
        ready_timeout: TimeoutLimit,
        output_idle_timeout: TimeoutLimit,
        stop_timeout: TimeoutLimit,
        log_dir: Path,
        environ: Mapping[str, str],
        creationflags: int = 0,
    ) -> None:
        """設定・起動時の 1 回目と立て直しで ready を待つ上限・文字起こし中に出力が途絶えてから応答しないと判定するまでの時間・終わりを待つ上限・ワーカーのログの置き場所・子プロセスの環境の元にする環境変数・子プロセスの起動のフラグを受ける。"""
        self._process: subprocess.Popen[str] | None = None
        self._messages: queue.Queue[WorkerMessage | None] = queue.Queue()
        self._settings = settings
        self._first_ready_timeout = first_ready_timeout
        self._ready_timeout = ready_timeout
        self._output_idle_timeout = output_idle_timeout
        self._log_dir = log_dir
        self._stop_timeout = stop_timeout
        self._environ = environ
        self._creationflags = creationflags
        # stop で止めている最中か。立っている間は子プロセスが終わっても立て直さず、start は子プロセスを起動しない（一度立てたら下ろさない）
        self._stopping = False
        # 立て直しの中から start を呼ぶため、再入できるロックにする
        self._lock = threading.RLock()

    # === 起動 ===

    @property
    def process(self) -> subprocess.Popen[str] | None:
        """動いているワーカーの子プロセス。始めていなければ None。"""
        return self._process

    def start(self, *, ready_timeout: TimeoutLimit | None = None) -> None:
        """子プロセスを起動し、ready を待つ。None（起動時の 1 回目）は、モデルの取得を含む長い上限をかける。"""
        with self._lock:
            # stop の後には起動しない
            self._raise_if_stopping()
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
            # 起動の間に stop が呼ばれていた（stop は起動した子プロセスを見つけられない）: 起動した子プロセスを止める
            if self._stopping:
                self._halt()
                msg = "文字起こしワーカーが起動の間に終了のために止められた"
                raise EngineError(msg)
            self._messages = queue.Queue()
            # 標準出力は 1 行ずつキューへ、標準エラーはロガーへ流す
            threading.Thread(
                target=self._pump_stdout, args=(process, self._messages), daemon=True
            ).start()
            threading.Thread(target=self._forward_stderr, args=(process,), daemon=True).start()

            try:
                self._send(
                    "config",
                    model=self._settings.model,
                    device=self._settings.device,
                    compute_type=self._settings.compute_type,
                    cpu_threads=self._settings.cpu_threads,
                    num_workers=self._settings.num_workers,
                    log_dir=str(self._log_dir),
                )
                self._wait_ready(ready_timeout or self._first_ready_timeout)
            except _WorkerExitedError:
                # config を送信する前に子プロセスが終わっていた
                self._halt()
                msg = "文字起こしワーカーが起動の直後に終わった"
                raise EngineError(msg) from None
            except EngineError:
                # ready が届かない: 子プロセスを止めてから知らせる
                self._halt()
                raise
            logger.info(
                "文字起こしワーカーが立ち上がった（pid %s・%.1f 秒）",
                process.pid,
                time.perf_counter() - started,
            )

    def _build_environment(self) -> dict[str, str]:
        """子プロセスの環境を作る（CUDA の DLL の場所を PATH の先頭へ追加する）。"""
        environment = dict(self._environ)
        nvidia_root = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
        dll_dirs = [
            str(nvidia_root / name / "bin")
            for name in CUDA_DLL_PACKAGES
            if (nvidia_root / name / "bin").is_dir()
        ]
        environment["PATH"] = os.pathsep.join([*dll_dirs, environment.get("PATH", "")])
        environment["PYTHONIOENCODING"] = WORKER_ENCODING
        environment["PYTHONUTF8"] = "1"
        return environment

    def _wait_ready(self, ready_timeout: TimeoutLimit) -> None:
        """ready・error・子プロセスの終了のどれかを待つ。ready 以外なら EngineError を送出する。"""
        deadline = time.monotonic() + ready_timeout.sec
        while True:
            try:
                message = self._messages.get(timeout=max(0.0, deadline - time.monotonic()))
            except queue.Empty:
                msg = f"文字起こしワーカーの ready を {ready_timeout} 待ったが届かない"
                raise EngineError(msg) from None
            if message is None:
                msg = "文字起こしワーカーが ready の前に終わった"
                raise EngineError(msg)
            if message.type == "ready":
                return
            if message.type == "error":
                msg = f"文字起こしワーカーがモデルを読めない（{message.payload.get('message')}）"
                raise EngineError(msg)
            logger.warning("ready の待ちに知らない種類が届いた（%s）", message.type)

    # === 文字起こし ===

    def transcribe(
        self, audio_path: Path, *, on_progress: ProgressFn | None = None, hint: str | None = None
    ) -> list[TranscriptLine]:
        """録音と手がかりを子プロセスへ送信し、区間ごとの文字と始まりの時刻を受け取る。落ちたら 1 回だけ立て直してやり直す。応答しなければ止めて起動し直し、やり直さない。"""
        with self._lock:
            try:
                return self._exchange(audio_path, on_progress, hint)
            except _WorkerExitedError:
                self._raise_if_stopping()
                logger.warning(
                    "文字起こしワーカーが落ちたので立て直す（終了コード %s）", self._exit_code()
                )
                self._restart()

            # 立て直したワーカーへ同じ録音を再送する（やり直しは 1 回だけ）
            try:
                return self._exchange(audio_path, on_progress, hint)
            except _WorkerExitedError:
                self._raise_if_stopping()
                # やり直しも落ちた: 次の録音に備えて起動し直してから知らせる
                logger.warning(
                    "文字起こしワーカーが落ちたので立て直す（終了コード %s）", self._exit_code()
                )
                self._restart()
                msg = "やり直した文字起こしワーカーも異常終了した"
                raise EngineError(msg) from None

    def _exchange(
        self, audio_path: Path, on_progress: ProgressFn | None, hint: str | None
    ) -> list[TranscriptLine]:
        """録音・設定・手がかりを送信し、区間の進みと結果を読む。子プロセスが終わっていれば _WorkerExitedError を送出する。"""
        settings = self._settings
        # 手がかりがあるときだけ hotwords として載せる
        optional: dict[str, str] = {} if hint is None else {"hotwords": hint}
        self._send(
            "transcribe",
            audio_path=str(audio_path),
            language=settings.language,
            beam_size=settings.beam_size,
            best_of=settings.best_of,
            temperature=settings.temperature,
            vad_filter=settings.vad_filter,
            vad_threshold=settings.vad_threshold,
            vad_min_speech_ms=settings.vad_min_speech_ms,
            vad_min_silence_ms=settings.vad_min_silence_ms,
            condition_on_previous_text=settings.condition_on_previous_text,
            no_speech_threshold=settings.no_speech_threshold,
            **optional,
        )
        while True:
            # 出力を受けるたびに計り直す（長い録音も、出力が続く間は待つ）
            try:
                message = self._messages.get(timeout=self._output_idle_timeout.sec)
            except queue.Empty:
                self._recover_from_hang()
            if message is None:
                raise _WorkerExitedError
            if message.type == "progress":
                if on_progress is not None:
                    # progress の end・duration は秒の数
                    on_progress(
                        cast("float", message.payload["end"]),
                        cast("float", message.payload["duration"]),
                    )
            elif message.type == "result":
                # result の segments は区間ごとの text（文字）と start（始まりの秒）の一覧
                segments = cast("list[dict[str, JsonValue]]", message.payload["segments"])
                return [
                    TranscriptLine(
                        text=cast("str", segment["text"]),
                        start_sec=cast("float", segment["start"]),
                    )
                    for segment in segments
                ]
            elif message.type == "error":
                # ワーカーがエラーを返した: 起動し直さずに知らせる
                msg = f"文字起こしワーカーがエラーを返した（{message.payload.get('message')}）"
                raise EngineError(msg)
            else:
                logger.warning("知らない種類が届いた（%s）", message.type)

    def _recover_from_hang(self) -> NoReturn:
        """応答しない子プロセスを止め、次の録音に備えて起動し直してから EngineError を送出する。"""
        self._raise_if_stopping()
        logger.error(
            "文字起こしワーカーが応答しないため止めた（pid %s・無出力の上限 %s）",
            None if self._process is None else self._process.pid,
            self._output_idle_timeout,
        )
        self._restart()
        msg = f"文字起こしワーカーの出力が {self._output_idle_timeout} を超えて途絶えた"
        raise EngineError(msg)

    def _raise_if_stopping(self) -> None:
        """stop で止めている最中なら、立て直さずに EngineError を送出する。"""
        if self._stopping:
            msg = "文字起こしワーカーが終了のために止められた"
            raise EngineError(msg) from None

    def _restart(self) -> None:
        """子プロセスを止め、立て直しの上限をかけて起動し直す。"""
        self._halt()
        self.start(ready_timeout=self._ready_timeout)

    def _exit_code(self) -> int | None:
        """子プロセスの終了コード（まだ終わっていなければ None）。"""
        return None if self._process is None else self._process.poll()

    # === 停止 ===

    def stop(self) -> None:
        """標準入力を閉じて終わりを待ち、待ちきれなければ terminate・kill で止める。文字起こしの最中でも待たない。"""
        # 文字起こしが持つロックは取らない（文字起こしの終わりまで止まらないようにする）。
        # 止めた子プロセスを transcribe が「落ちた」と受けて立て直さないよう、先にマーカーを立てる
        self._stopping = True
        process = self._process
        # 子プロセスが無ければ何もしない
        if process is None:
            return
        self._close_stdin(process)
        try:
            process.wait(timeout=self._stop_timeout.sec)
            return
        except subprocess.TimeoutExpired:
            logger.warning(
                "文字起こしワーカーが終わらないので止めた（terminate・%s）", self._stop_timeout
            )
        process.terminate()
        try:
            process.wait(timeout=self._stop_timeout.sec)
            return
        except subprocess.TimeoutExpired:
            logger.warning(
                "文字起こしワーカーが終わらないので止めた（kill・%s）", self._stop_timeout
            )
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
                    "文字起こしワーカーが終わらないので止めた（kill・%s）", self._stop_timeout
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

    def _send(self, message_type: WorkerMessageType, **payload: JsonValue) -> None:
        """子プロセスの標準入力へメッセージを 1 行書く。書けなければ _WorkerExitedError を送出する。"""
        process = self._process
        # 子プロセスが無い・終わっている
        if process is None or process.stdin is None or process.poll() is not None:
            raise _WorkerExitedError
        try:
            process.stdin.write(WorkerMessage(type=message_type, payload=payload).to_line())
            process.stdin.flush()
        except (BrokenPipeError, OSError, ValueError) as error:
            # 書けない（パイプが壊れた・閉じた）: 落ちたものとして扱う
            raise _WorkerExitedError from error

    @staticmethod
    def _pump_stdout(
        process: subprocess.Popen[str], messages: queue.Queue[WorkerMessage | None]
    ) -> None:
        """標準出力を 1 行ずつメッセージにしてキューへ入れる。終わったら None を入れる。"""
        stdout: IO[str] = process.stdout  # pyright: ignore[reportAssignmentType] stdout=PIPE で開いたため None にならない
        for line in iter(stdout.readline, ""):
            try:
                messages.put(WorkerMessage.from_line(line))
            except ValidationError:
                # メッセージでない行（ライブラリが標準出力へ書いた文字など）は飛ばす
                logger.warning(
                    "文字起こしワーカーの標準出力にメッセージでない行があった（%s）", line.strip()
                )
        messages.put(None)

    @staticmethod
    def _forward_stderr(process: subprocess.Popen[str]) -> None:
        """標準エラーの行をロガーへ流す。"""
        stderr: IO[str] = process.stderr  # pyright: ignore[reportAssignmentType] stderr=PIPE で開いたため None にならない
        for line in stderr:
            if line.strip():
                logger.info("[ワーカー] %s", line.rstrip())
