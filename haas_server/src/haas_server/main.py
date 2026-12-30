"""Haas-ja-v1.5 のモデルを読み込み、127.0.0.1 で待ち受けるサーバーの入口。"""

from __future__ import annotations

import argparse
import copy
import faulthandler
import gc
import importlib
import logging
import os
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

import uvicorn

from haas_server.app import DtypeName, HaasEngine, ModeName, TranscribeOptions, create_app
from haas_server.sentences import CharTimes

if TYPE_CHECKING:
    from collections.abc import Container, Generator
    from contextlib import AbstractContextManager

    import numpy as np

logger = logging.getLogger(__name__)

DEFAULT_MODEL_NAME: str = "third-intelligence/Haas-ja-v1.5"
"""起動の引数にモデルが無いときに Hugging Face Hub から取得するモデル。"""

DEFAULT_DTYPE: DtypeName = "auto"
"""起動の引数に計算の精度が無いときの値（haas_asr.load_model の既定と同じ）。"""

DEFAULT_DEVICE: str = "cuda"
"""起動の引数に装置が無いときの値（haas_asr.load_model の既定と同じ）。"""

DTYPE_NAMES: tuple[DtypeName, ...] = ("auto", "bfloat16", "float16", "float32")
"""起動の引数で受ける計算の精度。auto はそのまま、ほかは同じ名前の torch の型にして load_model に渡す（load_model は auto 以外の文字列を受けない）。"""

AUTO_DTYPE: DtypeName = "auto"
"""load_model にそのまま渡す計算の精度。"""

LOG_FILE: Path = Path.home() / ".local" / "state" / "voice-paste" / "haas_server.log"
"""ログの置き場所。起動の前から動いているサーバーでは常駐アプリが標準エラーを受けられないため、WSL の中のファイルにする。"""

LOG_MAX_BYTES: int = 1_000_000
"""ログを切り替える大きさ。"""

LOG_BACKUP_COUNT: int = 3
"""残すログの世代の数。"""

STDERR_FILE: Path = LOG_FILE.with_name("haas_server_stderr.log")
"""標準エラー出力と、異常終了のスタックトレースの書き込み先。"""

STDERR_FD: int = 2
"""C++ のライブラリが直接書き込む標準エラー出力のファイルディスクリプタ。"""


class _VocabularyFactory(Protocol):
    """haas_asr.Vocabulary の呼び出し。"""

    def __call__(self, words: dict[str, list[str]], *, alpha: float) -> object:
        """表記 → 読みの一覧と手がかりの強さから Vocabulary を作る。"""
        ...


class _DecodingConfig(Protocol):
    """モデルの復号の設定のうち、時刻を求めるかの項目。"""

    compute_timestamps: bool


class _ModelConfig(Protocol):
    """モデルの設定のうち、復号の設定。"""

    decoding: _DecodingConfig


class _Hypothesis(Protocol):
    """時刻つきで起こした区切り 1 つの結果。timestamp["char"] に文字ごとの char（文字のリスト）と start（秒）を持つ。"""

    timestamp: dict[str, list[dict[str, object]]]


class _AsrModel(Protocol):
    """load_model が返却する NeMo の ASRModel のうち、時刻つきの文字起こしに使用するもの。"""

    cfg: _ModelConfig

    def transcribe(
        self, chunks: list[np.ndarray], *, batch_size: int, verbose: bool, timestamps: bool
    ) -> list[_Hypothesis]:
        """区切りごとの音声を起こし、区切りごとの仮説を返却する。"""
        ...

    def change_decoding_strategy(self, decoding: object, *, verbose: bool) -> None:
        """復号の設定を反映する。"""
        ...


class _HaasAsr(Protocol):
    """load_engine が呼ぶ haas_asr の関数。haas_asr は lint とテストの環境に無いため、この型で受ける。"""

    Vocabulary: _VocabularyFactory

    def load_model(self, name: str, *, device: str, dtype: object) -> _AsrModel:
        """モデルを読み込む。"""
        ...

    def split_at_quiet_points(
        self,
        samples: np.ndarray,
        *,
        chunk_seconds: float,
        search_seconds: float,
        window_seconds: float,
    ) -> list[tuple[int, int]]:
        """音声を静かな箇所で、隙間なく区切る。"""
        ...

    def transcribe(
        self,
        model: _AsrModel,
        samples: list[np.ndarray],
        *,
        batch_size: int,
        vocabulary: object | None,
        guard: bool,
        mode: ModeName | None,
        speaker: object | None,
    ) -> list[str]:
        """区切りごとの音声をまとめて起こす。"""
        ...

    def embed_speaker(self, model: _AsrModel, samples: np.ndarray) -> object:
        """1 人の話者の声だけの音声から、話者の特徴量を求める。"""
        ...


class _HaasModes(Protocol):
    """load_engine が呼ぶ haas_asr.modes の関数。"""

    def use_mode(self, model: _AsrModel, mode: ModeName | None) -> AbstractContextManager[object]:
        """囲んだ中の文字起こしに表記を適用する。None は何も変えない。"""
        ...


