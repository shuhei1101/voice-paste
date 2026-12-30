"""端末の設定の配信元 voice-input の write_api_kinds へ、削除した module のみを戻す。"""

import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402


def main() -> int:
    """バックアップの位置に module を戻し、ほかの種類は今の値を維持する。"""
    step = "module の書き戻し"
    try:
        path = common.find_backup()
        before = common.file_kinds(path)
        print(f"退避したファイル: ok（{path}）")
        # バックアップで module の後に並ぶ種類
        following = before[before.index(common.REMOVED_KIND) + 1 :]

        def restore(kinds: list[str]) -> list[str]:
            """module が無ければ、バックアップで直後に並ぶ種類の前へ加える。"""
            if common.REMOVED_KIND in kinds:
                return kinds
            index = next((kinds.index(kind) for kind in following if kind in kinds), len(kinds))
            return [*kinds[:index], common.REMOVED_KIND, *kinds[index:]]

        _, row = common.fetch()
        if common.REMOVED_KIND in common.api_kinds(row):
            print(f"{step}: skipped")
            return 0
        common.apply(restore)
    except (RuntimeError, OSError, KeyError) as error:
        return common.fail(step, error)
    print(f"{step}: changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
