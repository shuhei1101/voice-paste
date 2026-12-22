"""claude のコマンド・設定のファイル・常駐アプリのポート・GitHub に、読み取りだけでつながるかを確認する。"""

import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402


def main() -> int:
    """対象ごとに 1 行の結果を出し、`failed` があれば 1 を返却する。"""
    failed = 0
    try:
        common.is_plugin_installed()
        common.is_marketplace_added()
        print("claude のコマンド: ok")
    except common.COMMAND_ERRORS as error:
        failed |= common.fail("claude のコマンド", str(error))
    for path in common.SETTINGS_FILES:
        try:
            json.loads(path.read_text(encoding="utf-8"))
            print(f"設定 {path}: ok")
        except (OSError, ValueError) as error:
            failed |= common.fail(f"設定 {path}", str(error))
    try:
        print(f"常駐アプリのポート（{common.read_port()}）: ok")
    except (OSError, ValueError, KeyError) as error:
        failed |= common.fail("常駐アプリのポート", repr(error))
    try:
        found = common.has_marketplace_file()
    except common.COMMAND_ERRORS as error:
        return common.fail("既定のブランチのマーケットプレイスの定義", repr(error))
    if found.returncode == 0:
        print("既定のブランチのマーケットプレイスの定義: ok")
    else:
        failed |= common.fail(
            "既定のブランチのマーケットプレイスの定義", common.describe(found)
        )
    return failed


if __name__ == "__main__":
    sys.exit(main())
