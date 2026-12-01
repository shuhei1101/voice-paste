"""配信元の設定の再読み込みの確認。配信元 voice-input がタスク一覧を 1 件以上配信しているかを参照する。"""

import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))

import _mcp  # noqa: E402

try:
    count = _mcp.served_pr_tasks_count()
except Exception as error:  # noqa: BLE001
    print("配信中のタスク一覧の数: failed")
    print("tools/call search_docs（kind eq pr_tasks・view count）")
    print(error)
    sys.exit(1)
if count >= 1:
    print(f"配信中のタスク一覧の数: ok（{count} 件）")
    sys.exit(0)
print(f"配信中のタスク一覧の数: failed（{count} 件）")
sys.exit(1)
