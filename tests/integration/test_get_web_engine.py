"""エンジンの情報を返す（GET /web/engine）の結合テスト。

本物の app を 127.0.0.1 の空きポートに立て、httpx で叩く。ゲートウェイを通した構成（Host は localhost:{ポート}・トークン無し）で呼ぶ。
設定は一式に差した Settings から読み、OpenAI API・Haas のサーバーの送信先はテストが 127.0.0.1 に立てる受信先にする。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pytest

from tests.integration.helpers import LOOPBACK, CallbackReceiver, use_engine_without_diarize
from tests.support.settings import make_settings

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from tests.integration.helpers import Stack
    from voice_paste.shared.settings import Settings


@pytest.fixture
def engine_server() -> Iterator[CallbackReceiver]:
    """OpenAI API・Haas のサーバーの代わりに、届いた要求を覚える受信先を立てる。"""
    server = CallbackReceiver()
    server.start()
    yield server
    server.stop()


def _engine_settings(engine: str, server: CallbackReceiver) -> Settings:
    """設定のエンジンを engine にし、OpenAI API・Haas のサーバーの送信先を受信先にした設定を返す。"""
    return make_settings(
        transcription={
            "engine": engine,
            "openai": {"base_url": f"http://{LOOPBACK}:{server.port}/v1"},
            "haas": {"port": server.port},
        }
    )


@pytest.mark.parametrize(
    ("engine", "model"),
    [
        pytest.param("local_whisper", "large-v3", id="local_whisper"),
        pytest.param("openai", "gpt-transcribe", id="openai"),
        pytest.param("haas", "third-intelligence/Haas-ja-v1.0", id="haas"),
    ],
)
def test_normal(
    web_stack: Callable[..., Stack], engine_server: CallbackReceiver, engine: str, model: str
) -> None:
    """設定のエンジンの名前・モデルの名前と、エンジンの登録の対応の可否を返す（正常系）。"""
    # 準備
    stack = web_stack(worker=False, settings=_engine_settings(engine, engine_server))

    # 実行
    response = stack.get_engine()

    # 検証: 3 つのエンジンで同じ項目を返し、OpenAI API・Haas のサーバーへ要求を送信しない
    assert response.status_code == 200
    assert response.json() == {
        "engine": engine,
        "model": model,
        "supports_diarize": True,
        "supports_line_breaks": True,
    }
    assert engine_server.received == []


def test_normal_when_diarization_not_supported(
    web_stack: Callable[..., Stack], monkeypatch: pytest.MonkeyPatch
) -> None:
    """エンジンの登録の対応の可否をそのまま返す（正常系）。"""
    # 準備: 設定のエンジン（ローカルの Whisper）を、話者分離に対応せず改行に対応するものに差し替える
    use_engine_without_diarize(monkeypatch)
    stack = web_stack(worker=False)

    # 実行
    response = stack.get_engine()

    # 検証
    assert response.status_code == 200
    assert response.json()["supports_diarize"] is False
    assert response.json()["supports_line_breaks"] is True


def test_error_when_origin_not_allowed(
    web_stack: Callable[..., Stack], caplog: pytest.LogCaptureFixture
) -> None:
    """許す Origin に無い Origin が付いた要求を断る（異常系）。"""
    # 準備
    caplog.set_level(logging.WARNING)
    stack = web_stack(worker=False)

    # 実行
    response = stack.get_engine(origin="http://evil.example")

    # 検証: エンジンの名前を含めず、断った理由と要求元をログに書く
    assert response.status_code == 403
    assert response.headers["content-type"].startswith("application/problem+json")
    assert "local_whisper" not in response.text
    assert f"localhost:{stack.port}" in caplog.text
    assert "http://evil.example" in caplog.text


def test_error_when_running_on_linux(linux_stack: Stack) -> None:
    """常駐サービスが Linux で動いているときは、Origin によらず 404 を返す（異常系）。"""
    # 実行
    response = linux_stack.get_engine()

    # 検証
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
