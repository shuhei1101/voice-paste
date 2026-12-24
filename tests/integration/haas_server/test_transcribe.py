"""音声を文字に起こす（POST /transcriptions）の結合テスト。

Haas のモデルは偽物に差し替える（GPU を使わない）。
"""

from __future__ import annotations

import json
import logging
import re
from typing import TYPE_CHECKING

import httpx
import pytest

from tests.integration.haas_server.helpers import (
    CRASH_LINE,
    FAKE_CHAR_STEP_SEC,
    FAKE_PLAIN_TEXT,
    FAKE_SENTENCES,
    FAKE_TEXT,
    MODEL_RATE,
    PLAIN_MODEL_NAME,
    TOLERANCE_SAMPLES,
    FakeModel,
    make_wav,
    make_webm,
)
from tests.integration.haas_server.server_process import EXIT_WAIT_SEC, run_server

if TYPE_CHECKING:
    from pathlib import Path

    from fastapi.testclient import TestClient

SHORT_SECONDS = 3
LONG_SECONDS = 40
TUNING_SECONDS = 25
DEFAULT_SHORT_AUDIO_LIMIT_SEC = 30
SPEAKER_SECONDS = 10
SECOND_SENTENCE_PLAIN_INDEX = FAKE_PLAIN_TEXT.index("とつごうの")
"""2 つ目の文の最初の文字「突」が対応する、Vocabulary 無しの文字の位置。"""


