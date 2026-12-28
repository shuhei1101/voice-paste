"""録音を開始する（POST /sessions）の結合テスト。

本物の app を 127.0.0.1 の空きポートに立て、httpx で叩く。マイク・システム音量・文字起こしのエンジンは偽物。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pytest

from tests.integration.helpers import (
    VOLUME_BEFORE,
    Stack,
    use_engine_without_diarize,
    wait_until,
)
from tests.support.settings import load_test_default_settings, make_settings
from voice_paste.features.correction import pick_glossary_preset
from voice_paste.main import SETTINGS_MODEL
from voice_paste.shared.settings import (
    GlossaryPresetSettings,
    Settings,
    load_settings,
    save_settings,
)

if TYPE_CHECKING:
    from collections.abc import Callable

FED_SEC = 1.0
"""完了の前にマイクへ流す秒数。"""

BROWSER_REQUEST_HEADERS = [
    pytest.param({"Origin": "http://evil.example"}, id="origin"),
    pytest.param({"Host": "evil.example"}, id="host"),
]


def test_normal(stack: Stack) -> None:
    """画面を出さない録音を始め、録音セッションの ID を返す（正常系）。"""
    # 実行
    response = stack.post("/sessions", json_body={"callback_url": stack.receiver.url})

    # 検証
    assert response.status_code == 202
    assert response.json()["session_id"] == stack.session().id
    assert stack.state() == "recording"
    assert len(stack.microphone.streams) == 1
    stack.finish_recording_tasks()
    assert stack.display.calls == ["inhibit"]


def test_normal_when_continuous(stack: Stack) -> None:
    """continuous を指定すると、完了が来るまで止めない録音を始め、録音セッションの ID を返す（正常系）。"""
    # 実行
    response = stack.post(
        "/sessions", json_body={"callback_url": stack.receiver.url, "continuous": True}
    )
    busy = stack.post("/sessions", json_body={"callback_url": stack.receiver.url})

    # 検証
    assert response.status_code == 202
    assert response.json()["session_id"] == stack.session().id
    assert stack.session().continuous is True
    assert stack.state() == "recording"
    assert len(stack.microphone.streams) == 1
    assert not stack.microphone.streams[0].closed
    assert busy.status_code == 409


def test_normal_when_glossary_preset(stack_with_settings: Callable[[Settings], Stack]) -> None:
    """glossary_preset で指定した用語集のプリセットを録音セッションに持たせて録音を始め、録音セッションの ID を返す（正常系）。"""
    # 準備（設定に用語集のプリセット「既定」と「会議」があり、設定で選んでいるのは「既定」）
    settings = make_settings(
        glossary_presets=[
            GlossaryPresetSettings(name="既定", glossaries=[]),
            GlossaryPresetSettings(name="会議", glossaries=[]),
        ],
        active_glossary_preset="既定",
    )
    stack = stack_with_settings(settings)
    save_settings(stack.paths, load_test_default_settings(), settings)

    # 実行
    response = stack.post(
        "/sessions", json_body={"callback_url": stack.receiver.url, "glossary_preset": "会議"}
    )

    # 検証（開始の後に settings.yaml を読み直しても、設定で選んでいるプリセットは「既定」のまま）
    assert response.status_code == 202
    assert response.json()["session_id"] == stack.session().id
    assert stack.state() == "recording"
    assert stack.session().glossary_preset == "会議"
    reloaded = load_settings(stack.paths, SETTINGS_MODEL)
    assert reloaded.active_glossary_preset == "既定"
    assert pick_glossary_preset(reloaded, stack.paths.settings_file.parent).name == "既定"


def test_error_when_glossary_preset_not_found(stack: Stack) -> None:
    """設定の一覧に無い用語集のプリセットを指定したら録音を始めない（異常系）。"""
    # 実行
    response = stack.post(
        "/sessions",
        json_body={"callback_url": stack.receiver.url, "glossary_preset": "無いプリセット"},
    )

    # 検証
    assert response.status_code == 400
    assert "無いプリセット" in response.json()["detail"]
    assert stack.microphone.streams == []
    assert stack.state() is None


def test_error_when_callback_not_allowed(stack: Stack) -> None:
    """許可していないコールバック先では録音を始めない（異常系）。"""
    # 実行
    response = stack.post("/sessions", json_body={"callback_url": "http://example.com/result"})

    # 検証
    assert response.status_code == 400
    assert stack.microphone.streams == []
    assert stack.state() is None


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="no_authorization"),
        pytest.param({"Authorization": "Bearer wrong-token"}, id="wrong_token"),
    ],
)
def test_error_when_token_mismatch(
    stack: Stack, caplog: pytest.LogCaptureFixture, headers: dict[str, str]
) -> None:
    """トークンが合わなければ録音を始めない（異常系）。"""
    # 準備
    caplog.set_level(logging.WARNING)

    # 実行
    response = stack.post(
        "/sessions",
        json_body={"callback_url": stack.receiver.url},
        headers=headers,
        authorized=False,
    )

    # 検証
    assert response.status_code == 401
    assert stack.microphone.streams == []
    assert "Host" in caplog.text
    assert stack.token not in caplog.text


@pytest.mark.parametrize("headers", BROWSER_REQUEST_HEADERS)
def test_error_when_browser_request(
    stack: Stack, caplog: pytest.LogCaptureFixture, headers: dict[str, str]
) -> None:
    """Origin の付いた要求と、Host が待ち受けのホストでない要求を断る（異常系）。"""
    # 準備
    caplog.set_level(logging.WARNING)

    # 実行
    response = stack.post(
        "/sessions", json_body={"callback_url": stack.receiver.url}, headers=headers
    )

    # 検証
    assert response.status_code == 403
    assert stack.microphone.streams == []
    assert "Host" in caplog.text
    assert stack.token not in caplog.text


def test_error_when_busy(stack: Stack) -> None:
    """ほかの録音・文字起こしの処理中は開始を断る（異常系）。"""
    # 準備
    stack.manager.start("hotkey")

    # 実行
    response = stack.post("/sessions", json_body={"callback_url": stack.receiver.url})

    # 検証
    assert response.status_code == 409
    assert stack.state() == "recording"
    assert stack.session().entry == "hotkey"
    assert len(stack.microphone.streams) == 1
    # 断った開始では抑止も解除も呼ばれず、処理中の録音の抑止が続いている
    stack.finish_recording_tasks()
    assert stack.display.calls == ["inhibit"]


def test_error_when_microphone_unavailable(stack: Stack, caplog: pytest.LogCaptureFixture) -> None:
    """マイクを開けなければ音量を戻して断る（異常系）。"""
    # 準備
    caplog.set_level(logging.WARNING)
    stack.microphone.open_error = OSError("マイクが見つからない")

    # 実行
    response = stack.post("/sessions", json_body={"callback_url": stack.receiver.url})

    # 検証
    assert response.status_code == 503
    stack.finish_recording_tasks()
    assert stack.volume.level == VOLUME_BEFORE
    assert stack.display.calls == ["inhibit", "release"]
    assert stack.state() is None
    stack.microphone.open_error = None
    assert (
        stack.post("/sessions", json_body={"callback_url": stack.receiver.url}).status_code == 202
    )
    assert "マイクが見つからない" in caplog.text


def test_normal_when_diarize_and_line_breaks(stack: Stack) -> None:
    """diarize・line_breaks の指定を持たせて画面を出さない録音を始め、録音セッションの ID を返す（正常系）。"""
    # 準備: 指定なしで開始した録音セッションの指定を控えてから完了させる
    omitted = stack.post("/sessions", json_body={"callback_url": stack.receiver.url})
    omitted_options = stack.session().options
    stack.microphone.feed(FED_SEC)
    assert stack.post(f"/sessions/{omitted.json()['session_id']}/complete").status_code == 202
    assert stack.wait_for_received(1)
    # 返送が届いてから録音セッションが終わるまでの間は、次の開始が断られる
    assert wait_until(lambda: stack.state() is None)
    body: dict[str, object] = {
        "callback_url": stack.receiver.url,
        "diarize": True,
        "line_breaks": True,
    }

    # 実行
    response = stack.post("/sessions", json_body=body)

    # 検証: 指定なしの録音セッションは指定なし（None。両方とも偽）で持つ
    assert omitted.status_code == 202
    assert omitted_options is None
    assert response.status_code == 202
    assert response.json()["session_id"] == stack.session().id
    assert stack.state() == "recording"
    options = stack.session().options
    assert options is not None
    assert (options.diarize, options.line_breaks) == (True, True)


def test_error_when_option_not_supported(stack: Stack, monkeypatch: pytest.MonkeyPatch) -> None:
    """今のエンジンが対応していないオプションを指定した開始を、録音を始めずに断る（異常系）。"""
    # 準備: 設定のエンジンを、話者分離に対応せず改行に対応するものにする
    use_engine_without_diarize(monkeypatch)
    body: dict[str, object] = {
        "callback_url": stack.receiver.url,
        "diarize": True,
        "line_breaks": True,
    }

    # 実行: 通常の開始と、連続録音の開始
    normal = stack.post("/sessions", json_body=body)
    continuous = stack.post("/sessions", json_body={**body, "continuous": True})

    # 検証
    assert [normal.status_code, continuous.status_code] == [422, 422]
    assert normal.headers["content-type"].startswith("application/problem+json")
    assert continuous.headers["content-type"].startswith("application/problem+json")
    assert "diarize" in normal.json()["detail"]
    assert "line_breaks" not in normal.json()["detail"]
    assert "diarize" in continuous.json()["detail"]
    assert "line_breaks" not in continuous.json()["detail"]
    assert stack.state() is None
    assert stack.microphone.streams == []
    stack.finish_recording_tasks()
    assert stack.display.calls == []

    # 実行: line_breaks だけを指定して開始し直す
    retried = stack.post(
        "/sessions", json_body={"callback_url": stack.receiver.url, "line_breaks": True}
    )

    # 検証
    assert retried.status_code == 202
