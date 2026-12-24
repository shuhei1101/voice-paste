"""話者分離ワーカーの終わりを待つ時間（diarization_worker_stop_timeout）の非機能要件テスト。

2 人の会話の WAV を diarize してから close することを 20 回続け、close（標準入力を閉じてから子プロセスが終わるまで）の時間を測る。
`--run-e2e` が無い環境・WAV が無い環境・GPU が無い環境では skip する。
"""

from __future__ import annotations

import logging
import statistics
import time
from typing import TYPE_CHECKING

import pytest

from tests.support.diarization_fixtures import (
    TWO_SPEAKERS_WAV,
    make_diarization_client,
    requires_real_diarization,
)

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = [pytest.mark.real_machine, requires_real_diarization]

CYCLES = 20
"""diarize → close を続ける回数。"""

STOP_LIMIT_SEC = 2.0
"""標準入力を閉じてから話者分離ワーカーが終わるまでの決定値（秒）。"""


def _measure_stop(log_dir: Path) -> float:
    """話者分離ワーカーに WAV を分けさせてから止め、標準入力を閉じてから終わるまでの秒数を返す。"""
    client = make_diarization_client(log_dir)
    try:
        client.diarize(TWO_SPEAKERS_WAV)
    finally:
        started = time.perf_counter()
        client.close()
        elapsed = time.perf_counter() - started
    return elapsed


def test_diarization_worker_stop_timeout(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """モデルを読み込んだ話者分離ワーカーが、標準入力を閉じてから決定値以内に終わる（正常系）。"""
    # 準備
    caplog.set_level(logging.INFO)

    # 実行
    elapsed_list = [_measure_stop(tmp_path) for _ in range(CYCLES)]

    # 検証
    print(  # noqa: T201 測った値を実行の出力に残す
        f"diarization_worker_stop_timeout: n={len(elapsed_list)} "
        f"raw={[round(value, 2) for value in elapsed_list]} "
        f"median={statistics.median(elapsed_list):.2f} max={max(elapsed_list):.2f} sec"
    )
    assert "terminate" not in caplog.text
    assert max(elapsed_list) <= STOP_LIMIT_SEC
