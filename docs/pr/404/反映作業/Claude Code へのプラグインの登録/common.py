"""プラグイン voice-paste の登録で、疎通確認・実行・確認・切り戻しが共有する対象と読み取り。"""

import json
import os
import random
import re
import subprocess
import time
from pathlib import Path

# 待ちの合計は、tester がスクリプトを実行する待ちの上限（300 秒）に収める（2026-12-22 に実測）
#   通信 1 件: 25 秒 × 2 回 + 間隔 3 秒 = 53 秒。3 件（定義の確認・登録・導入）で 159 秒
#   手元の一覧: 8 秒 × 4 回（前提確認の 2 回と、再試行の前の確認の 2 回）= 32 秒
#   合計 191 秒に、入れ子の待ちの余裕 50% を加えて 287 秒
NETWORK_TIMEOUT_SEC = 25
"""GitHub と通信するコマンド 1 回の待ちの上限。最も重いリポジトリの clone の実測の最大 2.45 秒の 10 倍。"""

LOCAL_TIMEOUT_SEC = 8
"""手元の一覧を出す claude のコマンド 1 回の待ちの上限。実測の最大 0.76 秒の 10 倍。"""

MAX_ATTEMPTS = 2
"""GitHub と通信するコマンドを実行する回数の上限（再試行は 1 回）。"""

RETRY_INTERVAL_SEC = 2
"""再試行の前の間隔。回数ごとに 2 倍にし、0〜1 秒のゆらぎを加える。"""

TIMEOUT_EXIT_CODE = 124
"""待ちの上限で打ち切ったことを示す終了コード。"""

TRANSIENT_ERROR = re.compile(
    r"HTTP 5\d\d|returned error: 5\d\d|timed? ?out|could not resolve host|error connecting"
    r"|connection (?:reset|refused|closed)|temporary failure|TLS handshake|early EOF"
    r"|failed to connect|couldn't connect to server|network is unreachable|no route to host"
    r"|unexpected disconnect|ECONNRESET|ECONNREFUSED|ENOTFOUND|EAI_AGAIN|ETIMEDOUT",
    re.IGNORECASE,
)
"""一時的な通信エラーの文。404 などの恒久的なエラーは含めない。"""

COMMAND_ERRORS = (OSError, ValueError, KeyError, RuntimeError)
"""コマンドの実行と結果の読み取りで起きる、`failed` にする例外。"""

MARKETPLACE = "voice-paste"
PLUGIN = "voice-paste@voice-paste"
PORT_ENV = "VOICE_PASTE_PORT"
MARKETPLACE_URL = "https://github.com/shuhei1101/voice-paste.git"
MARKETPLACE_FILE_URL = (
    "https://raw.githubusercontent.com/shuhei1101/voice-paste/HEAD/.claude-plugin/marketplace.json"
)
MARKETPLACE_SETTING = {"source": {"source": "git", "url": MARKETPLACE_URL}, "autoUpdate": True}

TOKEN_FILE = Path("/mnt/c/Users/shuhe/AppData/Local/voice-paste/api_token")
"""稼働中の常駐アプリが書いた、待ち受けのポートとトークンのファイル。ポートだけを読む。"""

SETTINGS_FILES = tuple(
    Path("/home/shuhei2441") / folder / "settings.json"
    for folder in (
        ".claude",
        ".claude-dev",
        ".claude-dev1",
        ".claude-sub",
        ".claude-sub2",
        ".claude-sub3",
        ".claude-sub4",
        ".claude-sub5",
        ".claude-sub6",
        ".claude-sub7",
    )
)
"""同じプラグインを有効にしている全てのアカウントの Claude Code の設定。プラグインの実体は .claude/plugins を共有する。"""


def fail(step: str, reason: str) -> int:
    """失敗した手順と理由を出し、1 を返却する。"""
    print(f"{step}: failed")
    print(reason)
    return 1


def read_port() -> str:
    """稼働中の常駐アプリの待ち受けのポートを返却する。"""
    return str(json.loads(TOKEN_FILE.read_text(encoding="utf-8"))["port"])


def _run(command: list, timeout_sec: float) -> subprocess.CompletedProcess:
    """既定の設定のフォルダ（~/.claude）でコマンドを実行する。打ち切った場合も、終了コードと理由を持つ結果にする。"""
    env = {name: value for name, value in os.environ.items() if name != "CLAUDE_CONFIG_DIR"}
    try:
        return subprocess.run(
            command,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
    except subprocess.TimeoutExpired:
        reason = f"{timeout_sec} 秒で打ち切りました（timeout）"
        return subprocess.CompletedProcess(command, TIMEOUT_EXIT_CODE, "", reason)


def describe(result: subprocess.CompletedProcess) -> str:
    """実行したコマンドと出力を、失敗の理由にする。"""
    return f"{' '.join(result.args)}\n{result.stdout}{result.stderr}".rstrip()


def run_claude(*args: str) -> subprocess.CompletedProcess:
    """手元だけで終わる claude のコマンドを実行する。"""
    return _run(["claude", *args], LOCAL_TIMEOUT_SEC)


def run_network(command: list, is_done=None) -> subprocess.CompletedProcess:
    """GitHub と通信するコマンドを、一時的な通信エラーのときだけ上限まで再試行する。

    書き込むコマンドは is_done を渡し、再試行の前に適用済みかを確認する。適用済みなら成功として返却する。
    """
    result = _run(command, NETWORK_TIMEOUT_SEC)
    for attempt in range(1, MAX_ATTEMPTS):
        is_transient = TRANSIENT_ERROR.search(result.stdout + result.stderr) is not None
        if result.returncode == 0 or not is_transient:
            return result
        print(f"一時的な通信エラーのため再試行します（{attempt} 回目の失敗）: {describe(result)}")
        time.sleep(RETRY_INTERVAL_SEC * 2 ** (attempt - 1) + random.random())
        if is_done is not None and is_done():
            return subprocess.CompletedProcess(command, 0, "", "")
        result = _run(command, NETWORK_TIMEOUT_SEC)
    return result


def list_names(key: str, *args: str) -> set:
    """claude の一覧のコマンドの JSON から、key の値の集まりを返却する。"""
    result = run_claude(*args, "--json")
    if result.returncode != 0:
        raise RuntimeError(describe(result))
    return {item[key] for item in json.loads(result.stdout)}


def is_marketplace_added() -> bool:
    """マーケットプレイスを登録済みか。"""
    return MARKETPLACE in list_names("name", "plugin", "marketplace", "list")


def is_plugin_installed() -> bool:
    """プラグインを入れてあるか。"""
    return PLUGIN in list_names("id", "plugin", "list")


def has_marketplace_file() -> subprocess.CompletedProcess:
    """既定のブランチに、マーケットプレイスの定義があるかを確認する。GitHub の API のレートリミットを消費しない配信の URL で確認する。"""
    return run_network(["curl", "-fsS", "-o", "/dev/null", MARKETPLACE_FILE_URL])


def dump(settings: dict) -> str:
    """Claude Code が書く書式で設定を文字にする。"""
    return json.dumps(settings, indent=2, ensure_ascii=False) + "\n"


def replace_file(path: Path, text: str, stamp: str) -> None:
    """設定を検証し、日時つきの名前へ退避してから置き換える。"""
    json.loads(text)
    backup = path.with_name(f"{path.name}.bak-{stamp}")
    backup.write_bytes(path.read_bytes())
    backup.chmod(path.stat().st_mode)
    temporary = path.with_name(f"{path.name}.voice-paste.tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.chmod(path.stat().st_mode)
    os.replace(temporary, path)