def _post(
    client: TestClient,
    audio: bytes,
    *,
    vocabulary: str | None = None,
    tuning: dict[str, str] | None = None,
    speaker_audio: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    """音声と手がかりと調整の値と登録音声を multipart で送信する。"""
    data = ({} if vocabulary is None else {"vocabulary": vocabulary}) | (tuning or {})
    files = {"audio": ("audio", audio)}
    if speaker_audio is not None:
        files["speaker_audio"] = ("speaker_audio", speaker_audio)
    return client.post("/transcriptions", files=files, data=data, headers=headers)


def test_normal(client: TestClient, model: FakeModel) -> None:
    """短い WAV を、読みのある単語と読みの無い単語の手がかりつきで起こす（正常系）。"""
    # 準備
    vocabulary = json.dumps(
        [{"written": "突合", "reading": "とつごう"}, {"written": "voice-paste", "reading": None}]
    )

    # 実行
    response = _post(client, make_wav(SHORT_SECONDS), vocabulary=vocabulary)
    next_response = _post(client, make_wav(SHORT_SECONDS), vocabulary=vocabulary)

    # 検証
    assert response.status_code == 200
    body = response.json()
    assert body["text"] == FAKE_TEXT
    assert model.samples[0].ndim == 1
    assert abs(len(model.samples[0]) - MODEL_RATE * SHORT_SECONDS) < TOLERANCE_SAMPLES
    assert model.vocabularies[0] == {"突合": ["とつごう"], "voice-paste": []}
    # 文の文字をつなぐと text と一致し、表記が変わった 2 つ目の文は Vocabulary 無しの文字の位置の時刻
    assert "".join(sentence["text"] for sentence in body["sentences"]) == body["text"]
    assert [sentence["text"] for sentence in body["sentences"]] == list(FAKE_SENTENCES)
    assert [sentence["start_sec"] for sentence in body["sentences"]] == pytest.approx(
        [0.0, SECOND_SENTENCE_PLAIN_INDEX * FAKE_CHAR_STEP_SEC]
    )
    # 時刻つきで起こした後の次の Vocabulary つきの要求も起こせる
    assert next_response.status_code == 200
    assert next_response.json() == body


def test_normal_when_longer_than_30_seconds(client: TestClient, model: FakeModel) -> None:
    """30 秒を超える音声を静かな箇所で区切って起こす（正常系）。"""
    # 実行
    response = _post(client, make_wav(LONG_SECONDS))

    # 検証
    assert response.status_code == 200
    body = response.json()
    chunk_count = len(model.samples)
    assert chunk_count >= 2
    assert body["text"] == FAKE_TEXT * chunk_count
    assert all(len(chunk) <= DEFAULT_SHORT_AUDIO_LIMIT_SEC * MODEL_RATE for chunk in model.samples)
    # 区切りごとに 2 つの文に分かれ、区切りの境目をまたぐ文が無い
    assert [sentence["text"] for sentence in body["sentences"]] == list(
        FAKE_SENTENCES
    ) * chunk_count
    # 2 つ目の区切りの文は、区切りの始まりの時刻を加算した値
    second_start_sec = len(model.samples[0]) / MODEL_RATE
    assert [sentence["start_sec"] for sentence in body["sentences"][2:4]] == pytest.approx(
        [second_start_sec, second_start_sec + SECOND_SENTENCE_PLAIN_INDEX * FAKE_CHAR_STEP_SEC]
    )


def test_normal_when_no_vocabulary(client: TestClient, model: FakeModel) -> None:
    """vocabulary を付けない要求は、手がかりを指定せずに起こす（正常系）。"""
    # 実行
    response = _post(client, make_wav(SHORT_SECONDS))

    # 検証
    assert response.status_code == 200
    assert model.vocabularies == [None]


def test_normal_when_browser_audio(client: TestClient, model: FakeModel) -> None:
    """ブラウザが録った webm の音声を復号して起こす（正常系）。"""
    # 実行
    response = _post(client, make_webm(SHORT_SECONDS))

    # 検証
    assert response.status_code == 200
    assert response.json()["text"] == FAKE_TEXT
    assert abs(len(model.samples[0]) - MODEL_RATE * SHORT_SECONDS) < TOLERANCE_SAMPLES


def test_error_when_audio_unreadable(client: TestClient, model: FakeModel) -> None:
    """音声として読めないファイルを断る（異常系）。"""
    # 実行
    response = _post(client, "音声ではない".encode())

    # 検証
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")
    assert "音声を読めない" in response.json()["detail"]
    assert model.samples == []


@pytest.mark.parametrize(
    "vocabulary",
    [
        pytest.param('[{"written": "", "reading": "から"}]', id="empty_written"),
        pytest.param('{"written": "突合"}', id="not_array"),
        pytest.param("not json", id="not_json"),
    ],
)
def test_error_when_vocabulary_invalid(
    client: TestClient, model: FakeModel, vocabulary: str
) -> None:
    """vocabulary が JSON の配列でないか、written が空の要素がある要求を断る（異常系）。"""
    # 実行
    response = _post(client, make_wav(SHORT_SECONDS), vocabulary=vocabulary)

    # 検証
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")
    assert "手がかり" in response.json()["detail"]
    assert model.samples == []


def test_error_when_transcription_failed(
    client: TestClient, model: FakeModel, caplog: pytest.LogCaptureFixture
) -> None:
    """モデルが例外を送出したら 500 を返し、次の要求は受け付ける（異常系）。"""
    # 準備
    caplog.set_level(logging.INFO)
    model.errors.append(RuntimeError("GPU のメモリが足りない"))

    # 実行
    failed = _post(client, make_wav(SHORT_SECONDS))
    succeeded = _post(client, make_wav(SHORT_SECONDS))

    # 検証
    assert failed.status_code == 500
    assert failed.headers["content-type"].startswith("application/problem+json")
    assert "GPU のメモリが足りない" in failed.json()["detail"]
    assert succeeded.status_code == 200
    assert succeeded.json()["text"] == FAKE_TEXT
    errors = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert len(errors) == 1
    assert errors[0].exc_info is not None


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({"Host": "evil.example:47824"}, id="host"),
        pytest.param({"Origin": "http://evil.example"}, id="origin"),
    ],
)
def test_error_when_origin_not_allowed(
    client: TestClient,
    model: FakeModel,
    caplog: pytest.LogCaptureFixture,
    headers: dict[str, str],
) -> None:
    """Host が合わない要求と、Origin が付いた要求を、起こさずに断る（異常系）。"""
    # 準備
    caplog.set_level(logging.WARNING)

    # 実行
    response = _post(client, make_wav(SHORT_SECONDS), headers=headers)

    # 検証
    assert response.status_code == 403
    assert response.headers["content-type"].startswith("application/problem+json")
    assert model.samples == []
    assert "evil.example" in caplog.text


