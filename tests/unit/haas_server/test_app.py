"""haas_server/app.py（create_app・parse_tuning）の単体テスト。API の流れは結合テスト（tests/integration/haas_server/）が持つ。"""

from __future__ import annotations

import io
import wave
from unittest.mock import MagicMock

import numpy as np
import pytest
from fastapi.testclient import TestClient

PORT = 47824
SOURCE_RATE = 48000
"""送信する WAV のサンプリングレート（サーバーが 16 kHz へ変換する）。"""


def _wav(seconds: float) -> bytes:
    """16 bit・モノラル・48 kHz の無音の WAV のバイト列を作る。"""
    frames = np.zeros(int(SOURCE_RATE * seconds), dtype=np.int16)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(SOURCE_RATE)
        writer.writeframes(frames.tobytes())
    return buffer.getvalue()


def test_create_app_when_host_not_allowed() -> None:
    """Host が合わない要求を断る（異常系）。"""
    from haas_server.app import HaasEngine, create_app

    # 準備
    engine = HaasEngine(
        model_name="m",
        dtype="auto",
        device="cuda",
        split_audio=MagicMock(return_value=[]),
        transcribe_chunks=MagicMock(return_value=[]),
        build_vocabulary=MagicMock(),
        time_chunks=MagicMock(return_value=[]),
    )
    client = TestClient(create_app(engine, port=PORT, request_shutdown=MagicMock()))

    # 実行
    response = client.get("/health", headers={"Host": f"evil.example:{PORT}"})

    # 検証
    assert response.status_code == 403
    assert response.headers["content-type"].startswith("application/problem+json")


def test_create_app_when_long_audio() -> None:
    """長い音声は区切って起こし、区切りの始まりを加算した文の時刻を返却する（正常系）。"""
    from haas_server.app import HaasEngine, create_app
    from haas_server.sentences import CharTimes

    # 準備（40 秒の音声を 20 秒ずつの 2 つの区切りにする engine）
    split_audio = MagicMock(return_value=[(0, 320000), (320000, 640000)])
    transcribe_chunks = MagicMock(return_value=["晴れ。", "雨。"])
    time_chunks = MagicMock(
        return_value=[
            CharTimes(text="晴れ。", starts=[0.5, 0.5, 0.5]),
            CharTimes(text="雨。", starts=[0.5, 0.5]),
        ]
    )
    engine = HaasEngine(
        model_name="m",
        dtype="auto",
        device="cuda",
        split_audio=split_audio,
        transcribe_chunks=transcribe_chunks,
        build_vocabulary=MagicMock(),
        time_chunks=time_chunks,
    )
    client = TestClient(
        create_app(engine, port=PORT, request_shutdown=MagicMock()),
        base_url=f"http://127.0.0.1:{PORT}",
    )

    # 実行
    response = client.post("/transcriptions", files={"audio": ("audio.wav", _wav(40.0))})

    # 検証
    assert response.status_code == 200
    body = response.json()
    assert body["text"] == "晴れ。雨。"
    assert [sentence["text"] for sentence in body["sentences"]] == ["晴れ。", "雨。"]
    assert body["sentences"][0]["start_sec"] == pytest.approx(0.5)
    assert body["sentences"][1]["start_sec"] == pytest.approx(20.5)
    split_audio.assert_called_once()
    transcribe_chunks.assert_called_once()
    assert len(transcribe_chunks.call_args.args[0]) == 2
    time_chunks.assert_called_once()
    assert len(time_chunks.call_args.args[0]) == 2


