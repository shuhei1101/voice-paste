"""マーケットプレイスとプラグイン voice-paste を登録し、全アカウントの設定へ有効化と接続のポートを書き込む。"""

import copy
import difflib
import json
import sys
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402


def plan_settings(settings: dict, port: str) -> dict:
    """マーケットプレイス・プラグインの有効化・ポートを入れた設定を返却する。"""
    planned = copy.deepcopy(settings)
    planned.setdefault("extraKnownMarketplaces", {})[common.MARKETPLACE] = (
        common.MARKETPLACE_SETTING
    )
    planned.setdefault("enabledPlugins", {})[common.PLUGIN] = True
    planned.setdefault("env", {})[common.PORT_ENV] = port
    return planned


def run_step(step: str, is_done, *args: str) -> int:
    """GitHub と通信する claude のコマンドで変える手順を 1 つ行う。"""
    try:
        result = common.run_network(["claude", *args], is_done)
    except common.COMMAND_ERRORS as error:
        return common.fail(step, repr(error))
    if result.returncode != 0:
        return common.fail(step, common.describe(result))
    print(f"{step}: changed")
    return 0


def main() -> int:
    """前提確認・計画・適用の順に進む。"""
    # 前提確認
    if sys.argv[1:] not in ([], ["--dry-run"]):
        return common.fail("前提確認", f"受け付けない引数です: {sys.argv[1:]}")
    is_dry_run = sys.argv[1:] == ["--dry-run"]
    failed = 0
    try:
        port = common.read_port()
        current = {
            path: json.loads(path.read_text(encoding="utf-8")) for path in common.SETTINGS_FILES
        }
        is_added, is_installed = common.is_marketplace_added(), common.is_plugin_installed()
        found = common.has_marketplace_file()
    except common.COMMAND_ERRORS as error:
        return common.fail("前提確認", repr(error))
    if found.returncode == 0:
        print("前提確認: ok")
    else:
        failed = common.fail(
            "前提確認（既定のブランチのマーケットプレイスの定義）", common.describe(found)
        )
        # 計画は、マージの前の dry-run でも確認できるように続ける
        if not is_dry_run:
            return failed

    # 計画（--dry-run もここを通る）
    changed = [path for path in current if plan_settings(current[path], port) != current[path]]
    for path in changed:
        sys.stdout.writelines(
            difflib.unified_diff(
                common.dump(current[path]).splitlines(keepends=True),
                common.dump(plan_settings(current[path], port)).splitlines(keepends=True),
                str(path),
                str(path),
                n=0,
            )
        )
    if is_dry_run:
        print(f"マーケットプレイスの登録: {'skipped' if is_added else 'changed'}")
        print(f"プラグインの導入: {'skipped' if is_installed else 'changed'}")
        for path in current:
            print(f"設定の書き換え {path}: {'changed' if path in changed else 'skipped'}")
        return failed

    # 適用
    if is_added:
        print("マーケットプレイスの登録: skipped")
    elif run_step(
        "マーケットプレイスの登録",
        common.is_marketplace_added,
        *("plugin", "marketplace", "add", common.MARKETPLACE_URL),
    ):
        return 1
    if is_installed:
        print("プラグインの導入: skipped")
    elif run_step(
        "プラグインの導入",
        common.is_plugin_installed,
        *("plugin", "install", common.PLUGIN),
    ):
        return 1
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for path in current:
        # claude のコマンドが設定を書き換えるため、読み直してから入れる
        latest = json.loads(path.read_text(encoding="utf-8"))
        planned = plan_settings(latest, port)
        if planned == latest:
            print(f"設定の書き換え {path}: skipped")
            continue
        common.replace_file(path, common.dump(planned), stamp)
        print(f"設定の書き換え {path}: changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
