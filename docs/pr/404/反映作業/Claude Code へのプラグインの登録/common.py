"""プラグイン voice-paste の登録で、疎通確認・実行・確認・切り戻しが共有する対象と読み取り。"""

import json
import os
import subprocess
from pathlib import Path

CLAUDE_TIMEOUT_SEC = 60
"""claude のコマンド 1 回の待ちの上限。マーケットプレイスの clone を含む。"""

MARKETPLACE = "voice-paste"
PLUGIN = "voice-paste@voice-paste"
PORT_ENV = "VOICE_PASTE_PORT"
MARKETPLACE_URL = "https://github.com/shuhei1101/voice-paste.git"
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


def run_claude(*args: str) -> subprocess.CompletedProcess:
    """既定の設定のフォルダ（~/.claude）で claude のコマンドを実行する。"""
    env = {name: value for name, value in os.environ.items() if name != "CLAUDE_CONFIG_DIR"}
    return subprocess.run(
        ["claude", *args],
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=CLAUDE_TIMEOUT_SEC,
        check=False,
    )


def list_names(key: str, *args: str) -> set:
    """claude の一覧のコマンドの JSON から、key の値の集まりを返却する。"""
    result = run_claude(*args, "--json")
    if result.returncode != 0:
        raise RuntimeError(f"claude {' '.join(args)} --json\n{result.stderr}")
    return {item[key] for item in json.loads(result.stdout)}


def is_marketplace_added() -> bool:
    """マーケットプレイスを登録済みか。"""
    return MARKETPLACE in list_names("name", "plugin", "marketplace", "list")


def is_plugin_installed() -> bool:
    """プラグインを入れてあるか。"""
    return PLUGIN in list_names("id", "plugin", "list")


def has_marketplace_file() -> subprocess.CompletedProcess:
    """既定のブランチに、マーケットプレイスの定義があるかを GitHub に問い合わせる。"""
    return subprocess.run(
        [
            "gh",
            "api",
            "repos/shuhei1101/voice-paste/contents/.claude-plugin/marketplace.json",
            "--jq",
            ".path",
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=CLAUDE_TIMEOUT_SEC,
        check=False,
    )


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
