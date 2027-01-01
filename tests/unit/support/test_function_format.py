"""tests/support/function_format.py の単体テスト。"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.support import function_format
from tests.support.function_format import Violation, check, find_violations, main

if TYPE_CHECKING:
    from pathlib import Path

GOOD = '''def test_a() -> None:
    """空なら 0 を返却する（正常系）。"""
'''
"""書式に合うテスト。"""

BAD = '''def test_b() -> None:
    """空なら 0 を返却する。"""
'''
"""末尾に区分が無いテスト。"""


@pytest.mark.parametrize(
    "source",
    [
        pytest.param(GOOD, id="normal"),
        pytest.param(GOOD.replace("正常系", "異常系"), id="error"),
        pytest.param(GOOD.replace("）。", "）"), id="no_period"),
        pytest.param(GOOD.replace("（", "（空の一覧）（"), id="other_parentheses_before"),
        pytest.param(GOOD.replace('。"""', '。\n\n    詳細。\n    """'), id="multiple_lines"),
        pytest.param('def helper() -> None:\n    """準備する。"""\n', id="not_test"),
        pytest.param("", id="empty"),
    ],
)
def test_find_violations(source: str) -> None:
    """書式に合うテストと、テストでない関数は、違反にしない（正常系）。"""
    # 実行
    violations = find_violations(source)
    # 検証
    assert violations == []


@pytest.mark.parametrize(
    "source",
    [
        pytest.param(BAD, id="no_kind"),
        pytest.param(BAD.replace("def ", "async def "), id="async"),
        pytest.param("def test_b() -> None:\n    pass\n", id="no_docstring"),
        pytest.param(BAD.replace("する。", "する（契約テスト）。"), id="other_parentheses"),
        pytest.param(BAD.replace("空なら", "（正常系）空なら"), id="kind_not_at_end"),
        pytest.param(
            BAD.replace('する。"""', 'する。\n\n    詳細（正常系）。\n    """'), id="kind_in_detail"
        ),
    ],
)
def test_find_violations_when_no_kind(source: str) -> None:
    """docstring の 1 行目が区分で終わらないテストを、違反として返却する（異常系）。"""
    # 実行
    violations = find_violations(source)
    # 検証
    assert violations == [Violation(line=1, name="test_b")]


def test_find_violations_when_multiple() -> None:
    """クラスの中のテストも含めて、違反を記載順に返却する（異常系）。"""
    # 準備
    source = '''class TestA:
    def test_c(self) -> None:
        """中。"""


def test_b() -> None:
    """外。"""
'''
    # 実行
    violations = find_violations(source)
    # 検証
    assert violations == [Violation(line=2, name="test_c"), Violation(line=6, name="test_b")]


def test_check(tmp_path: Path) -> None:
    """配下の test_*.py に違反が無ければ空にし、ほかの名前のファイルは検査しない（正常系）。"""
    # 準備
    (tmp_path / "test_a.py").write_text(GOOD, encoding="utf-8")
    (tmp_path / "helpers.py").write_text(BAD, encoding="utf-8")
    # 実行
    messages = check(tmp_path)
    # 検証
    assert messages == []


def test_check_when_violations(tmp_path: Path) -> None:
    """下の階層を含む違反を、パスの順に 1 件 1 行で返却する（異常系）。"""
    # 準備
    root = tmp_path / "tests"
    (root / "unit").mkdir(parents=True)
    (root / "unit" / "test_z.py").write_text(BAD, encoding="utf-8")
    (root / "nfr").mkdir()
    (root / "nfr" / "test_a.py").write_text(f"{GOOD}\n\n{BAD}", encoding="utf-8")
    # 実行
    messages = check(root)
    # 検証
    assert messages == [
        "tests/nfr/test_a.py:5: test_b の docstring の 1 行目を（正常系）か（異常系）で終える",
        "tests/unit/test_z.py:1: test_b の docstring の 1 行目を（正常系）か（異常系）で終える",
    ]


def test_main(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """違反が無ければ、何も出力せずに 0 を返却する（正常系）。"""
    # 準備
    (tmp_path / "test_a.py").write_text(GOOD, encoding="utf-8")
    monkeypatch.setattr(function_format, "TESTS_ROOT", tmp_path)
    # 実行
    code = main()
    # 検証
    assert code == 0
    assert capsys.readouterr() == ("", "")


def test_main_when_violations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """違反を標準エラーに出力して 1 を返却する（異常系）。"""
    # 準備
    root = tmp_path / "tests"
    root.mkdir()
    (root / "test_b.py").write_text(BAD, encoding="utf-8")
    monkeypatch.setattr(function_format, "TESTS_ROOT", root)
    # 実行
    code = main()
    # 検証
    assert code == 1
    assert capsys.readouterr() == (
        "",
        "tests/test_b.py:1: test_b の docstring の 1 行目を（正常系）か（異常系）で終える\n",
    )
