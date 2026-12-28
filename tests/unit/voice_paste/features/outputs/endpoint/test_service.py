"""features/outputs/endpoint/service.py（deliver_to_endpoint・inject_endpoint）の単体テスト。

POST（post）とタイムアウトを返す関数（get_timeout）は Mock にして、送信する内容・ヘッダー・回数を確かめる。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import pytest

from tests.support.timeouts import make_limit
from tests.unit.voice_paste.features.outputs.helpers import make_output_deps
from voice_paste.shared.errors import DeliveryError
from voice_paste.shared.types import TranscriptionOutcome

if TYPE_CHECKING:
    from collections.abc import Callable

    from tests.unit.voice_paste.settings_helpers import MakeSettings
    from voice_paste.features.outputs.endpoint.settings import EndpointPreset
    from voice_paste.integrations.http.types import PostResult
    from voice_paste.shared.timeouts import TimeoutLimit

URL = "http://127.0.0.1:9000/hook"
TIMEOUT_SEC = 60.0
ENDPOINT_TIMEOUT_KEY = "preset_options.endpoint.timeout_sec"
AUTHORIZATION = "Bearer test-token"
PAYLOAD = {
    "session_id": "session-1",
    "result": "transcribed",
    "text": "てすと",
    "error": None,
}


def _outcome() -> TranscriptionOutcome:
    """届ける結果（起こした文字「てすと」）を作る。"""
    return TranscriptionOutcome(
        session_id="session-1", result="transcribed", text="てすと", error=None
    )


def _preset(*, authorization: str = "") -> EndpointPreset:
    """URL が http://127.0.0.1:9000/hook のエンドポイントへ送信のプリセットを作る。"""
    from voice_paste.features.outputs.endpoint.settings import EndpointPreset

    return EndpointPreset(title="受信先", url=URL, authorization=authorization)


def _result(status: int) -> PostResult:
    """送信先の応答（ステータスだけ）を作る。"""
    from voice_paste.integrations.http.types import PostResult

    return PostResult(status=status, retry_after_sec=None)


def test_deliver_to_endpoint() -> None:
    """送信する内容を 1 回送信する（正常系）。"""
    from voice_paste.features.outputs.endpoint.service import deliver_to_endpoint

    # 準備
    post = MagicMock(return_value=_result(200))
    get_timeout = MagicMock(return_value=make_limit(TIMEOUT_SEC))

    # 実行
    deliver_to_endpoint(_outcome(), _preset(), post=post, get_timeout=get_timeout)

    # 検証
    post.assert_called_once_with(URL, PAYLOAD, make_limit(TIMEOUT_SEC), {})


def test_deliver_to_endpoint_when_authorization(caplog: pytest.LogCaptureFixture) -> None:
    """Authorization を付けて送信し、ログに書かない（正常系）。"""
    from voice_paste.features.outputs.endpoint.service import deliver_to_endpoint

    # 準備
    caplog.set_level(logging.DEBUG)
    post = MagicMock(return_value=_result(204))
    get_timeout = MagicMock(return_value=make_limit(TIMEOUT_SEC))

    # 実行
    deliver_to_endpoint(
        _outcome(),
        _preset(authorization=AUTHORIZATION),
        post=post,
        get_timeout=get_timeout,
    )

    # 検証
    post.assert_called_once_with(
        URL, PAYLOAD, make_limit(TIMEOUT_SEC), {"Authorization": AUTHORIZATION}
    )
    assert "test-token" not in caplog.text


def test_deliver_to_endpoint_when_error_status() -> None:
    """2xx 以外は再送せず DeliveryError（異常系）。"""
    from voice_paste.features.outputs.endpoint.service import deliver_to_endpoint

    # 準備
    post = MagicMock(return_value=_result(500))
    get_timeout = MagicMock(return_value=make_limit(TIMEOUT_SEC))

    # 実行・検証
    with pytest.raises(DeliveryError):
        deliver_to_endpoint(_outcome(), _preset(), post=post, get_timeout=get_timeout)
    assert post.call_count == 1


def test_deliver_to_endpoint_when_unreachable() -> None:
    """届かなければ再送せず DeliveryError（異常系）。"""
    from voice_paste.features.outputs.endpoint.service import deliver_to_endpoint

    # 準備
    post = MagicMock(side_effect=DeliveryError("接続できない"))
    get_timeout = MagicMock(return_value=make_limit(TIMEOUT_SEC))

    # 実行・検証
    with pytest.raises(DeliveryError):
        deliver_to_endpoint(_outcome(), _preset(), post=post, get_timeout=get_timeout)
    assert post.call_count == 1


# === inject_endpoint ===


def test_inject_endpoint(make_settings: MakeSettings) -> None:
    """post と、タイムアウトを呼ぶたびに設定から読み込む関数を引き渡す（正常系）。"""
    from voice_paste.features.outputs.endpoint.service import inject_endpoint

    # 準備
    get_settings = MagicMock(
        return_value=make_settings({"preset_options": {"endpoint": {"timeout_sec": 2.0}}})
    )
    deps = make_output_deps(get_settings=get_settings)

    # 実行: 取り出した後に設定を差し替え、前後でタイムアウトを取得する
    injected = inject_endpoint(deps)
    limit_before = cast("Callable[[], TimeoutLimit]", injected["get_timeout"])()
    get_settings.return_value = make_settings(
        {"preset_options": {"endpoint": {"timeout_sec": 5.0}}}
    )
    limit_after = cast("Callable[[], TimeoutLimit]", injected["get_timeout"])()

    # 検証
    assert set(injected) == {"post", "get_timeout"}
    assert injected["post"] is deps.post
    assert limit_before == make_limit(2.0, ENDPOINT_TIMEOUT_KEY)
    assert limit_after == make_limit(5.0, ENDPOINT_TIMEOUT_KEY)
