"""登録した項目だけを全アカウントの設定から除き、プラグインとマーケットプレイスを外す。"""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402


def main() -> int:
    """プラグイン・マーケットプレイス・設定の順に戻す。"""
    try:
        if common.is_plugin_installed():
            result = common.run_claude("plugin", "uninstall", common.PLUGIN)
            if result.returncode != 0:
                return common.fail("プラグインの除去", result.stdout + result.stderr)
            print("プラグインの除去: changed")
        else:
            print("プラグインの除去: skipped")
        if common.is_marketplace_added():
            result = common.run_claude("plugin", "marketplace", "remove", common.MARKETPLACE)
            if result.returncode != 0:
                return common.fail("マーケットプレイスの除去", result.stdout + result.stderr)
            print("マーケットプレイスの除去: changed")
        else:
            print("マーケットプレイスの除去: skipped")
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
        return common.fail("claude のコマンド", repr(error))
    # 後から入ったほかの変更を残すため、退避したファイルでは戻さず、足した項目だけを除く
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for path in common.SETTINGS_FILES:
        settings = json.loads(path.read_text(encoding="utf-8"))
        before = common.dump(settings)
        settings.get("extraKnownMarketplaces", {}).pop(common.MARKETPLACE, None)
        settings.get("enabledPlugins", {}).pop(common.PLUGIN, None)
        settings.get("env", {}).pop(common.PORT_ENV, None)
        if common.dump(settings) == before:
            print(f"設定の書き戻し {path}: skipped")
            continue
        common.replace_file(path, common.dump(settings), stamp)
        print(f"設定の書き戻し {path}: changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
