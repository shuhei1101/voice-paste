"""initialize の後に GET /mcp の SSE を開いて切れるまで待つ。使い方: sse_hold.py {ポート} {トークンのファイル}"""

import http.client
import json
import sys
import time

port, token = int(sys.argv[1]), json.load(open(sys.argv[2], encoding="utf-8"))["token"]
headers = {
    "Authorization": f"Bearer {token}",
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}
body = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "poc", "version": "0"},
    },
}
first = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
first.request("POST", "/mcp", json.dumps(body), headers)
response = first.getresponse()
response.read()
headers["Mcp-Session-Id"] = response.getheader("mcp-session-id") or ""
headers["MCP-Protocol-Version"] = "2025-06-18"
stream = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
stream.request("GET", "/mcp", headers=headers)
opened = stream.getresponse()
print("SSE", opened.status, opened.getheader("content-type"), flush=True)
begin = time.monotonic()
try:
    opened.read()
except Exception as error:
    print("切断の例外", type(error).__name__)
print("SSE が閉じるまで", round(time.monotonic() - begin, 2), "秒")
