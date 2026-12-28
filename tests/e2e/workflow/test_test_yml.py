"""workflow test.yml のフローを、本物の GitHub Actions で起動して確かめる E2E テスト（IF-15）。"""

import json
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from pydantic import BaseModel

from tests.e2e.workflow.helpers import REPO_ROOT, PrepareTree, run
from voice_paste.shared.yaml_document import read_yaml_mapping

if TYPE_CHECKING:
    from collections.abc import Callable

pytestmark = pytest.mark.real_machine

WORKFLOW: str = "test.yml"
"""起動する workflow のファイル。"""


class WorkflowStep(BaseModel):
    """workflow のファイルの step 1 つ。"""

    name: str


class WorkflowJob(BaseModel):
    """workflow のファイルのジョブ 1 つ。"""

    steps: list[WorkflowStep]


class WorkflowFile(BaseModel):
    """workflow のファイルのうち、step の name を取り出す部分。"""

    jobs: dict[str, WorkflowJob]


def read_step_names() -> set[str]:
    """workflow のファイルにある全ての step の name を返す（GitHub が追加する step を含まない）。"""
    workflow = WorkflowFile.model_validate(
        read_yaml_mapping(REPO_ROOT / ".github" / "workflows" / WORKFLOW)
    )
    return {step.name for job in workflow.jobs.values() for step in job.steps}


ARTIFACT: str = "test-log"
"""テストのログの成果物の名前。"""


@dataclass(frozen=True)
class RunResult:
    """workflow の実行の結論と、step ごとの結論と、成果物のログ。"""

    conclusion: str
    steps: dict[str, str]
    log: str | None


def replace_layer(layer: str, body: str) -> PrepareTree:
    """層のフォルダの中身を、本文 body のテスト 1 件だけに差し替える関数を返す。"""

    def _prepare(tree: Path) -> None:
        folder = tree / "tests" / layer
        shutil.rmtree(folder)
        folder.mkdir()
        (folder / "__init__.py").write_text("", encoding="utf-8")
        (folder / "test_e2e_workflow.py").write_text(body, encoding="utf-8")

    return _prepare


def break_lock(tree: Path) -> None:
    """`uv sync --frozen` が失敗するよう uv.lock を壊す。"""
    (tree / "uv.lock").write_text("broken = [\n", encoding="utf-8")


POLL_INTERVAL_SEC: int = 30
"""実行の状態を確かめる間隔（秒）。GitHub API の上限（1 時間 5,000 回）をほかのリポジトリと共有するため、30 秒以上にする。"""

COMPLETION_LIMIT_SEC: int = 25 * 60
"""実行が終わるまで待つ上限（秒）。ジョブの `timeout-minutes` の最大（`unit`・`integration` の 20 分）に、ランナーの割り当てを待つ 5 分を加える。"""


