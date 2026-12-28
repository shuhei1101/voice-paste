"""文字起こしの結果を返す（GET /web/transcriptions/{job_id}）の結合テスト。

本物の app とブラウザの音声のキュー（ワーカースレッドつき）を 127.0.0.1 の空きポートに立て、httpx で叩く。
文字起こしのエンジンは偽物で、ジョブの状態はエンジンの動きで作る。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.integration.helpers import WAIT_SEC, Stack, make_audio, wait_until
from voice_paste.shared.errors import EngineError
from voice_paste.shared.types import GlossaryEntry

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

JOB_ID_LENGTH = 22


def test_normal(stack: Stack, tmp_path: Path) -> None:
    """文字起こしが終わったジョブの、補正した文字と行ごとの始まりの時刻を返す（正常系）。"""
    # 準備: 2 区間の文字と始まりの時刻を返し、話し声の範囲は無い（始まりを合わせない）
    stack.engine.segments = ["補正前の文", "次の文"]
    stack.engine.starts = [0.2, 0.6]
    stack.web.glossary = [GlossaryEntry(wrong="補正前", right="補正後")]
    job_id = stack.submit_audio(make_audio("webm", tmp_path))
    assert stack.wait_for_job(job_id, "done")

    # 実行
    first = stack.get_job(job_id)
    second = stack.get_job(job_id)

    # 検証
    expected = {
        "job_id": job_id,
        "state": "done",
        "progress": 1.0,
        "reports_progress": True,
        "text": "補正後の文\n次の文",
        "error": None,
        "lines": [
            {"text": "補正後の文", "start_sec": 0.2},
            {"text": "次の文", "start_sec": 0.6},
        ],
    }
    assert first.status_code == 200
    assert first.json() == expected
    assert second.json() == expected


def test_normal_when_in_progress(stack: Stack, tmp_path: Path) -> None:
    """文字起こし待ち・文字起こし中のジョブの進み具合を返す（正常系）。"""
    # 準備: 1 件目は進み 0.42 を知らせたところで止め、2 件目は待たせる
    reported = {"count": 0}

    def hook(audio_path: Path, on_progress: Callable[[float, float], None]) -> None:
        on_progress(4.2, 10.0)
        reported["count"] += 1
        stack.engine.release.wait(timeout=WAIT_SEC)

    stack.engine.hook = hook
    audio = make_audio("webm", tmp_path)
    running_id = stack.submit_audio(audio)
    assert wait_until(lambda: reported["count"] == 1)
    queued_id = stack.submit_audio(audio)

    # 実行
    running = stack.get_job(running_id).json()
    queued = stack.get_job(queued_id).json()

    # 検証
    assert (
        running["state"],
        running["progress"],
        running["text"],
        running["lines"],
        running["error"],
    ) == ("running", pytest.approx(0.42), None, None, None)
    assert (
        queued["state"],
        queued["progress"],
        queued["text"],
        queued["lines"],
        queued["error"],
    ) == ("queued", 0.0, None, None, None)
    assert running["reports_progress"] is True
    assert queued["reports_progress"] is True


def test_normal_when_engine_reports_no_progress(
    web_stack: Callable[..., Stack], tmp_path: Path
) -> None:
    """設定のエンジンが進みを返さないとき、文字起こし中のジョブに進みを返さないことを添えて返す（正常系）。"""
    # 準備: 進みを返さないエンジンで立て、1 件を進みを知らせないまま止める
    stack = web_stack(reports_progress=False)
    started = {"count": 0}

    def hook(audio_path: Path, on_progress: Callable[[float, float], None]) -> None:
        started["count"] += 1
        stack.engine.release.wait(timeout=WAIT_SEC)

    stack.engine.hook = hook
    job_id = stack.submit_audio(make_audio("webm", tmp_path))
    assert wait_until(lambda: started["count"] == 1)

    # 実行
    response = stack.get_job(job_id)

    # 検証
    body = response.json()
    assert response.status_code == 200
    assert (body["state"], body["progress"], body["reports_progress"]) == ("running", 0.0, False)
    assert (body["text"], body["lines"], body["error"]) == (None, None, None)


def test_normal_when_failed(stack: Stack, tmp_path: Path) -> None:
    """文字起こしに失敗したジョブの理由を返す（正常系）。"""
    # 準備
    stack.engine.error = EngineError("文字起こしワーカー無応答")
    job_id = stack.submit_audio(make_audio("webm", tmp_path))
    assert stack.wait_for_job(job_id, "failed")

    # 実行
    response = stack.get_job(job_id)

    # 検証
    body = response.json()
    assert response.status_code == 200
    assert body["state"] == "failed"
    assert "文字起こしワーカー無応答" in body["error"]
    assert body["text"] is None
    assert body["lines"] is None


def test_error_when_origin_not_allowed(stack: Stack, tmp_path: Path) -> None:
    """許す Origin に無い Origin が付いた要求を断る（異常系）。"""
    # 準備
    stack.engine.segments = ["起こした文字"]
    job_id = stack.submit_audio(make_audio("webm", tmp_path))
    assert stack.wait_for_job(job_id, "done")

    # 実行
    response = stack.get_job(job_id, headers={"Origin": "http://evil.example"})

    # 検証
    assert response.status_code == 403
    assert response.headers["content-type"].startswith("application/problem+json")
    assert "起こした文字" not in response.text


def test_error_when_job_not_found(web_stack: Callable[..., Stack], tmp_path: Path) -> None:
    """受け付けていない job_id と、件数を超えて捨てたジョブを 404 にする（異常系）。"""
    # 準備: 終わったジョブを持つ件数を 1 件にし、2 件を終わらせる
    stack = web_stack(max_finished=1)
    audio = make_audio("webm", tmp_path)
    first_id = stack.submit_audio(audio)
    assert stack.wait_for_job(first_id, "done")
    second_id = stack.submit_audio(audio)
    assert stack.wait_for_job(second_id, "done")

    # 実行
    missing = stack.get_job("q3Vb8sXk2mJf0tLw9eRzAg")
    discarded = stack.get_job(first_id)
    kept = stack.get_job(second_id)

    # 検証
    assert missing.status_code == 404
    assert missing.headers["content-type"].startswith("application/problem+json")
    assert discarded.status_code == 404
    assert kept.status_code == 200
    assert kept.json()["state"] == "done"


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="without_origin"),
        pytest.param({"Origin": "http://evil.example"}, id="not_allowed_origin"),
    ],
)
def test_error_when_running_on_linux(linux_stack: Stack, headers: dict[str, str]) -> None:
    """常駐サービスが Linux で動いているときは、Origin によらず 404 を返す（異常系）。"""
    # 実行
    response = linux_stack.get_job("q3Vb8sXk2mJf0tLw9eRzAg", headers=headers)

    # 検証
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
