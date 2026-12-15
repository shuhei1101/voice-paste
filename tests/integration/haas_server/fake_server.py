"""偽のモデルで haas_server.main を動かす、結合テスト用の別プロセスの入口。

引数: ポート・ログのファイル・作業フォルダ。
作業フォルダに started を書いてから、released が現れるまで待って決まった文字を返す。
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

import haas_server.main as main_module
from haas_server.app import HaasEngine, TranscribeOptions

from tests.integration.haas_server.helpers import (
    FAKE_TEXT,
    MODEL_DEVICE,
    MODEL_DTYPE,
    MODEL_NAME,
    FakeModel,
)

if TYPE_CHECKING:
    import numpy as np

POLL_SEC = 0.01


def _run(port: str, log_file: str, work_dir: str) -> None:
    """読み込みを偽物に差し替えて、サーバーの入口を動かす。"""
    work = Path(work_dir)

    def transcribe_chunks(
        chunks: list[np.ndarray], vocabulary: object | None, options: TranscribeOptions
    ) -> list[str]:
        """放されるまで待ってから、区切りごとに決まった文字を返す。"""
        (work / "started").touch()
        while not (work / "released").exists():
            time.sleep(POLL_SEC)
        return [FAKE_TEXT for _chunk in chunks]

    model = FakeModel()
    main_module.LOG_FILE = Path(log_file)
    main_module.load_engine = lambda _args: HaasEngine(
        model_name=MODEL_NAME,
        dtype=MODEL_DTYPE,
        device=MODEL_DEVICE,
        split_audio=model.split_audio,
        transcribe_chunks=transcribe_chunks,
        build_vocabulary=model.build_vocabulary,
        time_chunks=model.time_chunks,
    )
    main_module.main([port])


if __name__ == "__main__":
    _run(*sys.argv[1:])
