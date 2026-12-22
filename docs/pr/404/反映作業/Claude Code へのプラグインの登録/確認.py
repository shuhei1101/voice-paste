"""プラグインが有効で、全アカウントの設定のポートが、稼働中の常駐アプリのポートと一致するかを確認する。"""

import json
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402


def main() -> int:
    """対象ごとに 1 行の結果を出し、`failed` があれば 1 を返却する。"""
    failed = 0
    try:
        port = common.read_port()
        result = common.run_claude("plugin", "list", "--json")
        plugins = {item["id"]: item["enabled"] for item in json.loads(result.stdout)}
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        return common.fail("claude plugin list", repr(error))
    # 導入した一覧に、有効として出ているか
    if plugins.get(common.PLUGIN) is True:
        print(f"プラグイン {common.PLUGIN}（有効）: ok")
    else:
        failed |= common.fail(
            f"プラグイン {common.PLUGIN}", f"enabled: {plugins.get(common.PLUGIN)}"
        )
    for path in common.SETTINGS_FILES:
        settings = json.loads(path.read_text(encoding="utf-8"))
        enabled = settings.get("enabledPlugins", {}).get(common.PLUGIN)
        value = settings.get("env", {}).get(common.PORT_ENV)
        # 有効で、ポートが常駐アプリと一致しているか
        if enabled is True and value == port:
            print(f"設定 {path}（ポート {value}）: ok")
        else:
            failed |= common.fail(
                f"設定 {path}", f"有効: {enabled}・ポート: {value}（常駐アプリ: {port}）"
            )
    return failed


if __name__ == "__main__":
    sys.exit(main())
