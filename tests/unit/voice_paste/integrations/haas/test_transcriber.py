"""integrations/haas/transcriber.py（HaasTranscriber.transcribe）の単体テスト。

送信先は httpx.MockTransport に差し替える。
"""

from __future__ import annotations

import json
import logging
import re
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import httpx
import pytest

from tests.support.audio import write_silent_wav
from tests.support.timeouts import make_limit
from voice_paste.shared.errors import EngineError

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from voice_paste.integrations.haas.settings import HaasSettings
    from voice_paste.shared.settings import HintVocabularyWord
    from voice_paste.shared.types import Transcript

PORT = 47824
RESPONSE_KEY = "test.timeouts.response_sec"
TRANSCRIPTIONS_URL = f"http://127.0.0.1:{PORT}/transcriptions"
WAV_BYTES = b"RIFF0000WAVEfmt "


def _form_fields(request: httpx.Request) -> dict[str, bytes]:
    """multipart の本文を（欄の名前 → 値）に分ける。"""
    boundary = request.headers["content-type"].split("boundary=")[1].encode()
    fields: dict[str, bytes] = {}
    for part in request.content.split(b"--" + boundary):
        head, separator, body = part.partition(b"\r\n\r\n")
        name = re.search(rb'name="([^"]+)"', head)
        if separator and name is not None:
            fields[name.group(1).decode()] = body.removesuffix(b"\r\n")
    return fields


def _haas_settings(**overrides: object) -> HaasSettings:
    """既定値の Haas の設定に、渡した項目を重ねて返す。"""
    from voice_paste.integrations.haas.settings import HaasSettings

    values: dict[str, object] = {
        "distribution": "",
        "port": PORT,
        "model": "third-intelligence/Haas-ja-v1.5",
        "dtype": "auto",
        "device": "cuda",
        "mode": "verbatim",
        "focus_audio": "",
        "short_audio_limit_sec": 30.0,
        "batch_size": 64,
        "alpha": 2.0,
        "guard": True,
        "chunk_sec": 30.0,
        "search_sec": 2.0,
        "window_sec": 0.1,
        "separator": "",
    }
    return HaasSettings.model_validate(values | overrides)


def _transcribe(
    tmp_path: Path,
    handler: Callable[[httpx.Request], httpx.Response],
    vocabulary: list[HintVocabularyWord] | None = None,
    settings: HaasSettings | None = None,
    *,
    allow_focus: bool = False,
    ensure_server: Callable[[], object] | None = None,
    get_settings: Callable[[], HaasSettings] | None = None,
) -> Transcript:
    """録音のファイルを作り、差し替えた送信先で transcribe を呼ぶ。"""
    from voice_paste.integrations.haas.transcriber import HaasTranscriber

    haas_settings = settings or _haas_settings()

    audio_path = tmp_path / "recording.wav"
    audio_path.write_bytes(WAV_BYTES)
    transcriber = HaasTranscriber(
        port=PORT,
        get_vocabulary=lambda: vocabulary or [],
        get_settings=get_settings or (lambda: haas_settings),
        ensure_server=ensure_server or MagicMock(),
        connect_timeout=make_limit(10.0),
        response_timeout=make_limit(200.0, RESPONSE_KEY),
        transport=httpx.MockTransport(handler),
    )
    return transcriber.transcribe(audio_path, allow_focus=allow_focus)


def test_transcribe(tmp_path: Path) -> None:
    """録音と語を送信して起こした文字を返す（正常系）。"""
    from voice_paste.shared.settings import HintVocabularyWord
    from voice_paste.shared.types import Transcript, TranscriptLine

    # 準備
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """要求を覚えて、起こした文字を返す。"""
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "text": " 今日は晴れ。帰ろう。 ",
                "sentences": [
                    {"text": "今日は晴れ。", "start_sec": 0.4},
                    {"text": "帰ろう。", "start_sec": 2.1},
                ],
            },
        )

    # 実行
    result = _transcribe(
        tmp_path,
        handler,
        [HintVocabularyWord("突合", "とつごう"), HintVocabularyWord("voice-paste", None)],
    )

    # 検証
    assert result == Transcript(
        text="今日は晴れ。帰ろう。",
        lines=[
            TranscriptLine(text="今日は晴れ。", start_sec=0.4),
            TranscriptLine(text="帰ろう。", start_sec=2.1),
        ],
    )
    assert str(requests[0].url) == TRANSCRIPTIONS_URL
    fields = _form_fields(requests[0])
    assert fields["audio"] == WAV_BYTES
    assert json.loads(fields["vocabulary"]) == [
        {"written": "突合", "reading": "とつごう"},
        {"written": "voice-paste", "reading": None},
    ]


