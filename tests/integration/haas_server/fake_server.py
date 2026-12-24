"""偽のモデルで haas_server.main を動かす、結合テスト用の別プロセスの入口。

引数: ポート・作業フォルダ・起こし方（wait か crash）。ログと標準エラー出力の記録も作業フォルダへ書き込む。
wait は、作業フォルダに started を書いてから、released が現れるまで待って決まった文字を返す。
crash は、標準エラー出力へ CRASH_LINE を直接書き込んでから、SIGABRT でプロセスを終わらせる。
"""

from __future__ import annotations

import dataclasses
import os
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

import haas_server.main as main_module

from tests.integration.haas_server.helpers import (
    CRASH_LINE,
    LOG_FILE_NAME,
    STDERR_FILE_NAME,
    FakeModel,
)

if TYPE_CHECKING:
    import numpy as np
    from haas_server.app import TranscribeOptions

POLL_SEC = 0.01


def _run(port: str, work_dir: str, behavior: str) -> None:
    """読み込みを偽物に差し替えて、サーバーの入口を動かす。"""
    work = Path(work_dir)
    engine = FakeModel().engine()

    def transcribe_chunks(
        chunks: list[np.ndarray],
        vocabulary: object | None,
        speaker: object | None,
        options: TranscribeOptions,
    ) -> list[str]:
        """crash ならプロセスを終わらせ、wait なら放されるまで待ってから、偽物のモデルで起こす。"""
        if behavior == "crash":
            # C++ のライブラリと同じく、Python のログと sys.stderr を通さない
            os.write(main_module.STDERR_FD, f"{CRASH_LINE}\n".encode())
            os.abort()
        (work / "started").touch()
        while not (work / "released").exists():
            time.sleep(POLL_SEC)
        return engine.transcribe_chunks(chunks, vocabulary, speaker, options)

    main_module.LOG_FILE = work / LOG_FILE_NAME
    main_module.STDERR_FILE = work / STDERR_FILE_NAME
    main_module.load_engine = lambda _args: dataclasses.replace(
        engine, transcribe_chunks=transcribe_chunks
    )
    main_module.main([port])


if __name__ == "__main__":
    _run(*sys.argv[1:])
