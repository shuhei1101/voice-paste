"""project-index の MCP を HTTP で呼ぶ、反映作業の 3 本のスクリプトが共有する処理。"""

import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True

SETTINGS = Path.home() / ".config/project-index/settings.yaml"
DEFAULT_PORT = 8786
SOURCE_ID = "voice-input"
SOURCE_CONFIG = Path("/home/shuhei2441/repo/voice-paste/.claude/worktrees/develop/project-index.yaml")
SCOPE_CWD = "/home/shuhei2441/repo/voice-paste"
# 一時的な通信エラーの再試行（応答は数秒で返るため、3 回・2 秒間隔で足りる）
RETRY_COUNT = 3
RETRY_INTERVAL_SEC = 2
TIMEOUT_SEC = 30


def base_url() -> str:
    """端末の設定の最上位の port（無ければ既定）から project-index の URL を組み立てる。"""
    port = DEFAULT_PORT
    if SETTINGS.exists():
        match = re.search(r"^port:\s*(\d+)\s*$", SETTINGS.read_text(encoding="utf-8"), re.MULTILINE)
        if match:
            port = int(match.group(1))
    return f"http://127.0.0.1:{port}"


def _post(url: str, body: dict, session_id: str | None) -> tuple[dict | None, str | None]:
    headers = {"content-type": "application/json", "accept": "application/json, text/event-stream"}
    if session_id:
        headers["mcp-session-id"] = session_id
    request = urllib.request.Request(url, json.dumps(body).encode(), headers)
    with urllib.request.urlopen(request, timeout=TIMEOUT_SEC) as response:
        text = response.read().decode()
        new_session = response.headers.get("mcp-session-id")
    # SSE で返ったときは data の行を取り出す
    for line in text.splitlines():
        if line.startswith("data:"):
            text = line[len("data:"):]
    return (json.loads(text) if text.strip() else None), new_session


def call_tool(path: str, name: str, arguments: dict) -> dict:
    """MCP のツールを 1 回呼び、structuredContent を返す。通信エラーは上限つきで再試行する。"""
    url = base_url() + path
    last_error: Exception | None = None
    for attempt in range(RETRY_COUNT):
        try:
            init = {
                "jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "reflection-work", "version": "1"}},
            }
            _, session_id = _post(url, init, None)
            _post(url, {"jsonrpc": "2.0", "method": "notifications/initialized"}, session_id)
            result, _ = _post(url, {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": name, "arguments": arguments}}, session_id)
            break
        except urllib.error.HTTPError as error:
            # 5xx だけを一時的なエラーとして再試行する
            if error.code < 500:
                raise
            last_error = error
        except (urllib.error.URLError, TimeoutError) as error:
            last_error = error
        if attempt + 1 < RETRY_COUNT:
            time.sleep(RETRY_INTERVAL_SEC)
    else:
        raise RuntimeError(f"{url} の {name} が {RETRY_COUNT} 回失敗しました: {last_error}")
    payload = (result or {}).get("result") or {}
    if payload.get("isError"):
        raise RuntimeError(f"{name} がエラーを返しました: {json.dumps(payload, ensure_ascii=False)}")
    return payload.get("structuredContent") or {}


def served_pr_tasks_count() -> int:
    """配信元 voice-input が配信しているタスク一覧（種類 pr_tasks）の文書の数を返す。"""
    result = call_tool("/mcp", "search_docs", {
        "source": SOURCE_ID,
        "cwd": SCOPE_CWD,
        "filter": {"field": "kind", "op": "eq", "values": ["pr_tasks"]},
        "view": "count",
        "format": "json",
    })
    return int(result.get("total_count", 0))
