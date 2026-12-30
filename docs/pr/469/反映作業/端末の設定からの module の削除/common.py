"""端末の設定の配信元 voice-input から、直コミットできる種類 module を削除する作業で共有する値と処理。"""

from __future__ import annotations

import http.client
import json
import random
import re
import shutil
import sys
import time
from pathlib import Path

import yaml

sys.dont_write_bytecode = True

# project-index の待ち受け
API_HOST = "127.0.0.1"
API_PORT = 8786
# 対象の配信元と、削除する種類
SOURCE_ID = "voice-input"
REMOVED_KIND = "module"
# 必ず残る種類（この作業を記載した時点の write_api_kinds から module を除いた値。追加は許容する）
KEPT_KINDS = (
    "data", "architecture", "nonfunctional", "scenario", "interface", "screen", "er", "config",
    "api", "library", "test_procedure", "dev_command", "layout", "glossary", "index",
    "files_repo", "files_docs", "files_guide", "files_mock", "files_src", "files_haas_server",
    "files_tests", "agent", "mcp_server", "launch", "agent_flow", "llm_call", "evaluation",
    "eval_criterion", "eval_case", "rule_index",
)
# 端末の設定と、バックアップの配置先
SETTINGS = Path("/home/shuhei2441/.config/project-index/settings.yaml")
BACKUP_DIR = Path("/home/shuhei2441/.config/project-index/bk")
BACKUP_NAME = re.compile(r"settings\.yaml\.bak-\d{8}-\d{6}-pr469")
# 稼働中の project-index が参照する、develop の worktree の配信元の設定
CONFIG = Path("/home/shuhei2441/repo/voice-paste/.claude/worktrees/develop/project-index.yaml")
# 1 回の応答を待つ上限（秒）。実測の最大は、起動直後の GET が 12.3 秒、再読み込みを伴う PATCH が 0.9 秒
# （どちらもスクリプト全体の所要時間）。3 倍しても下限値に満たないため、下限値の 60 秒にする
REQUEST_TIMEOUT_SEC = 60
# スクリプト全体の期限（秒）。外側のコマンドの待ちの上限 600 秒から、余裕 50% を除いて導く（600 ÷ 1.5）
DEADLINE_SEC = 400
STARTED = time.monotonic()
# 一時的なエラーの試行の回数と、指数バックオフの 1 回目の間隔の上限（秒）
ATTEMPTS = 3
BACKOFF_BASE_SEC = 1
HTTP_OK = 200
HTTP_CONFLICT = 409
HTTP_SERVER_ERROR = 500


class TransientError(Exception):
    """一時的な通信エラー（接続の失敗・タイムアウト・5xx）。"""


def remaining() -> float:
    """スクリプト全体の期限までの残り時間（秒）を返却する。"""
    left = DEADLINE_SEC - (time.monotonic() - STARTED)
    if left <= 0:
        raise RuntimeError(f"全体の期限 {DEADLINE_SEC} 秒（DEADLINE_SEC）を過ぎました")
    return left


