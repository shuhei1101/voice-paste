"""用語集のツールを持つ MCP サーバーの組み立て。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from mcp.server.mcpserver import MCPServer

from voice_paste.features.correction import register_glossary_tools
from voice_paste.shared.prompts import load_mcp_prompt

if TYPE_CHECKING:
    from voice_paste.features.correction import GlossaryToolDeps

MCP_SERVER_NAME: str = "voice-paste"
"""MCP サーバーの名前。説明文のプロンプトファイルの ID（`mcp/{名前}`）にも使用する。"""


def build_mcp_server(glossary_tools: GlossaryToolDeps) -> MCPServer:
    """instructions とツールを持つ MCP サーバーを作る。説明文を読み込めなければ PromptError を送出する。"""
    # 1. 説明文を読み込む
    prompt = load_mcp_prompt(f"mcp/{MCP_SERVER_NAME}")

    # 2. サーバーを作る。通知を待つ接続は API サーバーの停止を遅らせるため提供せず、ログの設定はアプリに任せる
    server = MCPServer(
        MCP_SERVER_NAME, instructions=prompt.instructions, subscriptions=False, log_level=None
    )

    # 3. ツールを登録する
    register_glossary_tools(server, glossary_tools, prompt)
    return server
