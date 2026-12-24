"""話者分離ワーカーの準備を待つ時間（diarization_ready_timeout）の非機能要件テスト。

モデルを取得済みの状態で、2 人の会話の WAV を diarize してから close することを 10 回続け、起動から ready までの時間をログから読む。
`--run-e2e` が無い環境・WAV が無い環境・GPU が無い環境では skip する。
"""

from __future__ import annotations

import logging
import statistics
from typing import TYPE_CHECKING

import pytest

from tests.support.diarization_fixtures import (
    TWO_SPEAKERS_WAV,
    make_diarization_client,
    read_started_workers,
    requires_real_diarization,
)

if TYPE_CHECKING:
    from pathlib import Path

    from voice_paste.shared.types import SpeakerTurn

pytestmark = [pytest.mark.real_machine, requires_real_diarization]

CYCLES = 10
"""diarize → close を続ける回数。"""

READY_LIMIT_SEC = 140.0
"""起動から ready までの決定値（秒）。"""


def _diarize_once(log_dir: Path) -> list[SpeakerTurn]:
    """話者分離ワーカーを起動して WAV を分け、止めてから話者の時間の範囲を返す。"""
    client = make_diarization_client(log_dir)
    try:
        return client.diarize(TWO_SPEAKERS_WAV)
    finally:
        client.close()


def test_diarization_ready_timeout(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """話者分離ワーカーが、起動から決定値以内に ready を返却する（正常系）。"""
    # 準備
    caplog.set_level(logging.INFO)

    # 実行
    turns_list = [_diarize_once(tmp_path) for _ in range(CYCLES)]

    # 検証
    elapsed_list = [seconds for _pid, seconds in read_started_workers(caplog.text)]
    print(  # noqa: T201 測った値を実行の出力に残す
        f"diarization_ready_timeout: n={len(elapsed_list)} raw={elapsed_list} "
        f"median={statistics.median(elapsed_list):.1f} max={max(elapsed_list):.1f} sec"
    )
    assert all(turns_list)
    assert len(elapsed_list) == CYCLES
    assert max(elapsed_list) <= READY_LIMIT_SEC