def test_transcribe_when_no_vocabulary(tmp_path: Path) -> None:
    """語が無ければ vocabulary を送信しない（正常系）。"""
    # 準備
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """要求を覚えて、起こした文字を返す。"""
        requests.append(request)
        return httpx.Response(
            200, json={"text": "文字", "sentences": [{"text": "文字", "start_sec": 0.0}]}
        )

    # 実行
    _transcribe(tmp_path, handler)

    # 検証
    assert "vocabulary" not in _form_fields(requests[0])


def test_transcribe_when_empty_text(tmp_path: Path) -> None:
    """起こした文字が空なら空の並び（正常系）。"""
    from voice_paste.shared.types import Transcript

    # 実行
    result = _transcribe(
        tmp_path, lambda _request: httpx.Response(200, json={"text": "", "sentences": []})
    )

    # 検証
    assert result == Transcript(text="", lines=[])


def test_transcribe_when_server_error(tmp_path: Path) -> None:
    """サーバーが失敗を返したら EngineError を送出する（異常系）。"""
    # 準備
    handler = MagicMock(return_value=httpx.Response(500, json={"detail": "GPU のメモリが足りない"}))
    ensure_server = MagicMock()

    # 実行・検証
    with pytest.raises(EngineError) as exc_info:
        _transcribe(tmp_path, handler, ensure_server=ensure_server)
    assert "500" in str(exc_info.value)
    assert "GPU のメモリが足りない" in str(exc_info.value)
    handler.assert_called_once()
    ensure_server.assert_not_called()


def test_transcribe_when_invalid_body(tmp_path: Path) -> None:
    """応答の構造が違えば EngineError を送出する（異常系）。"""
    # 準備（起動の前から動いていた更新前のサーバーは sentences を返却しない）
    response = httpx.Response(200, json={"text": "今日は晴れ。"})

    # 実行・検証
    with pytest.raises(EngineError) as exc_info:
        _transcribe(tmp_path, lambda _request: response)
    assert "sentences" in str(exc_info.value)


def test_transcribe_when_unreachable(tmp_path: Path) -> None:
    """再送も届かなければ失敗にする（異常系）。"""
    # 準備
    handler = MagicMock(side_effect=httpx.ConnectError("refused"))
    ensure_server = MagicMock()

    # 実行・検証
    with pytest.raises(EngineError, match="ConnectError"):
        _transcribe(tmp_path, handler, ensure_server=ensure_server)
    assert handler.call_count == 2
    ensure_server.assert_called_once_with()


