"""『ルール索引の切り替え』のスクリプトが共有する、対象の固定値と索引の編集・照合の処理。"""

from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

# 端末の rule-inject の develop の worktree。索引の照合に、案内のフックと同じ処理を使用する
sys.path.insert(0, "/home/shuhei2441/repo/rule-inject/.claude/worktrees/develop/src")
try:
    from rule_inject.features.index import match_path, match_tool, read_index_text
    from rule_inject.features.index.types import IndexEntry, MatchedRule
except ImportError as error:
    print("前提確認: failed")
    print(f"rule_inject を import できない: {error}")
    sys.exit(1)

# 端末の rule-inject が参照する knowledge の develop の worktree
KNOWLEDGE = Path("/home/shuhei2441/repo/knowledge/.claude/worktrees/develop")
INDEX_NAME = "rules.yaml"
BRANCH = "develop"
OLD_REF = "design-schemas/v16.0.2"
# リポジトリの名前。パスの条件に使用する
PROJECT = "voice-paste"
# project-index の配信元の ID。`source` の条件に使用する
SOURCE = "voice-input"
# 移行済みのリポジトリ。変更後の文書を案内するエントリの条件の見本にする
MIGRATED = "rule-inject"
# 切り替えの影響を受けないことを確認する、未移行のリポジトリの名前（実在しない）
UNMIGRATED = "unmigrated-sample"
OLD_REFS: frozenset[str | None] = frozenset({OLD_REF})
NEW_REFS: frozenset[str | None] = frozenset({None})
NO_REFS: frozenset[str | None] = frozenset()
EXCLUDE_LINE = f'      - "**/{PROJECT}/**"'
MIGRATED_PREFIX = f'"**/{MIGRATED}/**/'
PROJECT_PREFIX = f'"**/{PROJECT}/**/'
V_MODEL_RULE = "docs/rule/dev-v-model.yaml"
CODE_ENTRY_NAME = "dev-v-model の実装ファイル"
CODE_LINES = [
    f'      - "**/{PROJECT}/**/src/**/*.py"',
    f'      - "**/{PROJECT}/**/frontend/src/**/*.{{ts,tsx}}"',
]
WRITE_TOOL = "mcp__plugin_project-index_project-index__write_docs"
# git の 1 回の実行の上限（秒）。rule-inject の非機能要件「更新のコマンドの打ち切り」の git と同じ値
GIT_TIMEOUT_SECONDS = 60
# origin との通信の試行回数の上限。最も長い `publish` は、fetch 3 回・push 3 回・push の前の再判定の fetch 2 回で
# 8 × 60 秒 + 間隔 12 秒 = 492 秒になり、コマンドの待ちの上限（600 秒）に収まる。4 回にすると 600 秒を超える
NETWORK_ATTEMPTS = 3
# 再試行の間隔の基準（秒）。試行ごとに 2 倍にし、ジッターで 50〜100% にする
RETRY_BASE_SECONDS = 2
# 一時的な通信エラーの stderr。認証の失敗と push の拒否は含めない
TRANSIENT_ERROR = re.compile(
    r"Could not resolve host|Temporary failure in name resolution|Failed to connect"
    r"|Couldn't connect|Connection (?:timed out|reset|refused|closed)|Operation timed out"
    r"|requested URL returned error: 5\d\d|RPC failed|early EOF|unexpected disconnect"
    r"|SSL_ERROR_SYSCALL|SSL_read|GnuTLS recv error",
    re.IGNORECASE,
)
APPLY_SUBJECT = (
    "ルール索引の設計書のスキーマの案内を、voice-paste も design-schemas/v17.0.0 以降へ切り替える"
)
REVERT_SUBJECT = "ルール索引の設計書のスキーマの案内の、voice-paste の切り替えを取り消す"


class StepError(Exception):
    """手順の失敗。`step` は結果の行の手順の名前。"""

    def __init__(self, *, step: str, reason: str) -> None:
        super().__init__(reason)
        self.step = step


