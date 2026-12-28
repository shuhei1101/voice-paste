"""呼び出し元へ返す（コールバック先への POST）の結合テスト。

API の開始・停止・完了を本物の app へ呼んで、起こした文字などがコールバック先のテスト用の受信先へ届くまでを確かめる。
マイク・システム音量・文字起こしのエンジンは偽物。再送の間隔だけ短くしてある。
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import TYPE_CHECKING

from tests.integration.helpers import (
    SEGMENT_PHASES,
    SESSION_LIMIT,
    START,
    VOLUME_BEFORE,
    FakeDiarizer,
    Stack,
    windows,
)
from tests.support.settings import make_settings
from voice_paste.features.outputs.callback.service import CALLBACK_RETRY_COUNT
from voice_paste.shared.errors import EngineError
from voice_paste.shared.types import GlossaryEntry

if TYPE_CHECKING:
    from collections.abc import Callable

    import pytest

    from voice_paste.shared.settings import Settings

RECEIVER_DELAY_SEC = 1.0
"""受信先が返送を受け取ってから 2xx を返すまでの取り決めの上限（非機能要件の返送のタイムアウトと再送）。"""


def _complete_session(stack: Stack) -> str:
    """API で開始・停止・完了を呼び、録音セッションの ID を返す。"""
    session_id = stack.start_session()
    stack.post(f"/sessions/{session_id}/stop")
    assert stack.post(f"/sessions/{session_id}/complete").status_code == 202
    return session_id


def test_normal(stack: Stack) -> None:
    """起こした文字をコールバック先へ送信する（正常系）。"""
    # 準備
    stack.engine.segments = ["てすと"]

    # 実行
    session_id = _complete_session(stack)

    # 検証
    assert stack.wait_for_idle()
    assert stack.receiver.received == [
        {
            "session_id": session_id,
            "result": "transcribed",
            "text": "てすと",
            "error": None,
            "segment_number": None,
            "segment_count": None,
            "started_at": None,
            "ended_at": None,
        }
    ]


def test_normal_when_empty(stack: Stack) -> None:
    """空の文字をコールバック先へ送信する（正常系）。"""
    # 準備
    stack.engine.segments = []

    # 実行
    session_id = _complete_session(stack)

    # 検証
    assert stack.wait_for_idle()
    assert stack.receiver.received == [
        {
            "session_id": session_id,
            "result": "transcribed",
            "text": "",
            "error": None,
            "segment_number": None,
            "segment_count": None,
            "started_at": None,
            "ended_at": None,
        }
    ]


def test_normal_when_edge_phrases_removed_all(edge_phrase_stack: Stack) -> None:
    """文頭・文末の文言の削除で全ての文字が消えた録音の、空の文字をコールバック先へ送信する（正常系）。"""
    # 準備
    edge_phrase_stack.glossary.append(GlossaryEntry(wrong="晴れ", right="快晴"))
    edge_phrase_stack.engine.segments = ["ありがとうございました。"]

    # 実行
    session_id = _complete_session(edge_phrase_stack)

    # 検証
    assert edge_phrase_stack.wait_for_idle()
    assert edge_phrase_stack.receiver.received == [
        {
            "session_id": session_id,
            "result": "transcribed",
            "text": "",
            "error": None,
            "segment_number": None,
            "segment_count": None,
            "started_at": None,
            "ended_at": None,
        }
    ]


def test_normal_when_transcription_failed(stack: Stack) -> None:
    """文字起こしの失敗をコールバック先へ送信する（正常系）。"""
    # 準備
    stack.engine.error = EngineError("エンジンが落ちた")

    # 実行
    session_id = _complete_session(stack)

    # 検証
    assert stack.wait_for_idle()
    assert len(stack.receiver.received) == 1
    payload = stack.receiver.received[0]
    assert payload["session_id"] == session_id
    assert payload["result"] == "failed"
    assert payload["text"] == ""
    assert "エンジンが落ちた" in str(payload["error"])


def test_normal_when_truncated(stack: Stack) -> None:
    """完了が来ないまま上限で打ち切ったことをコールバック先へ送信する（正常系）。"""
    # 準備
    session_id = stack.start_session()
    stack.clock.current = START + SESSION_LIMIT

    # 実行
    truncated = stack.manager.truncate_if_expired()

    # 検証
    assert truncated is True
    assert stack.wait_for_idle()
    assert stack.receiver.received == [
        {
            "session_id": session_id,
            "result": "truncated",
            "text": "",
            "error": None,
            "segment_number": None,
            "segment_count": None,
            "started_at": None,
            "ended_at": None,
        }
    ]


TIME_PATTERN = re.compile(r"\A\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z\Z")
"""区間の時刻の形式（UTC の ISO 8601。ミリ秒までで末尾は Z）。"""


def _times(payload: dict[str, object]) -> tuple[datetime, datetime]:
    """区間の返送の started_at・ended_at が決めた形式であることを確かめ、datetime にして返す。"""
    started_at = payload["started_at"]
    ended_at = payload["ended_at"]
    assert isinstance(started_at, str)
    assert isinstance(ended_at, str)
    assert TIME_PATTERN.match(started_at)
    assert TIME_PATTERN.match(ended_at)
    return datetime.fromisoformat(started_at), datetime.fromisoformat(ended_at)


def _optional_int(value: object) -> int | None:
    """届いた中身の値が整数か None であることを確かめて返す。"""
    assert value is None or isinstance(value, int), f"整数でない（{value!r}）"
    return value


def _rows(stack: Stack) -> list[tuple[str, int | None, int | None]]:
    """コールバック先に届いた中身を届いた順に、(result, segment_number, segment_count) の並びで返す。"""
    return [
        (
            str(payload["result"]),
            _optional_int(payload["segment_number"]),
            _optional_int(payload["segment_count"]),
        )
        for payload in stack.receiver.received
    ]


def test_normal_when_continuous_segment(stack: Stack) -> None:
    """連続録音で起こした区間の文字を、通し番号を付けて区切った順に送信する（正常系）。"""
    # 準備: 区間が 2 つ区切れる音を流す
    stack.set_segments(2)
    stack.start_session(continuous=True)

    # 実行
    stack.feed_segments(2)

    # 検証: 区間の返送が通し番号の順に届き、連続録音は続いている
    assert stack.wait_for_received(2)
    assert _rows(stack) == [("transcribed", 1, None), ("transcribed", 2, None)]
    assert [payload["text"] for payload in stack.receiver.received] == ["てすと", "てすと"]
    first_start, first_end = _times(stack.receiver.received[0])
    second_start, second_end = _times(stack.receiver.received[1])
    assert first_start < first_end
    assert second_start < second_end
    assert first_end <= second_start
    assert stack.state() == "recording"


def test_normal_when_continuous_segment_failed(stack: Stack) -> None:
    """連続録音の区間の文字起こしの失敗を通し番号つきで送信し、連続録音は続ける（正常系）。"""
    # 準備: 2 つ目の区間だけ文字起こしに失敗させる
    stack.engine.error_on_calls = {2}
    stack.set_segments(3)
    stack.start_session(continuous=True)

    # 実行
    stack.feed_segments(3)

    # 検証
    assert stack.wait_for_received(3)
    assert _rows(stack) == [
        ("transcribed", 1, None),
        ("failed", 2, None),
        ("transcribed", 3, None),
    ]
    failed = stack.receiver.received[1]
    assert failed["text"] == ""
    assert "失敗" in str(failed["error"])
    failed_start, failed_end = _times(failed)
    assert failed_start < failed_end
    assert stack.state() == "recording"


def test_normal_when_continuous_completed(stack: Stack) -> None:
    """連続録音を完了すると、最後の区間を送信した後に完了したことと区間の数を送信する（正常系）。"""
    # 準備
    stack.set_segments(2)
    session_id = stack.start_session(continuous=True)
    stack.feed_segments(2)
    assert stack.wait_for_received(2)

    # 実行
    assert stack.post(f"/sessions/{session_id}/complete").status_code == 202

    # 検証
    assert stack.wait_for_idle()
    assert _rows(stack) == [
        ("transcribed", 1, None),
        ("transcribed", 2, None),
        ("completed", None, 2),
    ]
    assert stack.receiver.received[2]["session_id"] == session_id
    assert stack.receiver.received[2]["text"] == ""
    assert stack.receiver.received[2]["started_at"] is None
    assert stack.receiver.received[2]["ended_at"] is None


def test_normal_when_continuous_segmenter_failed(stack: Stack) -> None:
    """区切りに失敗して録音が止まった連続録音は、それまでの区間を送信した後に、失敗したことと理由・区間の数を送信する（正常系）。"""
    # 準備: 2 つの区間を区切った後の最初の窓の判定で例外を送出する
    cut_windows = sum(count for _, count in SEGMENT_PHASES) * 2
    stack.set_segments(2)
    stack.vad.fail_on_call = cut_windows + 1
    stack.vad.error = RuntimeError("VAD が落ちた")
    session_id = stack.start_session(continuous=True)

    # 実行
    stack.feed_segments(2)
    stack.microphone.feed(1.0)

    # 検証
    assert stack.wait_for_idle()
    assert _rows(stack) == [
        ("transcribed", 1, None),
        ("transcribed", 2, None),
        ("failed", None, 2),
    ]
    ending = stack.receiver.received[2]
    assert ending["text"] == ""
    assert "VAD が落ちた" in str(ending["error"])
    assert stack.microphone.streams[0].closed
    stack.finish_recording_tasks()
    assert stack.volume.level == VOLUME_BEFORE
    assert stack.post(f"/sessions/{session_id}/complete").status_code == 404


def test_error_when_continuous_segment_unreachable(
    stack: Stack, caplog: pytest.LogCaptureFixture
) -> None:
    """連続録音の区間が決めた回数まで再送しても届かなければ、ログに書いて次の区間へ進む（異常系）。"""
    # 準備: 1 つ目は届き、2 つ目の区間には常に 500 を返し、3 つ目からまた届く
    caplog.set_level(logging.WARNING)
    stack.receiver.statuses = [200] + [500] * (1 + CALLBACK_RETRY_COUNT)
    stack.set_segments(3)
    session_id = stack.start_session(continuous=True)

    # 実行
    stack.feed_segments(3)

    # 検証
    assert stack.wait_for_received(1 + (1 + CALLBACK_RETRY_COUNT) + 1)
    numbers = [payload["segment_number"] for payload in stack.receiver.received]
    assert numbers == [1] + [2] * (1 + CALLBACK_RETRY_COUNT) + [3]
    errors = [record.getMessage() for record in caplog.records if record.levelno == logging.ERROR]
    assert any(session_id in message and "区間: 2" in message for message in errors)
    assert stack.state() == "recording"


def test_error_when_callback_unreachable(stack: Stack, caplog: pytest.LogCaptureFixture) -> None:
    """決めた回数まで再送しても届かなければログに書いて終える（異常系）。"""
    # 準備
    caplog.set_level(logging.WARNING)
    stack.receiver.default_status = 500

    # 実行
    session_id = _complete_session(stack)

    # 検証
    assert stack.wait_for_idle()
    assert len(stack.receiver.received) == 1 + CALLBACK_RETRY_COUNT
    errors = [record.getMessage() for record in caplog.records if record.levelno == logging.ERROR]
    assert any(session_id in message for message in errors)


def test_error_when_callback_timeout(
    stack_with_settings: Callable[[Settings], Stack], caplog: pytest.LogCaptureFixture
) -> None:
    """返送のタイムアウトを過ぎた送信を再送し、決めた回数まで応答が無ければログに書いて終える（異常系）。"""
    # 準備: 受信先は、返送のタイムアウトより長く応答しない
    caplog.set_level(logging.WARNING)
    stack = stack_with_settings(make_settings(api={"timeouts": {"callback_sec": 0.2}}))
    stack.receiver.delay_sec = RECEIVER_DELAY_SEC

    # 実行
    session_id = _complete_session(stack)

    # 検証
    assert stack.wait_for_idle()
    assert len(stack.receiver.received) == 1 + CALLBACK_RETRY_COUNT
    errors = [record.getMessage() for record in caplog.records if record.levelno == logging.ERROR]
    assert any(
        session_id in message and "0.2 秒（設定 api.timeouts.callback_sec）" in message
        for message in errors
    )


def test_normal_when_receiver_waits_one_second(stack: Stack) -> None:
    """受信先が 1 秒待ってから 2xx を返しても再送されない（正常系）。"""
    # 準備
    stack.receiver.delay_sec = RECEIVER_DELAY_SEC

    # 実行
    session_id = _complete_session(stack)

    # 検証
    assert stack.wait_for_idle()
    assert [payload["session_id"] for payload in stack.receiver.received] == [session_id]


def test_normal_when_diarize_and_line_breaks(stack: Stack) -> None:
    """録音セッションの話者分離・改行の指定で起こした文字を、話者のラベルと改行を付けてコールバック先へ送信する（正常系）。"""
    # 準備: 話者は A（0〜4 秒）・B（4〜8 秒）、無音は 1.5〜2.7 秒、区切った音声ごとに文を返す
    stack.diarization.diarize = FakeDiarizer([[(0.0, 0.5, 0), (0.5, 1.0, 1)]])
    stack.split_vad.phases = ((1.0, windows(1.5)), (0.0, windows(1.2)))
    stack.split_vad.tail = 1.0
    stack.engine.responses = [["一つ目の文"], ["二つ目の文"], ["三つ目の文"], ["指定なしの文"]]
    session_id = stack.start_session(options={"diarize": True, "line_breaks": True})
    stack.microphone.feed(8.0)
    stack.post(f"/sessions/{session_id}/stop")

    # 実行
    assert stack.post(f"/sessions/{session_id}/complete").status_code == 202

    # 検証: A の行は無音の位置で改行し、B の行が続く
    assert stack.wait_for_received(1)
    assert stack.receiver.received[0]["result"] == "transcribed"
    assert stack.receiver.received[0]["text"] == "話者A: 一つ目の文\n二つ目の文\n話者B: 三つ目の文"

    # 実行: 指定なしの録音を完了する
    assert stack.wait_for_idle()
    plain_id = stack.start_session()
    stack.microphone.feed(8.0)
    stack.post(f"/sessions/{plain_id}/stop")
    assert stack.post(f"/sessions/{plain_id}/complete").status_code == 202

    # 検証: 同じ差し替えでも、話者のラベルと改行を持たない
    assert stack.wait_for_received(2)
    assert stack.receiver.received[1]["text"] == "指定なしの文"


def test_normal_when_continuous_segment_diarized(stack: Stack) -> None:
    """連続録音の区間ごとに話者のラベルを `話者A: ` から付け直して送信する（正常系）。"""
    # 準備: 区間 1 は声 X・声 Y の順、区間 2 は声 Y・声 X の順に話す（話者の番号は X が 0、Y が 1）
    stack.diarization.diarize = FakeDiarizer(
        [[(0.0, 0.5, 0), (0.5, 1.0, 1)], [(0.0, 0.5, 1), (0.5, 1.0, 0)]]
    )
    stack.engine.responses = [["声Xの文1"], ["声Yの文1"], ["声Yの文2"], ["声Xの文2"]]
    stack.set_segments(2)
    stack.start_session(continuous=True, options={"diarize": True})

    # 実行
    stack.feed_segments(2)

    # 検証: どちらの区間も `話者A: ` で始まり、区間 2 の `話者A: ` は声 Y の文
    assert stack.wait_for_received(2)
    assert _rows(stack) == [("transcribed", 1, None), ("transcribed", 2, None)]
    assert [payload["text"] for payload in stack.receiver.received] == [
        "話者A: 声Xの文1\n話者B: 声Yの文1",
        "話者A: 声Yの文2\n話者B: 声Xの文2",
    ]
    assert stack.state() == "recording"
