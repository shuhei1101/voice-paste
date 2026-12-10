"""workflow の E2E テストの fixture（検証用のブランチを作って push し、終わりに消す）。"""

import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest

from tests.e2e.workflow.helpers import BRANCH_PREFIX, REPO_ROOT, PrepareTree, run

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator


@pytest.fixture
def branch_factory(request: pytest.FixtureRequest) -> Iterator[Callable[[PrepareTree], str]]:
    """今の HEAD から検証用のブランチを作り、作業ツリーを書き換えて push する関数を返す。"""
    created: list[tuple[str, Path]] = []

    test_name = cast("pytest.Item", request.node).name

    def _create(prepare: PrepareTree) -> str:
        branch = f"{BRANCH_PREFIX}/{test_name}-{int(time.time())}"
        tree = Path(tempfile.mkdtemp(prefix="vp-e2e-workflow-"))
        shutil.rmtree(tree)
        run(["git", "worktree", "add", "-b", branch, str(tree), "HEAD"], REPO_ROOT)
        created.append((branch, tree))
        prepare(tree)
        run(["git", "add", "--all"], tree)
        run(["git", "commit", "-m", f"test: {test_name} の検証用のブランチ"], tree)
        run(["git", "push", "origin", branch], tree)
        return branch

    yield _create

    for branch, tree in reversed(created):
        # 後始末は失敗しても続ける（消えていないものは次に消す）
        for args in (
            ["git", "push", "origin", "--delete", branch],
            ["git", "worktree", "remove", "--force", str(tree)],
            ["git", "branch", "-D", branch],
        ):
            subprocess.run(args, cwd=REPO_ROOT, capture_output=True, check=False)  # noqa: S603 固定の git のコマンド
