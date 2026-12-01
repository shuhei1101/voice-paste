"""配信元の設定の再読み込みの疎通確認。読み取りだけで、project-index と配信元の設定に届くかを確認する。"""

import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))

import _mcp  # noqa: E402

failed = False
try:
    _mcp.call_tool("/_admin/mcp", "status", {"format": "json"})
    print("project-index の管理の MCP: ok")
except Exception as error:  # noqa: BLE001
    print("project-index の管理の MCP: failed")
    print(f"tools/call status @ {_mcp.base_url()}/_admin/mcp")
    print(error)
    failed = True

if _mcp.SOURCE_CONFIG.is_file():
    print("配信元の設定: ok")
else:
    print("配信元の設定: failed")
    print(f"test -f {_mcp.SOURCE_CONFIG}")
    failed = True

sys.exit(1 if failed else 0)