class _HaasSpeaker(Protocol):
    """load_engine が呼ぶ haas_asr.speaker の関数。"""

    def use_speaker(
        self, model: _AsrModel, voiceprint: object | None
    ) -> AbstractContextManager[object]:
        """囲んだ中の文字起こしに話者の特徴量を適用する。None は何も変えない。"""
        ...


@dataclass(frozen=True, slots=True, kw_only=True)
class ServerArgs:
    """start.sh から受けたポート・モデル・計算の精度・装置。"""

    port: int
    model: str
    dtype: DtypeName
    device: str


def _dtype_of(value: object) -> DtypeName:
    """argparse が choices で確かめた計算の精度を DtypeName にする。"""
    match value:
        case "auto":
            return "auto"
        case "bfloat16":
            return "bfloat16"
        case "float16":
            return "float16"
        case "float32":
            return "float32"
        case _:
            # choices に無い値は argparse が終了コード 2 で断る
            msg = f"計算の精度が DTYPE_NAMES にありません: {value!r}"
            raise ValueError(msg)


def parse_args(argv: list[str]) -> ServerArgs:
    """位置の引数（ポート・モデル・計算の精度・装置）を読む。読めなければ argparse が終了コード 2 で終える。"""
    parser = argparse.ArgumentParser(prog="haas_server")
    parser.add_argument("port", type=int)
    parser.add_argument("model", nargs="?", default=DEFAULT_MODEL_NAME)
    parser.add_argument("dtype", nargs="?", default=DEFAULT_DTYPE, choices=DTYPE_NAMES)
    parser.add_argument("device", nargs="?", default=DEFAULT_DEVICE)
    namespace = parser.parse_args(argv)
    return ServerArgs(
        port=namespace.port,
        model=namespace.model,
        dtype=_dtype_of(cast("object", namespace.dtype)),
        device=namespace.device,
    )


@contextmanager
def _pause_gc() -> Generator[None]:
    """囲んだ間、Python の自動のガベージコレクションを止める。

    CUDA グラフの記録中に、不要になったグラフのメモリプールが回収されると、プロセスが異常終了する。
    プロセス全体に作用するが、呼び出しは app.py の model_lock の中で 1 件ずつのため、停止と再開は重ならない。
    """
    enabled = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        # 元から無効だった場合は、無効のままにする
        if enabled:
            gc.enable()


def load_engine(args: ServerArgs) -> HaasEngine:
    """haas_asr を import して起動の引数のモデルを読み込み、HaasEngine にする。"""
    # haas_asr・torch は Windows の環境・テスト・lint の環境に無いため、ここでだけ読み、haas_asr は _HaasAsr の型で受ける
    haas_asr = cast("_HaasAsr", importlib.import_module("haas_asr"))
    haas_modes = cast("_HaasModes", importlib.import_module("haas_asr.modes"))
    haas_speaker = cast("_HaasSpeaker", importlib.import_module("haas_asr.speaker"))
    torch = importlib.import_module("torch")

    started = time.perf_counter()
    # auto 以外は torch の dtype（torch.bfloat16 など）を名前で引く
    dtype: object = args.dtype if args.dtype == AUTO_DTYPE else getattr(torch, args.dtype)
    model = haas_asr.load_model(args.model, device=args.device, dtype=dtype)
    logger.info(
        "モデルを読み込んだ（%s・%s・%s・%.1f 秒）",
        args.model,
        args.dtype,
        args.device,
        time.perf_counter() - started,
    )
    # 読み込み済みのオブジェクトを走査の対象から除外し、time_chunks の後の回収を短い時間で終える
    gc.collect()
    gc.freeze()

    def split_audio(samples: np.ndarray, options: TranscribeOptions) -> list[tuple[int, int]]:
        """上限の長さを超える音声を静かな箇所で区切る。"""
        return haas_asr.split_at_quiet_points(
            samples,
            chunk_seconds=options.chunk_sec,
            search_seconds=options.search_sec,
            window_seconds=options.window_sec,
        )

    def transcribe_chunks(
        chunks: list[np.ndarray],
        vocabulary: object | None,
        speaker: object | None,
        options: TranscribeOptions,
    ) -> list[str]:
        """区切りごとの音声を Vocabulary・guard・表記・話者の特徴量でまとめて起こす。"""
        with _pause_gc():
            return haas_asr.transcribe(
                model,
                chunks,
                batch_size=options.batch_size,
                vocabulary=vocabulary,
                guard=options.guard,
                mode=_mode_of(options),
                speaker=speaker,
            )

    def time_chunks(
        chunks: list[np.ndarray], speaker: object | None, options: TranscribeOptions
    ) -> list[CharTimes]:
        """区切りごとの音声を Vocabulary 無しで起こし、文字と文字ごとの始まりの時刻を返却する。"""
        try:
            with _pause_gc():
                try:
                    # model.transcribe は表記と話者を受けないため、transcribe_chunks と同じ指定で囲む
                    with (
                        haas_modes.use_mode(model, _mode_of(options)),
                        haas_speaker.use_speaker(model, speaker),
                    ):
                        hypotheses = model.transcribe(
                            chunks, batch_size=options.batch_size, verbose=False, timestamps=True
                        )
                finally:
                    # timestamps=True は復号の設定に残り、次の Vocabulary つきの復号が時刻を組めずに失敗するため戻す
                    decoding = copy.deepcopy(model.cfg.decoding)
                    decoding.compute_timestamps = False
                    model.change_decoding_strategy(decoding, verbose=False)
        finally:
            # 復号の設定の変更で不要になった CUDA グラフとメモリプールを、記録中でない時点で解放する
            gc.collect()
        return [_char_times(hypothesis) for hypothesis in hypotheses]

    def build_vocabulary(words: dict[str, list[str]], alpha: float) -> object:
        """手がかりの強さを付けて Vocabulary を作る。"""
        return haas_asr.Vocabulary(words, alpha=alpha)

    def embed_speaker(samples: np.ndarray) -> object:
        """登録音声から話者の特徴量を求める。"""
        return haas_asr.embed_speaker(model, samples)

    # Haas-ja-v1.0 のモデルは modes・has_speaker_condition の属性を持たない
    modes = cast("Container[str]", getattr(model, "modes", ()))
    has_speaker_condition = bool(getattr(model, "has_speaker_condition", False))

    return HaasEngine(
        model_name=args.model,
        dtype=args.dtype,
        device=args.device,
        split_audio=split_audio,
        transcribe_chunks=transcribe_chunks,
        build_vocabulary=build_vocabulary,
        time_chunks=time_chunks,
        supports_mode="intended" in modes,
        embed_speaker=embed_speaker if has_speaker_condition else None,
    )


