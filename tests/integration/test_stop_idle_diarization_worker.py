"""使用されない話者分離ワーカーを止める（DiarizationWorkerClient.stop_if_idle）の結合テスト。

本物の DiarizationWorkerClient に、偽の話者分離ワーカー（fake_diarization_worker.py）を子プロセスとして起動させる。
常駐サービスのタイマーの発火は stop_if_idle の呼び出しで、時計はテストが進める時計で代える。
"""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
from typing import TYPE_CHECKING

import pytest

from tests.integration.helpers import (
    DIARIZATION_STOP_KEY,
    WAIT_SEC,
    build_diarization_client,
    use_fake_diarization_worker,
    wait_until,
)
from tests.support.audio import write_silent_wav
from voice_paste.shared.types import SpeakerTurn

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from voice_paste.integrations.diarization.client import DiarizationWorkerClient

IDLE_STOP_SEC = 60.0
"""使用されない時間の上限（設定の diarization.idle_stop_minutes の 1 分）。"""

AUDIO_SEC = 2.0
"""分離を依頼する音声の長さ。"""

TURNS = [
    SpeakerTurn(start=0.0, end=1.0, speaker=0),
    SpeakerTurn(start=1.0, end=2.0, speaker=1),
]
"""偽のワーカーが 2 秒の音声に返す話者の範囲（既定の半分ずつ）。"""


class SteppedClock:
    """テストが進める単調な時計（秒）。"""

    def __init__(self) -> None:
        self.current = 0.0

    def __call__(self) -> float:
        """今の時刻を返す。"""
        return self.current

    def advance(self, seconds: float) -> None:
        """時計を seconds 秒進める。"""
        self.current += seconds


@pytest.fixture
def clock() -> SteppedClock:
    """テストが進める時計。"""
    return SteppedClock()


@pytest.fixture
def audio(tmp_path: Path) -> Path:
    """分離を依頼する無音の WAV。"""
    return write_silent_wav(tmp_path / "audio.wav", AUDIO_SEC)


@pytest.fixture
def client_factory(tmp_path: Path, clock: SteppedClock) -> Iterator[list[DiarizationWorkerClient]]:
    """作った窓口を覚え、テストの後に子プロセスを止める。"""
    clients: list[DiarizationWorkerClient] = []
    yield clients
    for client in clients:
        client.close()


def _client(
    tmp_path: Path, clock: SteppedClock, clients: list[DiarizationWorkerClient]
) -> DiarizationWorkerClient:
    """テストが進める時計で窓口を作り、後片付けの対象に覚える。"""
    client = build_diarization_client(tmp_path, idle_stop_sec=IDLE_STOP_SEC, now=clock)
    clients.append(client)
    return client


@pytest.fixture
def other_worker() -> Iterator[subprocess.Popen[bytes]]:
    """文字起こしワーカーの代わりに動かし続ける子プロセス。"""
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
    yield process
    process.kill()
    process.wait()


def test_normal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    clock: SteppedClock,
    audio: Path,
    client_factory: list[DiarizationWorkerClient],
    other_worker: subprocess.Popen[bytes],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """使用されない時間の上限がたった話者分離ワーカーを止める（正常系）。"""
    # 準備: 分離を 1 回処理し終える
    caplog.set_level(logging.INFO)
    worker = use_fake_diarization_worker(tmp_path, monkeypatch, "normal")
    client = _client(tmp_path, clock, client_factory)
    client.diarize(audio)
    clock.advance(IDLE_STOP_SEC)

    # 実行
    stopped = client.stop_if_idle()

    # 検証: 話者分離ワーカーだけが終わり、止めたことをログに書く
    assert stopped is True
    assert worker.pids("exit") == worker.pids("start")
    assert other_worker.poll() is None
    assert "使用されない話者分離ワーカーを止めた" in caplog.text

    # 実行: 続けて分離を依頼する
    turns = client.diarize(audio)

    # 検証: 起動し直したワーカーが区間を返す
    assert turns == TURNS
    assert len(worker.pids("start")) == 2


