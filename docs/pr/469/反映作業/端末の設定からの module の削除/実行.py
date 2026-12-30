"""端末の設定の配信元 voice-input の write_api_kinds から module を削除する。"""

import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402


def main(argv: list[str]) -> int:
    """前提確認 → 計画 → 適用の順に進める。"""
    # 前提確認: 引数は無しか --dry-run のみ
    if argv not in ([], ["--dry-run"]):
        return common.fail("前提確認", f"受け付けない引数です: {argv}")
    try:
        # マージした変更が develop の worktree に入る前は、module を使用しているため止める
        if common.config_has_removed():
            return common.fail(
                "前提確認", f"{common.CONFIG} に {common.REMOVED_KIND} が残っています（マージの前）"
            )
        _, row = common.fetch()
    except (RuntimeError, OSError, KeyError) as error:
        return common.fail("前提確認", error)
    current = common.api_kinds(row)
    if missing := common.missing_kept(current):
        return common.fail("前提確認", f"残すはずの種類がありません: {missing}")
    print("前提確認: ok")

    # 計画: 送信する並び
    step = "module の削除"
    planned = common.without_removed(current)
    if planned == current:
        print(f"{step}: skipped")
        return 0
    label = f"{common.SETTINGS}（sources[id={common.SOURCE_ID}].direct_commit.write_api_kinds）"
    print(f"--- {label}\n+++ {label}\n-{current}\n+{planned}")
    if argv:
        print(f"{step}: changed")
        return 0

    # 適用: バックアップの後に、1 行の変更を API へ送信して再読み込みさせる
    try:
        print(f"端末の設定のバックアップ: changed（{common.backup()}）")
        common.apply(common.without_removed)
    except (RuntimeError, OSError, KeyError) as error:
        return common.fail(step, error)
    print(f"{step}: changed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