def send(method: str, path: str, body: object | None = None) -> tuple[int, object]:
    """project-index の API を 1 回呼び、状態コードと JSON の本文を返却する。"""
    timeout = min(REQUEST_TIMEOUT_SEC, remaining())
    connection = http.client.HTTPConnection(API_HOST, API_PORT, timeout=timeout)
    try:
        data = None if body is None else json.dumps(body).encode()
        connection.request(method, path, body=data, headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        text = response.read().decode(errors="replace")
        # 5xx: 再試行の対象にする
        if response.status >= HTTP_SERVER_ERROR:
            raise TransientError(f"{method} {path}: HTTP {response.status} {text}")
        return response.status, json.loads(text or "null")
    except (OSError, http.client.HTTPException, json.JSONDecodeError) as error:
        raise TransientError(f"{method} {path}（待ちの上限 {timeout:.0f} 秒）: {error!r}") from error
    finally:
        connection.close()


def wait(attempt: int) -> None:
    """次の試行の前に、指数バックオフとジッターで待つ（最後の試行の後は待たない）。"""
    if attempt < ATTEMPTS - 1:
        time.sleep(min(random.uniform(0, BACKOFF_BASE_SEC * (1 << attempt)), remaining()))


def fetch() -> tuple[str, dict]:
    """端末の設定の version と、対象の配信元の行を返却する（一時的なエラーは再試行する）。"""
    last = ""
    for attempt in range(ATTEMPTS):
        try:
            status, body = send("GET", "/settings/sources")
        except TransientError as error:
            last = str(error)
            wait(attempt)
            continue
        if status != HTTP_OK or not isinstance(body, dict):
            raise RuntimeError(f"GET /settings/sources: HTTP {status} {body}")
        rows = [row for row in body["sources"] if row.get("id") == SOURCE_ID]
        if len(rows) != 1:
            raise RuntimeError(f"配信元 {SOURCE_ID} の行が {len(rows)} 件あります（想定は 1 件）")
        return str(body["version"]), rows[0]
    raise RuntimeError(last)


def api_kinds(row: dict) -> list[str]:
    """API の行から、直コミットできる種類を返却する。"""
    return list((row.get("directCommit") or {}).get("writeApiKinds") or [])


def load_yaml(path: Path) -> dict:
    """YAML のファイルを読み込む（解析できない場合は、パスを含む RuntimeError にする）。"""
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise RuntimeError(f"{path} を YAML として解析できません: {error}") from error
    if not isinstance(document, dict):
        raise RuntimeError(f"{path} の最上位が、キーと値の対応ではありません")
    return document


def file_kinds(path: Path) -> list[str]:
    """端末の設定のファイルから、対象の配信元の直コミットできる種類を返却する。"""
    document = load_yaml(path)
    rows = [row for row in document["sources"] if row.get("id") == SOURCE_ID]
    if len(rows) != 1:
        raise RuntimeError(f"{path}: 配信元 {SOURCE_ID} の行が {len(rows)} 件あります（想定は 1 件）")
    return list((rows[0].get("direct_commit") or {}).get("write_api_kinds") or [])


def missing_kept(kinds: list[str]) -> list[str]:
    """必ず残る種類のうち、並びに無いものを返却する。"""
    return [kind for kind in KEPT_KINDS if kind not in kinds]


def without_removed(kinds: list[str]) -> list[str]:
    """削除する種類を除いた並びを返却する。"""
    return [kind for kind in kinds if kind != REMOVED_KIND]


def config_has_removed() -> bool:
    """develop の配信元の設定に、削除する種類が残っているかを返却する。"""
    config = load_yaml(CONFIG)
    return REMOVED_KIND in config["direct_commit"]["kinds"] or any(
        row["id"] == REMOVED_KIND for row in config["documents"]
    )


def apply(plan) -> None:
    """直コミットできる種類を plan の並びへ書き換える（再送信の前に、適用済みかを再判定する）。"""
    path = f"/settings/sources/{SOURCE_ID}"
    last = ""
    for attempt in range(ATTEMPTS):
        version, row = fetch()
        current = api_kinds(row)
        planned = plan(current)
        # 適用済み: 前の送信が、応答を受け取れないまま成功していた場合を含む
        if planned == current:
            return
        body = {
            "expectedVersion": version,
            "source": {"direct_commit": {"write_api_kinds": planned}},
        }
        try:
            status, result = send("PATCH", path, body)
        except TransientError as error:
            last = str(error)
        else:
            if status == HTTP_OK:
                return
            last = f"PATCH {path}: HTTP {status} {result}"
            # 409: 端末の設定が先に変わった場合のみ、取得し直して再送信する
            if status != HTTP_CONFLICT:
                raise RuntimeError(last)
        wait(attempt)
    raise RuntimeError(last)


def backup() -> Path:
    """端末の設定をバックアップの配置先へコピーし、変更前の内容を持つことを確認する。"""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / f"settings.yaml.bak-{time.strftime('%Y%m%d-%H%M%S')}-pr469"
    shutil.copy2(SETTINGS, target)
    if REMOVED_KIND not in file_kinds(target):
        raise RuntimeError(f"{target}: 変更前の {REMOVED_KIND} がありません")
    return target


def find_backup() -> Path:
    """この作業のバックアップのうち、変更前の内容を持つ最新のものを返却する。"""
    names = sorted(p for p in BACKUP_DIR.iterdir() if BACKUP_NAME.fullmatch(p.name))
    for path in reversed(names):
        if REMOVED_KIND in file_kinds(path):
            return path
    raise RuntimeError(f"{BACKUP_DIR} に、変更前の内容を持つ PR #469 のバックアップがありません")


def fail(step: str, detail: object) -> int:
    """失敗の行と詳細を出して 1 を返却する。"""
    print(f"{step}: failed", flush=True)
    print(detail, file=sys.stderr)
    return 1
