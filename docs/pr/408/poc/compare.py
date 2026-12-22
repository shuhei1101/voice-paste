"""成功条件 4 の要求の応答を JSON で出力する。使い方: compare.py {ポート} {トークンのファイル}"""

import http.client
import json
import sys

port, token = int(sys.argv[1]), json.load(open(sys.argv[2], encoding="utf-8"))["token"]
AUTH = {"Authorization": f"Bearer {token}"}
CASES = [
    ("POST", "/sessions/none/stop", AUTH),
    ("GET", "/sessions", AUTH),
    ("GET", "/no-such-path", AUTH),
    ("POST", "/sessions", {}),
    ("GET", "/web", {}),
    ("GET", "/web/", {}),
    ("GET", "/web/assets/index-Bpw6es1U.js", {}),
    ("GET", "/web/no-such-path", {}),
    ("POST", "/mcp", {}),
]
out = {}
for method, path, headers in CASES:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.request(method, path, headers=headers)
    response = connection.getresponse()
    body = response.read().decode("utf-8", "replace")
    key = f"{method} {path}{' +token' if headers else ''}"
    out[key] = [response.status, response.getheader("content-type"), response.getheader("allow"), body]
print(json.dumps(out, ensure_ascii=False, indent=1))