def test_transcribe_when_timeout(tmp_path: Path) -> None:
    """応答がタイムアウトすれば EngineError を送出する（異常系）。"""
    # 準備
    handler = MagicMock(side_effect=httpx.ReadTimeout("timeout"))
    ensure_server = MagicMock()

    # 実行・検証
    with pytest.raises(EngineError, match="200 秒") as exc_info:
        _transcribe(tmp_path, handler, ensure_server=ensure_server)
    assert RESPONSE_KEY in str(exc_info.value)
    handler.assert_called_once()
    ensure_server.assert_not_called()


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(httpx.RemoteProtocolError("disconnected"), id="remote_protocol_error"),
        pytest.param(httpx.ReadError("reset"), id="read_error"),
        pytest.param(httpx.ConnectError("refused"), id="connect_error"),
        pytest.param(httpx.ConnectTimeout("timeout"), id="connect_timeout"),
    ],
)
def test_transcribe_when_server_dies(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, error: httpx.TransportError
) -> None:
    """サーバーへ届かなければ、サーバーを確認して同じ録音を再送する（正常系）。"""
    from voice_paste.shared.settings import HintVocabularyWord

    # 準備（サーバーの確認の間に、設定の手がかりの強さが変わる）
    requests: list[httpx.Request] = []
    outcomes: Iterator[httpx.TransportError | httpx.Response] = iter(
        [
            error,
            httpx.Response(
                200, json={"text": "文字", "sentences": [{"text": "文字", "start_sec": 0.0}]}
            ),
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        """要求を覚えて、1 回目は例外、2 回目は起こした文字にする。"""
        requests.append(request)
        outcome = next(outcomes)
        if isinstance(outcome, httpx.TransportError):
            raise outcome
        return outcome

    focus_audio = write_silent_wav(tmp_path / "me.wav", 1.0)
    current = {"settings": _haas_settings(alpha=2.0, focus_audio=str(focus_audio))}
    changed = _haas_settings(alpha=5.0, focus_audio=str(focus_audio))
    ensure_server = MagicMock(side_effect=lambda: current.update(settings=changed))

    # 実行
    with caplog.at_level(logging.WARNING):
        result = _transcribe(
            tmp_path,
            handler,
            [HintVocabularyWord("突合", "とつごう")],
            allow_focus=True,
            ensure_server=ensure_server,
            get_settings=lambda: current["settings"],
        )

    # 検証
    assert result.text == "文字"
    ensure_server.assert_called_once_with()
    first, second = requests
    assert _form_fields(first) == _form_fields(second)
    assert _form_fields(second)["alpha"] == b"2.0"
    assert _form_fields(second)["audio"] == WAV_BYTES
    assert _form_fields(second)["speaker_audio"] == focus_audio.read_bytes()
    assert "vocabulary" in _form_fields(second)
    assert [record.levelname for record in caplog.records] == ["WARNING"]
    assert type(error).__name__ in caplog.text


def test_transcribe_when_restart_failed(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """サーバーを再起動できなければ再送しない（異常系）。"""
    # 準備
    handler = MagicMock(side_effect=httpx.ConnectError("refused"))
    restart_error = EngineError("60 秒以内に応答しない")
    ensure_server = MagicMock(side_effect=restart_error)

    # 実行・検証
    with pytest.raises(EngineError) as exc_info:
        _transcribe(tmp_path, handler, ensure_server=ensure_server)
    assert exc_info.value is restart_error
    handler.assert_called_once()
    assert [record.levelname for record in caplog.records] == ["WARNING", "ERROR"]


def test_transcribe_when_tuning(tmp_path: Path) -> None:
    """調整の値を送信する（正常系）。"""
    # 準備
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """要求を覚えて、起こした文字を返す。"""
        requests.append(request)
        return httpx.Response(
            200, json={"text": "文字", "sentences": [{"text": "文字", "start_sec": 0.0}]}
        )

    settings = _haas_settings(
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

    # 実行
    _transcribe(tmp_path, handler, settings=settings)

    # 検証
    fields = _form_fields(requests[0])
    assert {name: value for name, value in fields.items() if name != "audio"} == {
        "short_audio_limit_sec": b"20.0",
        "batch_size": b"8",
        "alpha": b"3.0",
        "guard": b"false",
        "chunk_sec": b"15.0",
        "search_sec": b"1.0",
        "window_sec": b"0.05",
        "separator": "。".encode(),
        "mode": b"intended",
    }


def test_transcribe_when_focus_audio(tmp_path: Path) -> None:
    """登録音声を送信する（正常系）。"""
    # 準備
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """要求を覚えて、起こした文字を返却する。"""
        requests.append(request)
        return httpx.Response(
            200, json={"text": "文字", "sentences": [{"text": "文字", "start_sec": 0.0}]}
        )

    focus_audio = write_silent_wav(tmp_path / "me.wav", 1.0)
    settings = _haas_settings(focus_audio=str(focus_audio))

    # 実行
    _transcribe(tmp_path, handler, settings=settings, allow_focus=True)

    # 検証
    assert _form_fields(requests[0])["speaker_audio"] == focus_audio.read_bytes()


def test_transcribe_when_focus_not_allowed(tmp_path: Path) -> None:
    """適用しない録音では登録音声を送信しない（正常系）。"""
    # 準備
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """要求を覚えて、起こした文字を返却する。"""
        requests.append(request)
        return httpx.Response(
            200, json={"text": "文字", "sentences": [{"text": "文字", "start_sec": 0.0}]}
        )

    focus_audio = write_silent_wav(tmp_path / "me.wav", 1.0)
    settings = _haas_settings(focus_audio=str(focus_audio))

    # 実行
    result = _transcribe(tmp_path, handler, settings=settings)

    # 検証
    assert "speaker_audio" not in _form_fields(requests[0])
    assert result.text == "文字"


def test_transcribe_when_focus_audio_unreadable(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """登録音声を読み込めなければ警告して送信しない（正常系）。"""
    # 準備
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """要求を覚えて、起こした文字を返却する。"""
        requests.append(request)
        return httpx.Response(
            200, json={"text": "文字", "sentences": [{"text": "文字", "start_sec": 0.0}]}
        )

    caplog.set_level(logging.WARNING)
    settings = _haas_settings(focus_audio=str(tmp_path / "missing.wav"))

    # 実行
    result = _transcribe(tmp_path, handler, settings=settings, allow_focus=True)

    # 検証
    assert "speaker_audio" not in _form_fields(requests[0])
    assert result.text == "文字"
    assert [record.levelname for record in caplog.records] == ["WARNING"]
    assert "登録音声" in caplog.text
