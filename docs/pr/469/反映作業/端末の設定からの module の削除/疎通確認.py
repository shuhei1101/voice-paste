"""端末の設定の API・ファイルと、配信元の設定を参照できるかを、読み取りのみで確認する。"""

import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402


def main() -> int:
    """対象ごとに 1 行の結果を出し、失敗があれば 1 を返却する。"""
    failed = 0
    # 実行が使用するクライアントで、読み取りの API を 1 回呼ぶ
    try:
        common.fetch()
        print("端末の設定の API: ok")
    except RuntimeError as error:
        failed |= common.fail("端末の設定の API", error)
    try:
        common.file_kinds(common.SETTINGS)
        print("端末の設定のファイル: ok")
    except (RuntimeError, OSError, KeyError) as error:
        failed |= common.fail("端末の設定のファイル", error)
    try:
        common.config_has_removed()
        print("develop の配信元の設定: ok")
    except (RuntimeError, OSError, KeyError) as error:
        failed |= common.fail("develop の配信元の設定", error)
    return failed


if __name__ == "__main__":
    sys.exit(main())
