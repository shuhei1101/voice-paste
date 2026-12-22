"""Claude Code のセッションを 1 つ開いたまま、サーバーの再起動をはさんでツールを呼ばせ、ツールの結果を出力する。使い方: claude_session.py {variant} {停止の方法}"""

import json
import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
PLUGIN = HERE / "marketplace/plugins/voice-paste-poc"
process = subprocess.Popen(
    ["claude-balancer", "exec", "--client", "ai-monitor", "--",
     "claude", "-p", "--model", "haiku", "--input-format", "stream-json", "--output-format", "stream-json",
     "--verbose", "--setting-sources", "", "--plugin-dir", str(PLUGIN), "--tools", "ToolSearch",
     "--allowedTools", "mcp__plugin_voice-paste-poc_voice-paste-poc", "--debug-file", "/tmp/poc-claude-debug.log"],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    cwd=tempfile.mkdtemp(), env=os.environ | {"POC_HELPER_LOG": "/tmp/poc-helper.log"},
)


def ask(text: str) -> None:
    """文を送信し、そのターンの初期化・ツールの呼び出しと結果を出力する。使い方: claude_session.py {variant} {停止の方法}"""
    message = {"type": "user", "message": {"role": "user", "content": text}}
    process.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
    process.stdin.flush()
    for line in process.stdout:
        try:
            event = json.loads(line)
        except ValueError:
            print("  出力:", line.strip()[:200])
            continue
        if event["type"] == "system" and event.get("subtype") == "init":
            print("  init", event.get("claude_code_version"), event.get("mcp_servers"))
        content = event.get("message", {}).get("content") if isinstance(event.get("message"), dict) else None
        for block in content if isinstance(content, list) else []:
            if block.get("type") in ("tool_use", "tool_result"):
                print("  ", block["type"], json.dumps(block.get("input") or block.get("content"), ensure_ascii=False)[:300])
        if event["type"] == "result":
            print("  result", event.get("subtype"), str(event.get("result"))[:200])
            return


def server(*args: str) -> None:
    """run.sh を実行して、結果を出力する。使い方: claude_session.py {variant} {停止の方法}"""
    done = subprocess.run([str(HERE / "run.sh"), *args], capture_output=True, text=True, timeout=40, check=False)
    print("  server", args, done.stdout.strip()[-110:])


print("1 回目（起動した直後）")
ask("poc_write で値 A1 を書き込み、続けて poc_read を呼んでください。")
print("サーバーを再起動する（接続中の停止）")
server("stop")
server("start", sys.argv[1], sys.argv[2])
print("2 回目（再起動の後・同じセッション）")
ask("もう一度、poc_write で値 B2 を書き込み、続けて poc_read を呼んでください。")
process.stdin.close()
process.wait(timeout=20)