def test_normal_when_tuning_values(client: TestClient, model: FakeModel) -> None:
    """要求の調整の値を、起こし方の選択と haas_asr の引数に使用する（正常系）。"""
    # 準備
    vocabulary = json.dumps([{"written": "突合", "reading": "とつごう"}])
    tuning = {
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
    response = _post(client, make_wav(TUNING_SECONDS), vocabulary=vocabulary, tuning=tuning)

    # 検証
    assert response.status_code == 200
    chunk_count = len(model.samples)
    assert chunk_count >= 2
    assert response.json()["text"] == "。".join([FAKE_TEXT] * chunk_count)
    assert model.split_kwargs == [
        {"chunk_seconds": 15.0, "search_seconds": 1.0, "window_seconds": 0.05}
    ]
    assert model.transcribe_kwargs == [{"batch_size": 8, "guard": False}]
    assert model.alphas == [3.0]


@pytest.mark.parametrize(
    ("tuning", "field"),
    [
        pytest.param({"batch_size": "0"}, "batch_size", id="batch_size_zero"),
        pytest.param({"guard": "yes"}, "guard", id="guard_yes"),
    ],
)
def test_error_when_tuning_value_invalid(
    client: TestClient,
    model: FakeModel,
    caplog: pytest.LogCaptureFixture,
    tuning: dict[str, str],
    field: str,
) -> None:
    """範囲の外か型の合わない調整の値を持つ要求を、起こさずに断る（異常系）。"""
    # 実行
    with caplog.at_level(logging.WARNING):
        response = _post(client, make_wav(SHORT_SECONDS), tuning=tuning)

    # 検証
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")
    assert field in response.json()["detail"]
    assert model.samples == []
    assert [record.levelno for record in caplog.records] == [logging.WARNING]


def test_error_when_timestamp_transcription_failed(
    client: TestClient, model: FakeModel, caplog: pytest.LogCaptureFixture
) -> None:
    """時刻つきの呼び出しが例外を送出したら 500 を返却し、時刻の設定を戻して次の要求を受け付ける（異常系）。"""
    # 準備
    caplog.set_level(logging.INFO)
    vocabulary = json.dumps([{"written": "突合", "reading": "とつごう"}])
    model.asr.timestamp_errors.append(RuntimeError("時刻を組めない"))

    # 実行
    failed = _post(client, make_wav(SHORT_SECONDS), vocabulary=vocabulary)
    restored = model.asr.cfg.decoding.compute_timestamps
    succeeded = _post(client, make_wav(SHORT_SECONDS), vocabulary=vocabulary)

    # 検証
    assert failed.status_code == 500
    assert failed.headers["content-type"].startswith("application/problem+json")
    assert "時刻を組めない" in failed.json()["detail"]
    assert restored is False
    assert succeeded.status_code == 200
    assert succeeded.json()["text"] == FAKE_TEXT
    assert [sentence["text"] for sentence in succeeded.json()["sentences"]] == list(FAKE_SENTENCES)
    errors = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert len(errors) == 1
    assert errors[0].exc_info is not None


def test_normal_when_mode_and_speaker_audio(client: TestClient, model: FakeModel) -> None:
    """表記と登録音声を両方の呼び出しに適用し、次の要求に残さない（正常系）。"""
    # 準備
    audio = make_wav(SHORT_SECONDS)
    speaker_audio = make_wav(SPEAKER_SECONDS)
    intended = {"mode": "intended"}

    # 実行
    responses = [
        _post(client, audio, tuning=intended, speaker_audio=speaker_audio),
        _post(client, audio, tuning=intended, speaker_audio=speaker_audio),
        _post(client, audio),
    ]

    # 検証
    assert [response.status_code for response in responses] == [200, 200, 200]
    assert [response.json()["text"] for response in responses] == [FAKE_TEXT] * 3
    assert [
        [sentence["text"] for sentence in response.json()["sentences"]] for response in responses
    ] == [list(FAKE_SENTENCES)] * 3
    # 1 回目に求めた特徴量を 2 回目も使用し、3 回目は表記と話者を指定しない
    expected = [("intended", "speaker-1"), ("intended", "speaker-1"), (None, None)]
    assert model.conditions == expected
    assert model.asr.timed_conditions == expected
    assert len(model.speaker_samples) == 1
    assert model.speaker_samples[0].ndim == 1
    assert abs(len(model.speaker_samples[0]) - MODEL_RATE * SPEAKER_SECONDS) < TOLERANCE_SAMPLES


def test_normal_when_model_lacks_features(
    plain_client: TestClient, plain_model: FakeModel, caplog: pytest.LogCaptureFixture
) -> None:
    """表記の選択とフォーカスモードを持たないモデルでは、指定を使用せずに起こして警告を残す（正常系）。"""
    # 準備
    caplog.set_level(logging.WARNING)

    # 実行
    response = _post(
        plain_client,
        make_wav(SHORT_SECONDS),
        tuning={"mode": "intended"},
        speaker_audio=make_wav(SPEAKER_SECONDS),
    )

    # 検証
    assert response.status_code == 200
    assert response.json()["text"] == FAKE_TEXT
    assert plain_model.conditions == [(None, None)]
    assert plain_model.asr.timed_conditions == [(None, None)]
    assert plain_model.speaker_samples == []
    warnings = [
        record.getMessage() for record in caplog.records if record.levelno == logging.WARNING
    ]
    assert any("mode" in line and PLAIN_MODEL_NAME in line for line in warnings)
    assert any("speaker_audio" in line and PLAIN_MODEL_NAME in line for line in warnings)


def test_normal_when_alpha_zero(client: TestClient, model: FakeModel) -> None:
    """alpha が 0 の要求は、手がかりを指定せずに起こす（正常系）。"""
    # 準備
    vocabulary = json.dumps([{"written": "突合", "reading": "とつごう"}])

    # 実行
    response = _post(
        client, make_wav(SHORT_SECONDS), vocabulary=vocabulary, tuning={"alpha": "0.0"}
    )

    # 検証
    assert response.status_code == 200
    assert response.json()["text"] == FAKE_TEXT
    assert model.vocabularies == [None]


@pytest.mark.parametrize(
    ("speaker_audio", "reason"),
    [
        pytest.param("音声ではない".encode(), "音声を読めない", id="not_audio"),
        pytest.param(make_wav(0.3), "0.5 秒以上 60.0 秒以下ではない", id="too_short"),
        pytest.param(make_wav(61), "0.5 秒以上 60.0 秒以下ではない", id="too_long"),
    ],
)
def test_error_when_speaker_audio_unusable(
    client: TestClient,
    model: FakeModel,
    caplog: pytest.LogCaptureFixture,
    speaker_audio: bytes,
    reason: str,
) -> None:
    """復号できないか、長さが範囲の外の登録音声を持つ要求を、起こさずに断る（異常系）。"""
    # 準備
    caplog.set_level(logging.WARNING)

    # 実行
    response = _post(client, make_wav(SHORT_SECONDS), speaker_audio=speaker_audio)

    # 検証
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")
    assert "speaker_audio" in response.json()["detail"]
    assert reason in response.json()["detail"]
    assert model.samples == []
    assert model.asr.timed_chunks == []
    assert model.speaker_samples == []
    assert "speaker_audio" in caplog.text


def test_error_when_server_crashed(tmp_path: Path) -> None:
    """起こしている最中にプロセスが異常終了すると、理由を記録に残して接続が切れる（異常系）。"""
    # 準備
    with run_server(tmp_path, "crash") as server:
        # 実行
        with pytest.raises((httpx.NetworkError, httpx.RemoteProtocolError)):
            httpx.post(
                f"{server.url}/transcriptions",
                files={"audio": ("audio.wav", make_wav(SHORT_SECONDS))},
                timeout=EXIT_WAIT_SEC,
            )
        return_code = server.process.wait(EXIT_WAIT_SEC)

    # 検証
    assert return_code != 0
    record = server.stderr_file.read_text(encoding="utf-8")
    # Windows の仮想環境の python.exe は本体を子プロセスで起動するため、起動したプロセスの番号とは比べない
    assert re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d サーバーを起動した（pid \d+）\n", record)
    crashed_at = record.index(CRASH_LINE)
    assert "in transcribe_chunks" in record[crashed_at:]
