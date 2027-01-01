"""テスト関数の docstring の 1 行目が、（正常系）か（異常系）で終わることを検査する。

`python -m tests.support.function_format` で実行する。
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path
from typing import NamedTuple

TESTS_ROOT = Path(__file__).resolve().parents[1]
"""検査するテストのフォルダ。"""

KIND_AT_END = re.compile(r"（(?:正常系|異常系)）。?$")
"""docstring の 1 行目の末尾の区分。"""


class Violation(NamedTuple):
    """docstring の末尾に区分が無いテスト関数。"""

    line: int
    name: str


def find_violations(source: str) -> list[Violation]:
    """Python のソースコード 1 件から、違反しているテスト関数を記載順に返却する。"""
    violations = [
        Violation(line=node.lineno, name=node.name)
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and node.name.startswith("test_")
        and not _ends_with_kind(ast.get_docstring(node))
    ]
    # ast.walk は階層の浅い順にたどるため、記載順に並べ直す
    return sorted(violations)


def check(root: Path) -> list[str]:
    """root の配下の全ての test_*.py を検査し、違反を 1 件 1 行の文で返却する。"""
    return [
        f"{path.relative_to(root.parent).as_posix()}:{line}: "
        f"{name} の docstring の 1 行目を（正常系）か（異常系）で終える"
        for path in sorted(root.rglob("test_*.py"))
        for line, name in find_violations(path.read_text(encoding="utf-8"))
    ]


def main() -> int:
    """tests/ を検査し、違反があれば標準エラーに出力して 1 を、無ければ 0 を返却する。"""
    messages = check(TESTS_ROOT)
    for message in messages:
        sys.stderr.write(f"{message}\n")
    return 1 if messages else 0


def _ends_with_kind(docstring: str | None) -> bool:
    """docstring の 1 行目が区分で終わるか。docstring が無ければ偽。"""
    if not docstring:
        return False
    return KIND_AT_END.search(docstring.splitlines()[0]) is not None


if __name__ == "__main__":
    sys.exit(main())
