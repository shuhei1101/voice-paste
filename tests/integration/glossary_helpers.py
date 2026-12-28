"""用語集の MCP のツールの結合テストの組み立て。

一時フォルダの設定・用語集・履歴で本物の app を 127.0.0.1 の空きポートに立て、公式の MCP Python SDK の Streamable HTTP のクライアントでツールを呼ぶ。
録音セッションの API は使用しないため、SessionManager は Mock にする。
"""

from __future__ import annotations

import asyncio
import dataclasses
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import httpx2
from mcp.client.client import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent

from tests.support.inprocess import free_port
from tests.support.timeouts import make_limit
from tests.unit.voice_paste.features.correction.helpers import make_env
from voice_paste.features.correction import (
    apply_glossary,
    list_preset_glossaries,
    load_glossary,
    pick_glossary_preset,
    resolve_glossaries,
)
from voice_paste.features.history import read_recent_texts
from voice_paste.features.session import SessionApiDeps
from voice_paste.server.app import build_fastapi
from voice_paste.server.runner import ApiServerRunner
from voice_paste.server.token import create_token
from voice_paste.server.web_page import WebPageSettings
from voice_paste.shared.constants import AppPaths, resolve_app_paths

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from pydantic import JsonValue

    from tests.support.json_values import JsonInput
    from tests.unit.voice_paste.features.correction.helpers import GlossaryEnv, Row

LOOPBACK = "127.0.0.1"
START_TIMEOUT_SEC = 10.0
"""待ち受けの開始を待つ上限。"""

CALL_TIMEOUT_SEC = 30.0
"""ツールの応答を待つ上限。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class ToolReply:
    """ツールの結果。"""

    is_error: bool
    text: str
    structured: dict[str, JsonValue] | None
    """structuredContent。付いていなければ None。"""

    @property
    def data(self) -> dict[str, JsonValue]:
        """json で返却された結果。失敗か、structuredContent が無ければ AssertionError。"""
        assert not self.is_error, self.text
        assert self.structured is not None, self.text
        return self.structured


@dataclass
class GlossaryStack:
    """立てた app と、一時フォルダの用語集・設定・履歴。"""

    env: GlossaryEnv
    paths: AppPaths
    token: str
    port: int
    runner: ApiServerRunner

    @property
    def url(self) -> str:
        """MCP サーバーの URL。"""
        return f"http://{LOOPBACK}:{self.port}/mcp"

    def call(self, tool: str, arguments: Mapping[str, JsonInput] | None = None) -> ToolReply:
        """今回の起動のトークンで接続し、ツールを 1 回呼ぶ。"""
        return asyncio.run(self._call(tool, dict(arguments or {})))

    async def _call(self, tool: str, arguments: dict[str, JsonInput]) -> ToolReply:
        """接続してツールを呼び、結果をまとめる。"""
        headers = {"Authorization": f"Bearer {self.token}"}
        async with (
            httpx2.AsyncClient(headers=headers, timeout=CALL_TIMEOUT_SEC) as http,
            Client(streamable_http_client(self.url, http_client=http)) as client,
        ):
            result = await client.call_tool(tool, arguments)
        content = result.content[0]
        assert isinstance(content, TextContent)
        return ToolReply(
            is_error=result.is_error is True,
            text=content.text,
            structured=cast("dict[str, JsonValue] | None", result.structured_content),
        )

    def check(self, glossary: str, changes: Sequence[JsonInput]) -> ToolReply:
        """影響の確認を json で呼ぶ。"""
        return self.call(
            "check_glossary_changes", {"glossary": glossary, "changes": changes, "format": "json"}
        )

    def check_id(self, glossary: str, changes: Sequence[JsonInput]) -> str:
        """影響を確認し、確認の ID を返す。"""
        return str(self.check(glossary, changes).data["check_id"])

    def apply(self, check_id: str, *, user_confirmed: bool = True) -> ToolReply:
        """確認した変更の書き込みを json で呼ぶ。"""
        return self.call(
            "apply_glossary_changes",
            {"check_id": check_id, "user_confirmed": user_confirmed, "format": "json"},
        )

    def add_history(self, timestamp: str, text: str) -> None:
        """起こした文字の履歴を 1 件書く。timestamp は録音の日時（YYYYMMDDhhmmss）。"""
        path = self.paths.history_dir / timestamp[:8] / f"{timestamp}_session.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def add_histories(self, day: str, count: int, text: str) -> None:
        """同じ文字の履歴を、day（YYYYMMDD）の 0 時から 1 秒おきに count 件書く。"""
        for index in range(count):
            clock = f"{index // 3600:02}{index // 60 % 60:02}{index % 60:02}"
            self.add_history(f"{day}{clock}", text)

    def correct(self, text: str) -> str:
        """常駐アプリの補正と同じ順に、選んでいるプリセットの用語集を読み直して文字を補正する。"""
        settings = self.env.settings
        directory = self.env.deps.settings_dir
        preset = pick_glossary_preset(settings, directory)
        glossaries = list_preset_glossaries(preset, resolve_glossaries(settings, directory))
        return apply_glossary(
            text, [entry for item in glossaries for entry in load_glossary(item.path)]
        )


def build_glossary_stack(
    tmp_path: Path,
    glossaries: Mapping[str, Sequence[Row] | None],
    presets: Mapping[str, Sequence[str]] | None = None,
) -> GlossaryStack:
    """用語集とプリセットを書き、本物の app を立てる。行が None の用語集は見出しの列が無い CSV、presets を省くと「既定」が全てを使用する。"""
    directory = tmp_path / "glossaries"
    directory.mkdir()
    env = make_env(directory, glossaries, presets=presets)
    paths = resolve_app_paths(tmp_path / "data")
    # 履歴は、本物の読み込みで一時フォルダから読む
    env.deps = dataclasses.replace(env.deps, read_history=partial(read_recent_texts, paths=paths))
    token = create_token()
    port = free_port()
    session_api = SessionApiDeps(
        session_manager=MagicMock(),
        is_callback_allowed=MagicMock(return_value=False),
        glossary_preset_exists=MagicMock(return_value=False),
        check_options=MagicMock(),
    )
    app = build_fastapi(
        session_api,
        token,
        port,
        glossary_tools=env.deps,
        web_api=None,
        allowed_web_origins=[],
        web_page_settings=WebPageSettings(request_timeout_sec=30.0, upload_timeout_sec=90.0),
    )
    runner = ApiServerRunner(app, port, stop_grace_sec=3, stop_timeout=make_limit(5.0))
    assert runner.start(make_limit(START_TIMEOUT_SEC))
    return GlossaryStack(
        env=env, paths=paths, token=token.get_secret_value(), port=port, runner=runner
    )
