"""配信元の設定の再読み込みの実行。develop に入った pr_tasks の行を、稼働中の project-index へ reload で読み込ませる。"""

import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))

import _mcp  # noqa: E402

# 前提確認
if len(sys.argv) > 2 or (len(sys.argv) == 2 and sys.argv[1] != "--dry-run"):
    print("前提確認: failed")
    print(f"引数: {sys.argv[1:]}（無しか --dry-run だけを受け付ける）")
    sys.exit(1)
dry_run = len(sys.argv) == 2
config_text = _mcp.SOURCE_CONFIG.read_text(encoding="utf-8") if _mcp.SOURCE_CONFIG.is_file() else ""
if "id: pr_tasks" not in config_text or "id: files_pr" not in config_text:
    print("前提確認: failed")
    print(f"grep -n 'id: pr_tasks\\|id: files_pr' {_mcp.SOURCE_CONFIG}")
    print("develop の worktree の配信元の設定に files_pr・pr_tasks の行がありません（作業 PR のマージの後に実行する）")
    sys.exit(1)
print("前提確認: ok")

# 計画（--dry-run もここを通る）
try:
    before = _mcp.served_pr_tasks_count()
except Exception as error:  # noqa: BLE001
    print("配信中のタスク一覧の数: failed")
    print("tools/call search_docs（kind eq pr_tasks・view count）")
    print(error)
    sys.exit(1)
print(f"配信中のタスク一覧の数: {before}")
if before > 0:
    print("設定の再読み込み: skipped")
    sys.exit(0)
if dry_run:
    print(f"再読み込みする配信元: {_mcp.SOURCE_ID}（{_mcp.SOURCE_CONFIG}）")
    print("設定の再読み込み: changed")
    sys.exit(0)

# 適用
try:
    result = _mcp.call_tool("/_admin/mcp", "reload", {"format": "json"})
except Exception as error:  # noqa: BLE001
    print("設定の再読み込み: failed")
    print("tools/call reload")
    print(error)
    sys.exit(1)
not_served = [row for row in result.get("not_served", []) if row.get("id") == _mcp.SOURCE_ID]
if not_served:
    print("設定の再読み込み: failed")
    print(f"not_served: {not_served}")
    sys.exit(1)
print("設定の再読み込み: changed")