def _mode_of(options: TranscribeOptions) -> ModeName | None:
    """haas_asr へ指定する表記を返却する。逐語表記は、表記の選択を持たないモデルでも動くよう None にする。"""
    return None if options.mode == "verbatim" else options.mode


def _char_times(hypothesis: _Hypothesis) -> CharTimes:
    """時刻つきの仮説の timestamp["char"] から、文字と 1 文字ごとの始まりの時刻を組む。"""
    text: list[str] = []
    starts: list[float] = []
    for item in hypothesis.timestamp["char"]:
        # char は文字のリスト、start は秒の数。要素の char が複数の文字なら、どの文字もその要素の start にする
        start = float(cast("float", item["start"]))
        for char in "".join(cast("list[str]", item["char"])):
            text.append(char)
            starts.append(start)
    return CharTimes(text="".join(text), starts=starts)


def _setup_logging() -> None:
    """ログを WSL の中のファイルへ書くようにする。"""
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        LOG_FILE, maxBytes=LOG_MAX_BYTES, backupCount=LOG_BACKUP_COUNT, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)


def _record_stderr() -> None:
    """標準エラー出力を STDERR_FILE へ向け、異常終了のスタックトレースも同じファイルへ書き込むようにする。"""
    try:
        STDERR_FILE.parent.mkdir(parents=True, exist_ok=True)
        # 動いている間は切り替えられないため、起動のたびに大きさを確認する
        if STDERR_FILE.is_file() and STDERR_FILE.stat().st_size > LOG_MAX_BYTES:
            STDERR_FILE.replace(STDERR_FILE.with_name(f"{STDERR_FILE.name}.1"))
        with STDERR_FILE.open("a", encoding="utf-8") as record:
            started_at = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
            record.write(f"{started_at} サーバーを起動した（pid {os.getpid()}）\n")
            record.flush()
            # sys.stderr の差し替えでは、C++ の例外と CUDA のエラーが入らない
            os.dup2(record.fileno(), STDERR_FD)
    except OSError as error:
        # 調査に使用する補助の記録のため、サーバーの起動は続ける
        logger.warning("標準エラー出力を記録できない（%s）", error)
        return
    faulthandler.enable(file=STDERR_FD, all_threads=True)


def main(argv: list[str]) -> None:
    """引数を読み、ログを設定し、モデルを読み込んでから 127.0.0.1 で待ち受ける。サーバーが止まると戻る。"""
    args = parse_args(argv)
    port = args.port
    _setup_logging()
    # torch と NeMo の import の間の異常終了も残すため、読み込みの前に始める
    _record_stderr()
    # 読み込みの間は待ち受けない（/health の応答が準備できたことを表す）
    try:
        engine = load_engine(args)
    except Exception:  # 標準エラーは常駐アプリが受けないため、種類を問わずログへ残す
        logger.exception("モデルの読み込みに失敗した")
        raise SystemExit(1) from None
    holder: dict[str, uvicorn.Server] = {}

    def request_shutdown() -> None:
        """サーバーを止める。"""
        holder["server"].should_exit = True

    app = create_app(engine, port=port, request_shutdown=request_shutdown)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None))
    holder["server"] = server
    server.run()


if __name__ == "__main__":
    main(sys.argv[1:])