def wait_until_completed(run_id: str) -> None:
    """実行の状態が `completed` になるまで待つ（ジョブが割り当たる前の `gh run watch` はすぐ終わるため、状態を確かめ続ける）。"""
    deadline = time.monotonic() + COMPLETION_LIMIT_SEC
    while time.monotonic() < deadline:
        viewed = subprocess.run(  # noqa: S603 固定のコマンド
            ["gh", "run", "view", run_id, "--json", "status"],  # noqa: S607 gh を PATH から起動する
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        if viewed.returncode == 0 and json.loads(viewed.stdout)["status"] == "completed":
            return
        time.sleep(POLL_INTERVAL_SEC)
    pytest.fail(f"実行 {run_id} が {COMPLETION_LIMIT_SEC} 秒で終わりません")


def dispatch(branch: str, layer: str, paths: str | None = None) -> RunResult:
    """workflow を起動して終わるまで待ち、結論・step ごとの結論・成果物のログを返す。"""
    args = ["gh", "workflow", "run", WORKFLOW, "--ref", branch, "-f", f"layer={layer}"]
    if paths is not None:
        args += ["-f", f"paths={paths}"]
    out = run(args, REPO_ROOT)
    match = re.search(r"https://\S*/actions/runs/(\d+)", out)
    assert match is not None, out
    run_id = match.group(1)
    wait_until_completed(run_id)
    step_names = read_step_names()
    view = json.loads(run(["gh", "run", "view", run_id, "--json", "conclusion,jobs"], REPO_ROOT))
    steps = {
        step["name"]: step["conclusion"]
        for job in view["jobs"]
        for step in job["steps"]
        if step["name"] in step_names
    }
    log: str | None = None
    with tempfile.TemporaryDirectory() as tmp:
        downloaded = subprocess.run(  # noqa: S603 固定のコマンド
            ["gh", "run", "download", run_id, "-n", ARTIFACT, "-D", tmp],  # noqa: S607 gh を PATH から起動する
            cwd=REPO_ROOT,
            capture_output=True,
        )
        if downloaded.returncode == 0:
            log = (Path(tmp) / "test.log").read_text(encoding="utf-8", errors="replace")
    return RunResult(conclusion=view["conclusion"], steps=steps, log=log)


PASS_BODY: str = "def test_pass() -> None:\n    assert True\n"  # noqa: S105 テストのファイルの本文
FAIL_BODY: str = "def test_fail() -> None:\n    assert False\n"
SLEEP_BODY: str = "import time\n\n\ndef test_sleep() -> None:\n    time.sleep(400)\n"

UNIT_SUCCESS: dict[str, str] = {
    "ブランチを取得する": "success",
    "uv を入れる": "success",
    "Python の依存を入れる": "success",
    "ブラウザを入れる": "skipped",
    "Node.js を入れる": "skipped",
    "Node.js の依存を入れる": "skipped",
    "画面のテストのブラウザを入れる": "skipped",
    "テストを回す": "success",
    "ログを成果物に上げる": "success",
}
"""単体テストの層で全ての step が成功したときの step ごとの結論。"""

INTEGRATION_SUCCESS: dict[str, str] = {
    "ブランチを取得する": "success",
    "uv を入れる": "success",
    "Python の依存を入れる": "success",
    "ブラウザを入れる": "success",
    "Node.js を入れる": "skipped",
    "Node.js の依存を入れる": "skipped",
    "画面のテストのブラウザを入れる": "skipped",
    "テストを回す": "success",
    "ログを成果物に上げる": "success",
}
"""結合テストの層で全ての step が成功したときの step ごとの結論。"""

FRONTEND_UNIT_SUCCESS: dict[str, str] = {
    "ブランチを取得する": "success",
    "uv を入れる": "skipped",
    "Python の依存を入れる": "skipped",
    "ブラウザを入れる": "skipped",
    "Node.js を入れる": "success",
    "Node.js の依存を入れる": "success",
    "画面のテストのブラウザを入れる": "success",
    "テストを回す": "success",
    "ログを成果物に上げる": "success",
}
"""画面の単体テストの層で全ての step が成功したときの step ごとの結論。"""

UNIT_TEST_STEP_FAILED: dict[str, str] = {**UNIT_SUCCESS, "テストを回す": "failure"}
"""単体テストの層で step「テストを回す」だけが失敗したときの step ごとの結論。"""

INTEGRATION_TEST_STEP_FAILED: dict[str, str] = {**INTEGRATION_SUCCESS, "テストを回す": "failure"}
"""結合テストの層で step「テストを回す」だけが失敗したときの step ごとの結論。"""

UNIT_SETUP_FAILED: dict[str, str] = {
    **UNIT_SUCCESS,
    "Python の依存を入れる": "failure",
    "テストを回す": "skipped",
}
"""単体テストの層で step「Python の依存を入れる」が失敗したときの step ごとの結論。"""


def test_normal(branch_factory: Callable[[PrepareTree], str]) -> None:
    """単体テストの層の全件が pass して成功で終わる（正常系）。"""
    # 準備
    branch = branch_factory(replace_layer("unit", PASS_BODY))
    # 実行
    result = dispatch(branch, "unit")
    # 検証
    assert result.conclusion == "success"
    assert result.steps == UNIT_SUCCESS
    assert result.log is not None
    assert re.search(r"=+ 1 passed", result.log)


def test_normal_when_integration(branch_factory: Callable[[PrepareTree], str]) -> None:
    """結合テストの層のフォルダを指定し、層の全件が pass して成功で終わる（正常系）。"""
    # 準備
    branch = branch_factory(replace_layer("integration", PASS_BODY))
    # 実行
    result = dispatch(branch, "integration", "tests/integration")
    # 検証
    assert result.conclusion == "success"
    assert result.steps == INTEGRATION_SUCCESS
    assert result.log is not None
    assert re.search(r"=+ 1 passed", result.log)


def add_fail_file(tree: Path) -> None:
    """`tests/integration/` に必ず fail するテストのファイルを加える。"""
    (tree / "tests" / "integration" / "test_e2e_fail.py").write_text(FAIL_BODY, encoding="utf-8")


def test_normal_when_paths_given(branch_factory: Callable[[PrepareTree], str]) -> None:
    """指定したテストのファイルだけを回し、全件 pass して成功で終わる（正常系）。"""

    # 準備
    def _prepare(tree: Path) -> None:
        replace_layer("integration", PASS_BODY)(tree)
        add_fail_file(tree)

    branch = branch_factory(_prepare)
    # 実行
    result = dispatch(branch, "integration", "tests/integration/test_e2e_workflow.py")
    # 検証
    assert result.conclusion == "success"
    assert result.steps == INTEGRATION_SUCCESS
    assert result.log is not None
    assert "test_pass" in result.log
    assert re.search(r"=+ 1 passed", result.log)
    assert "test_fail" not in result.log


def test_error_when_test_fails(branch_factory: Callable[[PrepareTree], str]) -> None:
    """層の全件に fail があり、ログを上げて失敗で終わる（異常系）。"""
    # 準備
    branch = branch_factory(replace_layer("unit", FAIL_BODY))
    # 実行
    result = dispatch(branch, "unit")
    # 検証
    assert result.conclusion == "failure"
    assert result.steps == UNIT_TEST_STEP_FAILED
    assert result.log is not None
    assert "test_fail" in result.log
    assert re.search(r"=+ 1 failed", result.log)


def test_error_when_test_times_out(branch_factory: Callable[[PrepareTree], str]) -> None:
    """テスト 1 件が上限の時間を超えて止められ、ログを上げて失敗で終わる（異常系）。"""
    # 準備
    branch = branch_factory(replace_layer("unit", SLEEP_BODY))
    # 実行
    result = dispatch(branch, "unit")
    # 検証
    assert result.conclusion == "failure"
    assert result.steps == UNIT_TEST_STEP_FAILED
    assert result.log is not None
    assert "Timeout" in result.log


def test_error_when_setup_fails(branch_factory: Callable[[PrepareTree], str]) -> None:
    """Python の依存の導入に失敗し、層の全件を回さずにログを上げて失敗で終わる（異常系）。"""
    # 準備
    branch = branch_factory(break_lock)
    # 実行
    result = dispatch(branch, "unit")
    # 検証
    assert result.conclusion == "failure"
    assert result.steps == UNIT_SETUP_FAILED


def test_error_when_path_outside_layer(branch_factory: Callable[[PrepareTree], str]) -> None:
    """層のフォルダの外のパスを含めて指定され、テストを回さずにログを上げて失敗で終わる（異常系）。"""
    # 準備
    branch = branch_factory(replace_layer("integration", PASS_BODY))
    # 実行
    result = dispatch(
        branch, "integration", "tests/integration/test_e2e_workflow.py tests/integration/../unit"
    )
    # 検証
    assert result.conclusion == "failure"
    assert result.steps == INTEGRATION_TEST_STEP_FAILED
    assert result.log is not None
    assert "tests/integration/../unit" in result.log
    assert not re.search(r"=+ \d+ (passed|failed)", result.log)


JSDOM_BODY: str = """test("test_jsdom_pass", () => {
  expect(navigator.userAgent).toContain("jsdom");
});
"""
"""jsdom の中で pass するテストのファイルの本文。"""

BROWSER_BODY: str = """test("test_browser_pass", () => {
  expect(navigator.userAgent).toContain("Chrome");
});
"""
"""ブラウザーの中で pass するテストのファイルの本文。"""

ANSI_COLOR: re.Pattern[str] = re.compile(r"\x1b\[[0-9;]*m")
"""ログの文字の色を指定するエスケープシーケンス。"""


def replace_frontend_tests(tree: Path) -> None:
    """`frontend/src/` のテストを、jsdom とブラウザーで pass するテスト 1 件ずつだけに差し替える。"""
    source = tree / "frontend" / "src"
    for path in list(source.rglob("*.test.ts*")):
        path.unlink()
    (source / "e2e-workflow.test.ts").write_text(JSDOM_BODY, encoding="utf-8")
    (source / "e2e-workflow.browser.test.ts").write_text(BROWSER_BODY, encoding="utf-8")


def test_normal_when_frontend_unit(branch_factory: Callable[[PrepareTree], str]) -> None:
    """画面の単体テストの層の全件が pass して成功で終わる（正常系）。"""
    # 準備
    branch = branch_factory(replace_frontend_tests)
    # 実行
    result = dispatch(branch, "frontend-unit")
    # 検証
    assert result.conclusion == "success"
    assert result.steps == FRONTEND_UNIT_SUCCESS
    assert result.log is not None
    log = ANSI_COLOR.sub("", result.log)
    assert re.search(r"jsdom\W+src/e2e-workflow\.test\.ts", log)
    assert re.search(r"browser \(chromium\)\W+src/e2e-workflow\.browser\.test\.ts", log)
    assert re.search(r"Tests +2 passed \(2\)", log)
