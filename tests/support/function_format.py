"""テスト関数の docstring の 1 行目が、（正常系）か（異常系）で終わることを検査する。

`python -m tests.support.function_format` で実行する。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import NamedTuple

TESTS_ROOT = Path(__file__).resolve().parents[1]
"""検査するテストのフォルダ。"""


class Violation(NamedTuple):
    """docstring の末尾に区分が無いテスト関数。"""

    line: int
    name: str


def find_violations(source: str) -> list[Violation]:
    """Python のソースコード 1 件から、違反しているテスト関数を記載順に返却する。"""
    raise NotImplementedError


def check(root: Path) -> list[str]:
    """root の配下の全ての test_*.py を検査し、違反を 1 件 1 行の文で返却する。"""
    raise NotImplementedError


def main() -> int:
    """tests/ を検査し、違反があれば標準エラーに出力して 1 を、無ければ 0 を返却する。"""
    raise NotImplementedError


if __name__ == "__main__":
    sys.exit(main())