def test_create_app_when_short_audio() -> None:
    """短い音声は区切らず 1 つの区切りで起こす（正常系）。"""
    from haas_server.app import HaasEngine, create_app
    from haas_server.sentences import CharTimes

    # 準備
    split_audio = MagicMock()
    transcribe_chunks = MagicMock(return_value=["晴れ。"])
    engine = HaasEngine(
        model_name="m",
        dtype="auto",
        device="cuda",
        split_audio=split_audio,
        transcribe_chunks=transcribe_chunks,
        build_vocabulary=MagicMock(),
        time_chunks=MagicMock(return_value=[CharTimes(text="晴れ。", starts=[0.1, 0.2, 0.3])]),
    )
    client = TestClient(
        create_app(engine, port=PORT, request_shutdown=MagicMock()),
        base_url=f"http://127.0.0.1:{PORT}",
    )

    # 実行
    response = client.post("/transcriptions", files={"audio": ("audio.wav", _wav(1.0))})

    # 検証
    assert response.status_code == 200
    split_audio.assert_not_called()
    transcribe_chunks.assert_called_once()
    chunks = transcribe_chunks.call_args.args[0]
    assert len(chunks) == 1
    assert chunks[0].size == pytest.approx(16000, abs=1600)


def test_parse_tuning() -> None:
    """全ての項目を読む（正常系）。"""
    from haas_server.app import TranscribeOptions, parse_tuning

    # 準備
    fields = {
        "short_audio_limit_sec": "20",
        "batch_size": "8",
        "alpha": "3.0",
        "guard": "false",
        "chunk_sec": "15",
        "search_sec": "1",
        "window_sec": "0.05",
        "separator": "。",
    }

    # 実行
    result = parse_tuning(fields)

    # 検証
    assert result == TranscribeOptions(
        short_audio_limit_sec=20.0,
        batch_size=8,
        alpha=3.0,
        guard=False,
        chunk_sec=15.0,
        search_sec=1.0,
        window_sec=0.05,
        separator="。",
    )


def test_parse_tuning_when_missing() -> None:
    """無い項目は既定値（正常系）。"""
    from haas_server.app import TranscribeOptions, parse_tuning

    # 準備
    fields: dict[str, str | None] = {
        "short_audio_limit_sec": None,
        "batch_size": None,
        "alpha": None,
        "guard": None,
        "chunk_sec": None,
        "search_sec": None,
        "window_sec": None,
        "separator": None,
    }

    # 実行
    result = parse_tuning(fields)

    # 検証
    assert result == TranscribeOptions()


@pytest.mark.parametrize(
    ("fields", "field"),
    [
        pytest.param({"batch_size": "0"}, "batch_size", id="batch_size_zero"),
        pytest.param({"chunk_sec": "0.5"}, "chunk_sec", id="chunk_sec_below"),
        pytest.param({"window_sec": "nan"}, "window_sec", id="window_sec_nan"),
    ],
)
def test_parse_tuning_when_out_of_range(fields: dict[str, str | None], field: str) -> None:
    """範囲の外（異常系）。"""
    from haas_server.app import TuningValueError, parse_tuning

    # 実行・検証
    with pytest.raises(TuningValueError) as exc_info:
        parse_tuning(fields)
    assert exc_info.value.field == field


def test_parse_tuning_when_guard_invalid() -> None:
    """guard が true でも false でもない（異常系）。"""
    from haas_server.app import TuningValueError, parse_tuning

    # 実行・検証
    with pytest.raises(TuningValueError) as exc_info:
        parse_tuning({"guard": "yes"})
    assert exc_info.value.field == "guard"


def test_parse_tuning_when_not_number() -> None:
    """数値に読めない（異常系）。"""
    from haas_server.app import TuningValueError, parse_tuning

    # 実行・検証
    with pytest.raises(TuningValueError) as exc_info:
        parse_tuning({"alpha": "abc"})
    assert exc_info.value.field == "alpha"


def test_parse_tuning_when_separator_too_long() -> None:
    """separator が長い（異常系）。"""
    from haas_server.app import TuningValueError, parse_tuning

    # 実行・検証
    with pytest.raises(TuningValueError) as exc_info:
        parse_tuning({"separator": "あ" * 17})
    assert exc_info.value.field == "separator"
