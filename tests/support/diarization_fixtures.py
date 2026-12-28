"""実機の話者分離の非機能要件テストが使う、2 人の会話の WAV（`tests/nfr/fixtures/`、git 管理外）と話者分離ワーカーの窓口。"""

from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest

from tests.support.timeouts import make_limit

if TYPE_CHECKING:
    from voice_paste.integrations.diarization.client import DiarizationWorkerClient

TWO_SPEAKERS_WAV = Path(__file__).resolve().parents[1] / "nfr" / "fixtures" / "two_speakers.wav"
"""2 人の会話の WAV。`python -m tests.support.two_speakers_wav` で作る。"""

DIARIZATION_READY_TIMEOUT_SEC = 60.0
"""非機能要件の話者分離ワーカーの準備を待つ時間の決定値。"""

DIARIZATION_STOP_TIMEOUT_SEC = 5.0
"""非機能要件の話者分離ワーカーの終わりを待つ時間の決定値。"""

DIARIZATION_RESULT_TIMEOUT_SEC = 120.0
"""非機能要件の話者分離の結果のタイムアウトの決定値。"""

IDLE_STOP_SEC = 3600.0
"""使用されない話者分離ワーカーを止めるまでの秒数（測っている間に止まらない長さ）。"""

STARTED_LOG_PATTERN = re.compile(r"話者分離ワーカーが立ち上がった（pid (\d+)・([\d.]+) 秒）")
"""話者分離ワーカーの起動のログ。pid と、起動から ready までの秒を取り出す。"""

requires_real_diarization = pytest.mark.skipif(
    not TWO_SPEAKERS_WAV.exists() or sys.platform != "win32" or shutil.which("nvidia-smi") is None,
    reason="Windows の NVIDIA GPU と、tests/nfr/fixtures/ の 2 人の会話の WAV（two_speakers.wav）が要る",
)
"""WAV・GPU が無い環境で、話者分離ワーカーを使う実機のテストを skip するマーカー。"""


def make_diarization_client(log_dir: Path) -> DiarizationWorkerClient:
    """決定値の待ち時間で、本物の話者分離ワーカーを起動する窓口を作る。"""
    from voice_paste.integrations.diarization.client import (
        DIARIZATION_MODEL_ID,
        DiarizationWorkerClient,
    )

    return DiarizationWorkerClient(
        model_id=DIARIZATION_MODEL_ID,
        log_dir=log_dir,
        ready_timeout=make_limit(DIARIZATION_READY_TIMEOUT_SEC),
        result_timeout=make_limit(DIARIZATION_RESULT_TIMEOUT_SEC),
        stop_timeout=make_limit(DIARIZATION_STOP_TIMEOUT_SEC),
        idle_stop_sec=IDLE_STOP_SEC,
        environ=os.environ,
    )


def read_started_workers(log_text: str) -> list[tuple[int, float]]:
    """ログから、起動した話者分離ワーカーの pid と、起動から ready までの秒を順に返す。"""
    # findall は、パターンの 2 つの組（pid・秒）の文字を並べて返す
    found = cast("list[tuple[str, str]]", STARTED_LOG_PATTERN.findall(log_text))
    return [(int(pid), float(seconds)) for pid, seconds in found]
