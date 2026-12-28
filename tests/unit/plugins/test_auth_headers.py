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
WINDOWS_TIMEOUT_ENV = "VOICE_PASTE_WINDOWS_COMMAND_TIMEOUT_SEC"
"""Windows のコマンドを待つ上限の環境変数。"""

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


def _write_command(path: Path, body: str) -> None:
    """body を実行するシェルのコマンドを、実行できるファイルとして作る。"""
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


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
    # 準備: WSL と判定させる grep と、cmd.exe の失敗を表す終了コードを返す timeout を先に見つけさせる
    _write_command(tmp_path / "grep", "exit 0")
    _write_command(tmp_path / "timeout", "exit 1")
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)

    # 実行: データの置き場所を指定しない
    result = _run(None, monkeypatch)

    # 検証
    assert result.returncode == 1
    assert "Windows のコマンド（cmd.exe）" in result.stderr
    assert "voice-paste を起動" not in result.stderr
    assert result.stdout == ""


def test_auth_headers_when_windows_timeout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows のコマンドが上限までに終わらなければ、上限値と環境変数を示す（異常系）。"""
    # 準備: WSL と判定させる grep と、引数を記録して打ち切りの終了コードを返す timeout を先に見つけさせる
    recorded = tmp_path / "timeout_args"
    _write_command(tmp_path / "grep", "exit 0")
    _write_command(tmp_path / "timeout", f'echo "$@" > "{recorded}"\nexit 124')
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)
    monkeypatch.setenv(WINDOWS_TIMEOUT_ENV, "8")

    # 実行: データの置き場所を指定しない
    result = _run(None, monkeypatch)

    # 検証
    assert result.returncode == 1
    assert recorded.read_text(encoding="utf-8").split()[0] == "8"
    assert "8 秒" in result.stderr
    assert WINDOWS_TIMEOUT_ENV in result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize(
    "value",
    [
        pytest.param("0", id="zero"),
        pytest.param("9", id="too_long"),
        pytest.param("abc", id="not_number"),
    ],
)
def test_auth_headers_when_timeout_out_of_range(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    """範囲外の上限を断る（異常系）。"""
    # 準備: WSL と判定させる grep を先に見つけさせる
    _write_command(tmp_path / "grep", "exit 0")
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)
    monkeypatch.setenv(WINDOWS_TIMEOUT_ENV, value)

    # 実行: データの置き場所を指定しない
    result = _run(None, monkeypatch)

    # 検証
    assert result.returncode == 1
    assert "1〜8" in result.stderr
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
