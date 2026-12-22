"""plugins/voice-paste/scripts/auth-headers.sh の単体テスト。bash で実行する。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import SecretStr

from voice_paste.server.token import write_token_file

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="bash のスクリプトのため")

SCRIPT = (
    Path(__file__).resolve().parents[3] / "plugins" / "voice-paste" / "scripts" / "auth-headers.sh"
)
"""テストするスクリプト。"""

PORT = 47823
RUN_TIMEOUT_SEC = 10
"""スクリプトの終わりを待つ上限。Claude Code が打ち切る秒数と同じ。"""


def _run(
    data_dir: Path | None, monkeypatch: pytest.MonkeyPatch
) -> subprocess.CompletedProcess[str]:
    """データの置き場所を環境変数で指定して（None なら指定せずに）、スクリプトを実行する。"""
    if data_dir is None:
        monkeypatch.delenv("VOICE_PASTE_DATA_DIR", raising=False)
    else:
        monkeypatch.setenv("VOICE_PASTE_DATA_DIR", str(data_dir))
    return subprocess.run(  # noqa: S603 固定のスクリプト
        ["bash", str(SCRIPT)],  # noqa: S607 PATH の bash で実行する
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=RUN_TIMEOUT_SEC,
        check=False,
    )


def test_auth_headers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """トークンをヘッダーにする（正常系）。"""
    # 準備
    write_token_file(tmp_path / "api_token", PORT, SecretStr("test-token_value"))

    # 実行
    result = _run(tmp_path, monkeypatch)

    # 検証
    assert result.returncode == 0
    assert json.loads(result.stdout) == {"Authorization": "Bearer test-token_value"}


def test_auth_headers_when_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """ファイルが無ければ理由を出す（異常系）。"""
    # 実行
    result = _run(tmp_path, monkeypatch)

    # 検証
    assert result.returncode == 1
    assert "voice-paste を起動" in result.stderr
    assert result.stdout == ""


def test_auth_headers_when_windows_unreachable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """WSL から Windows のフォルダを取得できなければ、その理由を出す（異常系）。"""
    # 準備: WSL と判定させる grep と、cmd.exe を打ち切った終了コードを返す timeout を先に見つけさせる
    for name, exit_code in (("grep", 0), ("timeout", 124)):
        command = tmp_path / name
        command.write_text(f"#!/bin/sh\nexit {exit_code}\n", encoding="utf-8")
        command.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)

    # 実行: データの置き場所を指定しない
    result = _run(None, monkeypatch)

    # 検証
    assert result.returncode == 1
    assert "Windows のコマンド（cmd.exe）" in result.stderr
    assert "voice-paste を起動" not in result.stderr
    assert result.stdout == ""


def test_auth_headers_when_broken(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """壊れたファイルは理由を出す（異常系）。"""
    # 準備
    (tmp_path / "api_token").write_text(json.dumps({"port": PORT}), encoding="utf-8")

    # 実行
    result = _run(tmp_path, monkeypatch)

    # 検証
    assert result.returncode == 1
    assert "voice-paste を起動" in result.stderr
    assert result.stdout == ""