class TransientError(StepError):
    """再試行で解消する見込みがある、origin との通信の失敗。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class Case:
    """照合を確認する操作 1 つ。"""

    # 失敗した操作を示す表示名
    name: str
    # 案内されるルール（索引の `rule` の値）
    rule: str
    # 索引のエントリとの照合
    match: Callable[[Sequence[IndexEntry]], list[MatchedRule]]
    # 切り替えの前と後に案内される文書の `ref`。`ref` を指定しない案内は None
    before: frozenset[str | None]
    after: frozenset[str | None]


def run_git(step: str, *args: str, cwd: Path = KNOWLEDGE) -> str:
    """git を 1 回実行して標準出力を返却する。失敗は StepError にする。"""
    command = ["git", *args]
    try:
        done = subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            # stderr を英語にして分類し、認証の入力待ちで止まらないようにする
            env={**os.environ, "LC_ALL": "C", "GIT_TERMINAL_PROMPT": "0"},
        )
    except subprocess.TimeoutExpired as error:
        raise TransientError(
            step=step, reason=f"{' '.join(command)}\n{GIT_TIMEOUT_SECONDS} 秒を過ぎた"
        ) from error
    if done.returncode != 0:
        kind = TransientError if TRANSIENT_ERROR.search(done.stderr) else StepError
        raise kind(step=step, reason=f"{' '.join(command)}\n{done.stderr.strip()}")
    return done.stdout


def wait_before_retry(attempt: int) -> None:
    """`attempt` 回目（1 始まり）の失敗の後、再試行の間隔だけ待つ。"""
    limit = RETRY_BASE_SECONDS * (1 << (attempt - 1))
    time.sleep(random.SystemRandom().uniform(limit / 2, limit))


def run_git_network(step: str, *args: str) -> str:
    """origin と通信する冪等な git を、一時的な通信エラーの場合のみ上限まで再試行する。"""
    for attempt in range(1, NETWORK_ATTEMPTS):
        try:
            return run_git(step, *args)
        except TransientError:
            wait_before_retry(attempt)
    return run_git(step, *args)


def contains(step: str, descendant: str, commit: str) -> bool:
    """`descendant` の履歴が `commit` を含むかを返却する。"""
    return not run_git(step, "rev-list", "-n", "1", commit, "--not", descendant).strip()


def push_commit(step: str, commit: str, ref: str) -> None:
    """コミットを origin の develop へプッシュする。再試行の前に、プッシュ済みかを再判定する。"""
    attempt = 1
    while True:
        try:
            if attempt > 1:
                run_git(step, "fetch", "origin", f"+refs/heads/{BRANCH}:{ref}")
                if contains(step, ref, commit):
                    return
            run_git(step, "push", "origin", f"{commit}:refs/heads/{BRANCH}")
        except TransientError:
            if attempt == NETWORK_ATTEMPTS:
                raise
            wait_before_retry(attempt)
            attempt += 1
        else:
            return


def split_entries(text: str) -> tuple[list[str], list[list[str]]]:
    """索引を、エントリの前の行と、エントリごとの行に分ける。"""
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if line.startswith("  - ")]
    if not starts:
        raise StepError(step="前提確認", reason=f"{INDEX_NAME} にエントリが無い")
    ends = [*starts[1:], len(lines)]
    return lines[: starts[0]], [lines[a:b] for a, b in zip(starts, ends, strict=True)]


def join_entries(head: Sequence[str], blocks: Sequence[Sequence[str]]) -> str:
    """`split_entries` の逆に、索引の文字列へ戻す。"""
    return "\n".join([*head, *(line for block in blocks for line in block)]) + "\n"


def is_old(block: Sequence[str]) -> bool:
    """変更前のタグを指定するエントリかを返却する。"""
    return any(OLD_REF in line for line in block)


def rule_of(block: Sequence[str]) -> str:
    """エントリの `rule` の値を返却する。"""
    return block[0].removeprefix("  - rule: ").strip()


def key_range(block: Sequence[str], key: str) -> tuple[int, int] | None:
    """エントリの中の、キーの行と、その値の行の範囲を返却する。キーが無ければ None。"""
    start = next((i for i, line in enumerate(block) if line.startswith(f"    {key}:")), None)
    if start is None:
        return None
    end = start + 1
    while end < len(block) and block[end].startswith("      "):
        end += 1
    return start, end


def is_new(block: Sequence[str]) -> bool:
    """変更後の文書を、移行済みのリポジトリのみに案内するエントリかを返却する。"""
    if is_old(block) or is_code(block):
        return False
    paths = key_range(block, "paths")
    in_paths = paths is not None and any(MIGRATED_PREFIX in line for line in block[slice(*paths)])
    return in_paths or MIGRATED in _list_values(block, "source")


def is_code(block: Sequence[str]) -> bool:
    """実装ファイルに規約『V字モデル』を案内するエントリかを返却する。"""
    return any(line.startswith(f"    name: {CODE_ENTRY_NAME}") for line in block)


def add_source(block: list[str]) -> None:
    """`source` の値の並びに、voice-paste の配信元の ID を加える。既にあれば変えない。"""
    start = next((i for i, line in enumerate(block) if line.startswith("      source:")), None)
    if start is None or SOURCE in _list_values(block, "source"):
        return
    if block[start].rstrip().endswith("]"):
        block[start] = f"{block[start].rstrip()[:-1]}, {SOURCE}]"
        return
    end = start + 1
    while end < len(block) and block[end].startswith("        - "):
        end += 1
    block.insert(end, f"        - {SOURCE}")


def exclude_project(block: Sequence[str]) -> list[str]:
    """変更前のエントリに、voice-paste を除外する条件を加える。既にある条件は加えない。"""
    result = list(block)
    excluded = key_range(result, "exclude")
    if excluded is not None and EXCLUDE_LINE not in result:
        result[excluded[1] : excluded[1]] = [EXCLUDE_LINE]
    add_source(result)
    projects = key_range(result, "projects")
    if projects is not None and f"        - {PROJECT}" not in result:
        result[projects[1] : projects[1]] = [f"        - {PROJECT}"]
    return result


def include_project(block: Sequence[str]) -> list[str]:
    """変更後のエントリの対象に、voice-paste を加える。既にある条件は加えない。"""
    result: list[str] = []
    for line in block:
        result.append(line)
        added = line.replace(MIGRATED_PREFIX, PROJECT_PREFIX)
        if added != line and added not in block:
            result.append(added)
    add_source(result)
    return result


def include_code(block: Sequence[str]) -> list[str]:
    """実装ファイルのエントリの対象に、voice-paste のコードを加える。既にある条件は加えない。"""
    result = list(block)
    paths = key_range(result, "paths")
    if paths is None:
        raise StepError(step="前提確認", reason=f"{CODE_ENTRY_NAME} のエントリに paths が無い")
    result[paths[1] : paths[1]] = [line for line in CODE_LINES if line not in result]
    return result


def remove_project(block: Sequence[str]) -> list[str]:
    """この作業が加えた条件のみを取り除く。"""
    lines = {EXCLUDE_LINE, f"        - {SOURCE}", f"        - {PROJECT}", *CODE_LINES}
    return [
        re.sub(rf", {SOURCE}(?=[,\]])", "", line) if line.startswith("      source:") else line
        for line in block
        if line not in lines and PROJECT_PREFIX not in line
    ]


def switched(text: str) -> str:
    """voice-paste も変更後の文書へ切り替えた索引を返却する。切り替え済みなら同じ文字列になる。"""
    head, blocks = split_entries(text)
    old = [rule_of(block) for block in blocks if is_old(block)]
    new = [rule_of(block) for block in blocks if is_new(block)]
    if not old or sorted(old) != sorted(new) or sum(map(is_code, blocks)) != 1:
        raise StepError(
            step="前提確認",
            reason=f"変更前のエントリ {len(old)} 件と、変更後のエントリ {len(new)} 件が対応しない",
        )
    return join_entries(
        head,
        [
            exclude_project(block)
            if is_old(block)
            else include_project(block)
            if is_new(block)
            else include_code(block)
            if is_code(block)
            else block
            for block in blocks
        ],
    )


def restored(text: str) -> str:
    """`switched` が加えた条件のみを取り除いた索引を返却する。"""
    head, blocks = split_entries(text)
    return join_entries(
        head, [remove_project(b) if is_old(b) or is_new(b) or is_code(b) else b for b in blocks]
    )


def _sample_paths(glob: str) -> list[str]:
    """glob の波括弧を展開し、ワイルドカードを固定の名前に置き換えた相対パスを返却する。"""
    match = re.search(r"\{([^}]*)\}", glob)
    if match is not None:
        return [
            path
            for option in match.group(1).split(",")
            for path in _sample_paths(glob[: match.start()] + option + glob[match.end() :])
        ]
    path = glob.removeprefix("**/").replace("**/", "sample/").replace("**", "sample.py")
    return [path.replace("*", "sample")]


def _path_match(path: str) -> Callable[[Sequence[IndexEntry]], list[MatchedRule]]:
    """ファイルへの書き込みとの照合を作る。"""
    return lambda entries: match_path(entries, path, "write")


def _tool_match(
    source: str, operation: dict[str, str]
) -> Callable[[Sequence[IndexEntry]], list[MatchedRule]]:
    """`write_docs` の呼び出しとの照合を作る。"""
    return lambda entries: match_tool(
        entries, WRITE_TOOL, {"source": source, "operations": [{**operation}]}
    )


def _list_values(block: Sequence[str], key: str) -> list[str]:
    """`args` の中のキーの値の並びを返却する（1 行のリストとブロックのリストの両方）。"""
    start = next((i for i, line in enumerate(block) if line.startswith(f"      {key}:")), None)
    if start is None:
        return []
    inline = block[start].split(":", 1)[1].strip()
    if inline:
        return [value.strip(" \"'") for value in inline.strip("[]").split(",")]
    values: list[str] = []
    for line in block[start + 1 :]:
        if not line.startswith("        - "):
            break
        values.append(line.removeprefix("        - ").strip(" \"'"))
    return values


def _sample_ids(pattern: str) -> list[str]:
    """`re:^SC-`・`re:^(NFR|ARCH)-` の形のパターンに該当する文書 ID を返却する。"""
    body = pattern.removeprefix("re:^").removesuffix("-").strip("()")
    return [f"{prefix}-1-1" for prefix in body.split("|")]


def build_cases(text: str) -> list[Case]:
    """変更前のエントリの全ての条件について、voice-paste・移行済み・未移行のリポジトリの操作を作る。"""
    cases: list[Case] = []
    for block in (b for b in split_entries(text)[1] if is_old(b)):
        rule = rule_of(block)
        paths = key_range(block, "paths")
        globs = (
            [
                line.strip().removeprefix("- ").strip("\"'")
                for line in block[paths[0] + 1 : paths[1]]
            ]
            if paths
            else []
        )
        operations = [{"kind": kind} for kind in _list_values(block, "operations.kind")]
        operations += [
            {"id": sample}
            for pattern in _list_values(block, "operations.id")
            for sample in _sample_ids(pattern)
        ]
        for project, source, before, after in (
            (PROJECT, SOURCE, OLD_REFS, NEW_REFS),
            (MIGRATED, MIGRATED, NEW_REFS, NEW_REFS),
            (UNMIGRATED, UNMIGRATED, OLD_REFS, OLD_REFS),
        ):
            root = f"/home/shuhei2441/repo/{project}/.claude/worktrees/develop"
            for relative in (path for glob in globs for path in _sample_paths(glob)):
                cases.append(
                    Case(
                        name=f"{project}: {relative}",
                        rule=rule,
                        match=_path_match(f"{root}/{relative}"),
                        before=before,
                        after=after,
                    )
                )
            for operation in operations:
                cases.append(
                    Case(
                        name=f"{project}: write_docs {json.dumps(operation)}",
                        rule=rule,
                        match=_tool_match(source, operation),
                        before=before,
                        after=after,
                    )
                )
    for project, relative, before, after in (
        (PROJECT, "src/voice_paste/main.py", NO_REFS, NEW_REFS),
        (PROJECT, "haas_server/src/haas_server/main.py", NO_REFS, NEW_REFS),
        (PROJECT, "frontend/src/app/app.tsx", NO_REFS, NEW_REFS),
        (MIGRATED, "src/sample/service.py", NEW_REFS, NEW_REFS),
        (UNMIGRATED, "src/sample/service.py", NO_REFS, NO_REFS),
    ):
        root = f"/home/shuhei2441/repo/{project}/.claude/worktrees/develop"
        cases.append(
            Case(
                name=f"{project}: {relative}",
                rule=V_MODEL_RULE,
                match=_path_match(f"{root}/{relative}"),
                before=before,
                after=after,
            )
        )
    return cases


def failed_cases(text: str, *, switched_index: bool) -> tuple[list[str], int]:
    """索引と全ての操作を照合し、期待と違う操作の説明と、照合した操作の数を返却する。"""
    content = read_index_text(str(KNOWLEDGE / INDEX_NAME), text, {})
    entries = [outcome.entry for outcome in content.outcomes if outcome.entry is not None]
    if len(entries) != len(content.outcomes):
        raise StepError(step="索引の読み込み", reason="読み飛ばされるエントリがある")
    failures: list[str] = []
    cases = build_cases(text)
    for case in cases:
        location = str(KNOWLEDGE / case.rule)
        tools = [t for r in case.match(entries) if r.location == location for t in r.read_tools]
        refs = frozenset(
            None if (ref := tool.args.get("ref")) is None else str(ref) for tool in tools
        )
        expected = case.after if switched_index else case.before
        if refs != expected:
            failures.append(
                f"{case.name}（{case.rule}）: {sorted(map(str, refs))}（期待は {sorted(map(str, expected))}）"
            )
    return failures, len(cases)


def commit_index(step: str, updated: str, subject: str, ref: str) -> str:
    """端末の worktree とブランチを切り替えずに、一時の worktree でコミットし、その SHA を返却する。"""
    folder = KNOWLEDGE.parent / "reflection-rule-index-voice-paste"
    # 前の実行が強制終了で残した一時の worktree
    if folder.exists():
        run_git(step, "worktree", "remove", "--force", str(folder))
    run_git(step, "worktree", "add", "--detach", str(folder), ref)
    try:
        (folder / INDEX_NAME).write_text(updated, encoding="utf-8")
        body = "https://github.com/shuhei1101/voice-paste/issues/465 の設計書のスキーマの変更と同時に切り替える。"
        run_git(step, "commit", "-m", subject, "-m", body, "--", INDEX_NAME, cwd=folder)
        return run_git(step, "rev-parse", "HEAD", cwd=folder).strip()
    finally:
        run_git(step, "worktree", "remove", "--force", str(folder))


def publish(
    step: str, transform: Callable[[str], str], subject: str, *, switched_index: bool
) -> None:
    """origin の develop への反映と、端末の worktree への取り込みを、未適用のもののみ実行する。"""
    ref = "refs/reflection/rule-index-voice-paste"
    run_git_network(step, "fetch", "origin", f"+refs/heads/{BRANCH}:{ref}")
    if not contains("前提確認", ref, "HEAD"):
        raise StepError(
            step="前提確認", reason=f"{KNOWLEDGE} に、origin へ未プッシュのコミットがある"
        )
    text = run_git(step, "show", f"{ref}:{INDEX_NAME}")
    updated = transform(text)
    failures, _ = failed_cases(updated, switched_index=switched_index)
    if failures:
        raise StepError(step="検証", reason="\n".join(failures))
    print("検証: ok")
    target = ref
    if updated == text:
        print(f"{step}: skipped")
    else:
        target = commit_index(step, updated, subject, ref)
        push_commit(step, target, ref)
        print(f"{step}: changed")
    merge_step = "端末の worktree への取り込み"
    if contains(merge_step, "HEAD", target):
        print(f"{merge_step}: skipped")
        return
    run_git(merge_step, "merge", "--ff-only", target)
    print(f"{merge_step}: changed")


def check_worktree() -> str:
    """端末の worktree が develop で、未コミットの変更が無いことを確認し、索引の内容を返却する。"""
    branch = run_git("前提確認", "branch", "--show-current").strip()
    if branch != BRANCH:
        raise StepError(
            step="前提確認", reason=f"{KNOWLEDGE} のブランチが {branch}（想定は {BRANCH}）"
        )
    changed = run_git("前提確認", "status", "--porcelain", "--untracked-files=no").strip()
    if changed:
        raise StepError(step="前提確認", reason=f"{KNOWLEDGE} に未コミットの変更がある\n{changed}")
    return (KNOWLEDGE / INDEX_NAME).read_text(encoding="utf-8")


def report(error: StepError) -> int:
    """失敗した手順の結果の行と理由を出力し、終了コードを返却する。"""
    print(f"{error.step}: failed")
    print(error)
    return 1