def test_normal_when_next_request_before_limit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    clock: SteppedClock,
    audio: Path,
    client_factory: list[DiarizationWorkerClient],
) -> None:
    """上限の前に分離を依頼されたら、数え直して止めない（正常系）。"""
    # 準備: 1 回目の分離を処理し、上限の前に 2 回目を依頼する
    worker = use_fake_diarization_worker(tmp_path, monkeypatch, "normal")
    client = _client(tmp_path, clock, client_factory)
    client.diarize(audio)
    clock.advance(IDLE_STOP_SEC / 2)
    client.diarize(audio)
    clock.advance(IDLE_STOP_SEC / 2)

    # 実行: 1 回目の処理の終わりから上限がたった
    stopped_after_first = client.stop_if_idle()

    # 検証: まだ動いていて、2 回目も 1 回目と同じプロセスが処理した
    assert stopped_after_first is False
    assert worker.pids("exit") == []
    assert len(set(worker.pids("diarize"))) == 1

    # 実行: 2 回目の処理の終わりから上限がたった
    clock.advance(IDLE_STOP_SEC / 2)
    stopped_after_second = client.stop_if_idle()

    # 検証
    assert stopped_after_second is True
    assert worker.pids("exit") == worker.pids("start")


def test_normal_when_idle_limit_during_diarization(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    clock: SteppedClock,
    audio: Path,
    client_factory: list[DiarizationWorkerClient],
) -> None:
    """処理中は数えず、処理を終えた時刻から数え始める（正常系）。"""
    # 準備: 合図まで結果を返さないワーカーに分離を依頼する
    worker = use_fake_diarization_worker(tmp_path, monkeypatch, "hold_result")
    client = _client(tmp_path, clock, client_factory)
    results: list[list[SpeakerTurn]] = []
    request = threading.Thread(target=lambda: results.append(client.diarize(audio)))
    request.start()
    assert wait_until(lambda: worker.pids("diarize") != [], timeout_sec=WAIT_SEC * 6)

    # 実行: 処理中に上限を超えて時計を進める
    clock.advance(IDLE_STOP_SEC * 2)
    stopped_during = client.stop_if_idle()

    # 検証: 処理中は止めない
    assert stopped_during is False
    assert worker.pids("exit") == []

    # 実行: 合図して処理を終えさせる
    worker.open_gate()
    request.join(WAIT_SEC)

    # 検証: 区間が返り、処理を終えた時刻からはまだ上限がたっていない
    assert results == [TURNS]
    assert client.stop_if_idle() is False

    # 実行: 処理を終えてから上限がたつ
    clock.advance(IDLE_STOP_SEC)
    stopped_after = client.stop_if_idle()

    # 検証
    assert stopped_after is True
    assert worker.pids("exit") == worker.pids("start")


def test_error_when_worker_ignores_stop(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    clock: SteppedClock,
    audio: Path,
    client_factory: list[DiarizationWorkerClient],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """終了を待つ上限の時間まで終わらないワーカーを強制終了する（異常系）。"""
    # 準備: 終了の指示に応じないワーカーで分離を 1 回処理し終える
    caplog.set_level(logging.INFO)
    worker = use_fake_diarization_worker(tmp_path, monkeypatch, "ignore_stop")
    client = _client(tmp_path, clock, client_factory)
    client.diarize(audio)
    clock.advance(IDLE_STOP_SEC)

    # 実行
    stopped = client.stop_if_idle()

    # 検証: 例外を出さずに止め、強制終了したことをログに書く。次の依頼は起動し直したワーカーが処理する
    assert stopped is True
    assert "話者分離ワーカーが終了しないので止めた" in caplog.text
    assert f"1 秒（設定 {DIARIZATION_STOP_KEY}）" in caplog.text
    assert client.diarize(audio) == TURNS
    assert len(set(worker.pids("start"))) == 2


def test_normal_when_request_during_stop(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    clock: SteppedClock,
    audio: Path,
    client_factory: list[DiarizationWorkerClient],
) -> None:
    """終了の指示から終了までの間に来た分離の依頼を、止め終えてから起動し直したワーカーへ引き渡す（正常系）。"""
    # 準備: 終了の指示を受けてから合図まで終わらないワーカーで分離を 1 回処理し終え、上限をたたせて止め始める
    worker = use_fake_diarization_worker(tmp_path, monkeypatch, "hold_stop")
    client = _client(tmp_path, clock, client_factory)
    client.diarize(audio)
    clock.advance(IDLE_STOP_SEC)
    stopping = threading.Thread(target=client.stop_if_idle)
    stopping.start()

    # 実行: 止めている間に分離を依頼し、その後に合図して止め終えさせる
    results: list[list[SpeakerTurn]] = []
    request = threading.Thread(target=lambda: results.append(client.diarize(audio)))
    request.start()
    worker.open_gate()
    stopping.join(WAIT_SEC)
    request.join(WAIT_SEC * 6)

    # 検証: 依頼は起動し直したワーカーが処理し、止めたワーカーへは 1 回目しか引き渡していない
    first_pid, second_pid = worker.pids("start")
    assert results == [TURNS]
    assert first_pid != second_pid
    assert worker.pids("diarize") == [first_pid, second_pid]
