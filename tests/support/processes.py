"""実機のテスト（実機の非機能要件テスト）が使う、プロセスの一覧と終了の補助。"""

from __future__ import annotations

import json
import os
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, cast

from voice_paste.integrations.whisper.client import WORKER_MODULE
from voice_paste.shared.os_kind import CURRENT_OS, OsKind

if TYPE_CHECKING:
    from collections.abc import Iterable

POWERSHELL_TIMEOUT_SEC = 30.0

SERVICE_COMMAND = "-m voice_paste"
"""常駐アプリのコマンドラインに含まれる言葉（venv の python.exe は本体のプロセスを子に持つ）。"""

PROC_DIR = Path("/proc")
"""Linux でプロセスの一覧を読むフォルダ。"""


@dataclass(frozen=True)
class ProcessInfo:
    """プロセスの 1 行（番号・親・コマンドライン）。"""

    pid: int
    parent_pid: int
    command_line: str


@dataclass(frozen=True)
class MemoryUsage:
    """プロセスの集まりが使用しているメモリ（RSS）と、GPU の専用メモリの合計。"""

    rss_bytes: int
    vram_bytes: int


def gpu_process_ids() -> set[int]:
    """nvidia-smi に出る、GPU を使用しているプロセスの番号を返す。"""
    result = subprocess.run(
        ["nvidia-smi", "--query-compute-apps=pid", "--format=csv,noheader"],  # noqa: S607 OS のコマンドを PATH から起動する
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=POWERSHELL_TIMEOUT_SEC,
        check=True,
    )
    return {int(line) for line in result.stdout.split()}


def measure_memory(process_ids: Iterable[int]) -> MemoryUsage:
    """Windows のプロセスの集まりの、メモリ（ワーキングセット）と GPU の専用メモリの合計を測る。

    Windows の nvidia-smi はプロセスごとの使用量を返さない（[N/A]）ため、GPU はパフォーマンスカウンターから読む。
    """
    ids = ",".join(str(process_id) for process_id in process_ids)
    script = (
        f"$ids = @({ids});"
        "$rss = (Get-Process -Id $ids | Measure-Object WorkingSet64 -Sum).Sum;"
        "$samples = (Get-Counter '\\GPU Process Memory(*)\\Dedicated Usage' -ErrorAction SilentlyContinue).CounterSamples"
        " | Where-Object { [int]($_.InstanceName -split '_')[1] -in $ids };"
        "$vram = ($samples | Measure-Object CookedValue -Sum).Sum;"
        "@{rss = [long]$rss; vram = [long]$vram} | ConvertTo-Json -Compress"
    )
    result = subprocess.run(  # noqa: S603 固定のコマンドに、プロセスの番号だけを入れる
        ["powershell", "-NoProfile", "-Command", script],  # noqa: S607 OS のコマンドを PATH から起動する
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=POWERSHELL_TIMEOUT_SEC,
        check=True,
    )
    usage = cast("dict[str, int]", json.loads(result.stdout))
    return MemoryUsage(rss_bytes=usage["rss"], vram_bytes=usage["vram"])


def process_table() -> list[ProcessInfo]:
    """全てのプロセスを、Windows では PowerShell（Get-CimInstance）で、Linux では /proc から引く。"""
    # Windows か
    if CURRENT_OS != OsKind.WINDOWS:
        # 違う: /proc から読む
        return _proc_table()
    script = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
        "Get-CimInstance Win32_Process | "
        "Select-Object ProcessId,ParentProcessId,CommandLine | ConvertTo-Json -Compress"
    )
    result = subprocess.run(  # noqa: S603 固定のコマンド
        ["powershell", "-NoProfile", "-Command", script],  # noqa: S607 OS のコマンドを PATH から起動する
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=POWERSHELL_TIMEOUT_SEC,
        check=True,
    )
    rows = json.loads(result.stdout)
    return [
        ProcessInfo(int(row["ProcessId"]), int(row["ParentProcessId"]), row["CommandLine"] or "")
        for row in rows
    ]


def _proc_table() -> list[ProcessInfo]:
    """全てのプロセスを /proc の stat と cmdline から引く（読む間に終わったプロセスは除く）。"""
    rows: list[ProcessInfo] = []
    for entry in PROC_DIR.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text(encoding="utf-8", errors="replace")
            command_line = (entry / "cmdline").read_bytes()
        except OSError:
            # 読む間に終わったプロセス
            continue
        # 2 つ目の欄（comm）は括弧に囲まれて空白や括弧を含みうるため、最後の ")" の後ろの欄（state・ppid ...）から親を読む
        parent_pid = int(stat[stat.rindex(")") + 1 :].split()[1])
        rows.append(
            ProcessInfo(
                int(entry.name),
                parent_pid,
                command_line.replace(b"\0", b" ").decode(errors="replace").strip(),
            )
        )
    return rows


def descendants(root_pid: int, table: Iterable[ProcessInfo] | None = None) -> list[ProcessInfo]:
    """root_pid とその子孫のプロセスを返す（venv の python.exe は本体のプロセスを子に持つため、子孫まで辿る）。"""
    rows = list(table) if table is not None else process_table()
    found = {root_pid}
    result: list[ProcessInfo] = []
    changed = True
    while changed:
        changed = False
        for row in rows:
            if row.pid in found and row not in result:
                result.append(row)
            if row.parent_pid in found and row.pid not in found:
                found.add(row.pid)
                changed = True
    return result


def kill_tree(pid: int) -> None:
    """プロセスと子孫を止める。"""
    # Windows か
    if CURRENT_OS != OsKind.WINDOWS:
        # 違う: 子孫から順に SIGKILL を送る（送る前に終わったプロセスは飛ばす）
        for process in reversed(descendants(pid)):
            try:
                os.kill(process.pid, signal.SIGKILL)
            except OSError:
                continue
        return
    subprocess.run(  # noqa: S603 固定のコマンド
        ["taskkill", "/F", "/T", "/PID", str(pid)],  # noqa: S607 OS のコマンドを PATH から起動する
        capture_output=True,
        check=False,
    )


def service_processes_for(data_dir: Path) -> list[ProcessInfo]:
    """data_dir で動いている常駐アプリのプロセス（再起動で起動し直したものを含む）を返す。"""
    return [
        p
        for p in process_table()
        if SERVICE_COMMAND in p.command_line
        and str(data_dir) in p.command_line
        and WORKER_MODULE not in p.command_line
    ]


def kill_service_processes_for(data_dir: Path) -> None:
    """data_dir で動いている常駐アプリ（再起動で起動し直したものを含む）を全て止める。"""
    for process in service_processes_for(data_dir):
        kill_tree(process.pid)
