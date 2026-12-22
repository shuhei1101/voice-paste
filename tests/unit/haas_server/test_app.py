"""haas_server/app.py（create_app・parse_tuning）の単体テスト。API の流れは結合テスト（tests/integration/haas_server/）が持つ。"""

from __future__ import annotations

import io
import logging
import wave
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import numpy as np
import pytest
from fastapi.testclient import TestClient

if TYPE_CHECKING:
    from collections.abc import Callable

    from haas_server.app import HaasEngine

PORT = 47824
SOURCE_RATE = 48000
"""送信する WAV のサンプリングレート（サーバーが 16 kHz へ変換する）。"""


def _wav(seconds: float, *, level: int = 0) -> bytes:
    """16 bit・モノラル・48 kHz の、値が level のまま続く WAV のバイト列を作る。"""
    frames = np.full(int(SOURCE_RATE * seconds), level, dtype=np.int16)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(SOURCE_RATE)
        writer.writeframes(frames.tobytes())
    return buffer.getvalue()


def _engine(**overrides: object) -> HaasEngine:
    """1 つの区切りを「晴れ。」と起こす engine を作る。overrides は項目ごとの差し替え。"""
    from haas_server.app import HaasEngine as HaasEngineModel
    from haas_server.sentences import CharTimes

    fields: dict[str, object] = {
        "model_name": "test/model",
        "dtype": "auto",
        "device": "cuda",
        "split_audio": MagicMock(),
        "transcribe_chunks": MagicMock(return_value=["晴れ。"]),
        "build_vocabulary": MagicMock(),
        "time_chunks": MagicMock(return_value=[CharTimes(text="晴れ。", starts=[0.1, 0.2, 0.3])]),
        "supports_mode": True,
        "embed_speaker": MagicMock(),
    }
    # 項目の値は Mock のため、項目名を引数名にして渡す
    return cast("Callable[..., HaasEngine]", HaasEngineModel)(**(fields | overrides))


def _client(engine: HaasEngine) -> TestClient:
    """engine を持つ app の TestClient を作る。"""
    from haas_server.app import create_app

    return TestClient(
        create_app(engine, port=PORT, request_shutdown=MagicMock()),
        base_url=f"http://127.0.0.1:{PORT}",
    )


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
        supports_mode=True,
        embed_speaker=MagicMock(),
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
        supports_mode=True,
        embed_speaker=MagicMock(),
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
        supports_mode=True,
        embed_speaker=MagicMock(),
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


def test_create_app_when_speaker_audio() -> None:
    """登録音声の特徴量を両方の呼び出しに引き渡し、使い回す（正常系）。"""
    # 準備
    embedding = object()
    embed_speaker = MagicMock(return_value=embedding)
    transcribe_chunks = MagicMock(return_value=["晴れ。"])
    engine = _engine(embed_speaker=embed_speaker, transcribe_chunks=transcribe_chunks)
    time_chunks = cast("MagicMock", engine.time_chunks)
    client = _client(engine)
    audio = ("audio.wav", _wav(1.0))
    speaker_audio = ("me.wav", _wav(1.0, level=100))

    # 実行
    responses = [
        client.post("/transcriptions", files={"audio": audio, "speaker_audio": speaker_audio}),
        client.post("/transcriptions", files={"audio": audio, "speaker_audio": speaker_audio}),
        client.post("/transcriptions", files={"audio": audio}),
    ]

    # 検証
    assert [response.status_code for response in responses] == [200, 200, 200]
    embed_speaker.assert_called_once()
    assert [call.args[2] for call in transcribe_chunks.call_args_list] == [
        embedding,
        embedding,
        None,
    ]
    assert [call.args[1] for call in time_chunks.call_args_list] == [embedding, embedding, None]


def test_create_app_when_speaker_audio_changed() -> None:
    """違う登録音声では特徴量を求め直す（正常系）。"""
    # 準備
    embed_speaker = MagicMock()
    client = _client(_engine(embed_speaker=embed_speaker))
    audio = ("audio.wav", _wav(1.0))

    # 実行
    client.post(
        "/transcriptions",
        files={"audio": audio, "speaker_audio": ("a.wav", _wav(1.0, level=100))},
    )
    client.post(
        "/transcriptions",
        files={"audio": audio, "speaker_audio": ("b.wav", _wav(1.0, level=200))},
    )

    # 検証
    assert embed_speaker.call_count == 2


def test_create_app_when_speaker_audio_too_short() -> None:
    """登録音声が短い（異常系）。"""
    # 準備
    embed_speaker = MagicMock()
    transcribe_chunks = MagicMock()
    client = _client(_engine(embed_speaker=embed_speaker, transcribe_chunks=transcribe_chunks))

    # 実行
    response = client.post(
        "/transcriptions",
        files={"audio": ("audio.wav", _wav(1.0)), "speaker_audio": ("me.wav", _wav(0.3))},
    )

    # 検証
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")
    assert "speaker_audio" in response.json()["detail"]
    embed_speaker.assert_not_called()
    transcribe_chunks.assert_not_called()


def test_create_app_when_features_unsupported(caplog: pytest.LogCaptureFixture) -> None:
    """モデルが持たない機能の指定を使用しない（正常系）。"""
    from haas_server.app import TranscribeOptions

    # 準備
    caplog.set_level(logging.WARNING)
    transcribe_chunks = MagicMock(return_value=["晴れ。"])
    client = _client(
        _engine(supports_mode=False, embed_speaker=None, transcribe_chunks=transcribe_chunks)
    )

    # 実行
    response = client.post(
        "/transcriptions",
        files={"audio": ("audio.wav", _wav(1.0)), "speaker_audio": ("me.wav", b"not audio")},
        data={"mode": "intended"},
    )

    # 検証
    assert response.status_code == 200
    transcribe_chunks.assert_called_once()
    assert transcribe_chunks.call_args.args[2:] == (None, TranscribeOptions(mode="verbatim"))
    messages = [record.getMessage() for record in caplog.records if record.levelname == "WARNING"]
    assert len(messages) == 2
    assert "mode" in messages[0]
    assert "test/model" in messages[0]
    assert "speaker_audio" in messages[1]
    assert "test/model" in messages[1]


def test_create_app_when_alpha_zero() -> None:
    """手がかりの強さが 0 なら手がかりを指定しない（正常系）。"""
    # 準備
    build_vocabulary = MagicMock()
    transcribe_chunks = MagicMock(return_value=["晴れ。"])
    client = _client(
        _engine(build_vocabulary=build_vocabulary, transcribe_chunks=transcribe_chunks)
    )

    # 実行
    response = client.post(
        "/transcriptions",
        files={"audio": ("audio.wav", _wav(1.0))},
        data={"vocabulary": '[{"written": "突合", "reading": "とつごう"}]', "alpha": "0"},
    )

    # 検証
    assert response.status_code == 200
    build_vocabulary.assert_not_called()
    transcribe_chunks.assert_called_once()
    assert transcribe_chunks.call_args.args[1] is None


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
        "mode": "intended",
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
        mode="intended",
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
        "mode": None,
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


def test_parse_tuning_when_mode_invalid() -> None:
    """表記の名前が違う（異常系）。"""
    from haas_server.app import TuningValueError, parse_tuning

    # 実行・検証
    with pytest.raises(TuningValueError) as exc_info:
        parse_tuning({"mode": "fast"})
    assert exc_info.value.field == "mode"
