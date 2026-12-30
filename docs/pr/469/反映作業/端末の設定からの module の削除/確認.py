"""端末の設定の配信元 voice-input に module が無く、ほかの種類が残っていることを観測する。"""

import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402


def main() -> int:
    """API とファイルの値を観測し、合わない値があれば 1 を返却する。"""
    try:
        _, row = common.fetch()
        observed = {"API": common.api_kinds(row), "ファイル": common.file_kinds(common.SETTINGS)}
    except (RuntimeError, OSError, KeyError) as error:
        return common.fail("端末の設定の取得", error)
    failed = False
    for label, kinds in observed.items():
        removed = common.REMOVED_KIND not in kinds
        missing = common.missing_kept(kinds)
        print(f"{label}の module の削除: {'ok' if removed else 'failed'}")
        print(f"{label}のほかの種類: {'ok' if not missing else 'failed'}（欠け {missing}）")
        failed |= not removed or bool(missing)
    serving = row.get("status") == "serving" and not row.get("errors")
    print(
        f"配信元の状態: {'ok' if serving else 'failed'}"
        f"（status={row.get('status')} errors={row.get('errors')}）"
    )
    return int(failed or not serving)


if __name__ == "__main__":
    sys.exit(main())
