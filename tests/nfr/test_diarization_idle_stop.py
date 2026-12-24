"""使用されない話者分離ワーカーを止めるまでの時間（diarization_idle_stop）の非機能要件テスト。

`diarization.idle_stop_minutes` を 1 にした常駐アプリを pytest のプロセスの中で配線し、外部の端末の音声の受け付けに 2 人の会話の WAV を
diarize=true で送信して、結果が done になった直後と 150 秒後に、話者分離ワーカーのプロセスとメモリ・VRAM を調べる。
`--run-e2e` が無い環境・WAV が無い環境・GPU が無い環境では skip する。
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, cast

import pytest

from tests.integration.helpers import wait_until
from tests.support.diarization_fixtures import (
    TWO_SPEAKERS_WAV,
    read_started_workers,
    requires_real_diarization,
)
from tests.support.inprocess import InProcessApi, InProcessApp, silence_input
from tests.support.processes import descendants, gpu_process_ids, measure_memory, process_table
from tests.support.settings import make_settings

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from pydantic import JsonValue

pytestmark = [pytest.mark.real_machine, requires_real_diarization]

IDLE_STOP_MINUTES = 1
"""話者分離ワーカーを止めるまでの使用されない分数。"""

WAIT_SEC = 150.0
"""結果が done になってから調べるまでの秒数（1 分と確認の間隔 60 秒と余裕 30 秒）。"""

DONE_TIMEOUT_SEC = 300.0
"""結果が done になるまで待つ上限（モデルの読み込みと文字起こしを含む）。"""


def _is_done(api: InProcessApi, job_id: str) -> bool:
    """ジョブが done になったか。失敗していれば AssertionError。"""
    body = cast("dict[str, JsonValue]", api.get_job(job_id).json())
    assert body["state"] != "failed", body
    return body["state"] == "done"


def _alive(process_ids: set[int]) -> set[int]:
    """process_ids のうち、今も動いているプロセスの番号を返す。"""
    return process_ids & {process.pid for process in process_table()}


def test_diarization_idle_stop(
    start_inprocess: Callable[..., InProcessApp],
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """使用されない時間が設定の分数を超えた話者分離ワーカーが止まり、GPU のメモリが空く（正常系）。"""
    # 準備
    caplog.set_level(logging.INFO)
    app = start_inprocess(
        settings=make_settings(diarization={"idle_stop_minutes": IDLE_STOP_MINUTES}),
        wav_input=silence_input(tmp_path),
    )
    app.start_idle_timer()
    api = app.start_web_api()

    # 実行
    response = api.post_web_audio(
        TWO_SPEAKERS_WAV.read_bytes(), filename=TWO_SPEAKERS_WAV.name, diarize=True
    )
    assert response.status_code == 202
    job_id = str(cast("dict[str, JsonValue]", response.json())["job_id"])
    is_done = wait_until(lambda: _is_done(api, job_id), DONE_TIMEOUT_SEC)
    [(worker_pid, _ready_sec)] = read_started_workers(caplog.text)
    worker_ids = {process.pid for process in descendants(worker_pid)}
    on_gpu_when_done = worker_ids & gpu_process_ids()
    memory = measure_memory(worker_ids)
    time.sleep(WAIT_SEC)
    alive_after_wait = _alive(worker_ids)
    on_gpu_after_wait = worker_ids & gpu_process_ids()

    # 検証
    print(  # noqa: T201 測った値を実行の出力に残す
        f"diarization_idle_stop: rss={memory.rss_bytes / 1024**2:.0f} MiB "
        f"vram={memory.vram_bytes / 1024**2:.0f} MiB"
    )
    assert is_done
    assert on_gpu_when_done
    assert memory.rss_bytes > 0
    assert memory.vram_bytes > 0
    assert alive_after_wait == set()
    assert on_gpu_after_wait == set()
