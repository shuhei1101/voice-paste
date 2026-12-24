"""2 人の会話の WAV を、Windows の音声合成の 2 つの声（Haruka・Ichiro）で作り、`tests/nfr/fixtures/` に配置する。

`python -m tests.support.two_speakers_wav` で実行する（Windows の日本語の音声が要る）。
"""

from __future__ import annotations

import base64
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from tests.support.audio import SAMPLE_RATE
from tests.support.diarization_fixtures import TWO_SPEAKERS_WAV

SYNTHESIS_TIMEOUT_SEC = 120.0
"""全ての発話の合成を待つ上限。"""

GAP_SEC = 0.4
"""発話と発話の間に挟む無音。"""

TRIM_AMPLITUDE = 300
"""発話の前後の無音を削るとき、これ以下の振れ幅を無音とみなす（int16）。"""

DIALOGUE: tuple[tuple[str, str], ...] = (
    ("Haruka", "おはようございます。今日は来月の展示会の準備について話し合いたいと思います。"),
    ("Ichiro", "おはようございます。よろしくお願いします。まず会場の予約は済んでいますか。"),
    ("Haruka", "はい、先週のうちに予約しました。ブースは入口から二番目の場所です。"),
    ("Ichiro", "それは良かったです。人が集まりやすい場所ですね。"),
    ("Haruka", "音声を文字に起こすところを、その場で実演できると分かりやすいと思います。"),
    ("Ichiro", "実演用のノートパソコンは何台用意できますか。"),
    ("Haruka", "今あるのは二台です。もう一台を経理の部署から借りられるか聞いてみます。"),
    ("Ichiro", "お願いします。それからマイクも予備を持っていきましょう。"),
    ("Haruka", "分かりました。三本注文しておきます。届くのは来週の水曜日です。"),
    ("Ichiro", "ありがとうございます。来週の月曜日にもう一度集まりましょう。"),
)
"""声の名前と読み上げる文の並び（約 1 分の会話）。"""

SYNTHESIS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media.SpeechSynthesis, ContentType = WindowsRuntime]
$null = [Windows.Storage.Streams.DataReader, Windows.Storage.Streams, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($operation, [Type]$type) { $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation)); $task.Wait(-1) | Out-Null; $task.Result }
foreach ($line in (Get-Content -Raw -Encoding UTF8 'lines.json' | ConvertFrom-Json)) {
  $voice = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object { $_.DisplayName -like "*$($line.voice)*" } | Select-Object -First 1
  if ($null -eq $voice) { throw "voice not found: $($line.voice)" }
  $synthesizer = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
  $synthesizer.Voice = $voice
  $stream = Await ($synthesizer.SynthesizeTextToStreamAsync($line.text)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
  $reader = New-Object Windows.Storage.Streams.DataReader($stream.GetInputStreamAt(0))
  Await ($reader.LoadAsync([uint32]$stream.Size)) ([uint32]) | Out-Null
  $bytes = New-Object byte[] $stream.Size
  $reader.ReadBytes($bytes)
  [IO.File]::WriteAllBytes((Join-Path (Get-Location).ProviderPath $line.file), $bytes)
}
"""
"""lines.json の発話を、作業フォルダの WAV へ 1 つずつ書き出す PowerShell のスクリプト。"""


def _synthesize(work_dir: Path) -> list[Path]:
    """DIALOGUE の発話を 1 つずつ WAV へ書き出し、そのパスを並びの順に返す。"""
    paths = [work_dir / f"{index:02}.wav" for index in range(len(DIALOGUE))]
    lines = [
        {"voice": voice, "text": text, "file": path.name}
        for (voice, text), path in zip(DIALOGUE, paths, strict=True)
    ]
    (work_dir / "lines.json").write_text(json.dumps(lines, ensure_ascii=False), encoding="utf-8")
    encoded = base64.b64encode(SYNTHESIS_SCRIPT.encode("utf-16-le")).decode("ascii")
    subprocess.run(  # noqa: S603 固定のスクリプト
        ["powershell", "-NoProfile", "-EncodedCommand", encoded],  # noqa: S607 OS のコマンドを PATH から起動する
        cwd=work_dir,
        timeout=SYNTHESIS_TIMEOUT_SEC,
        check=True,
    )
    return paths


def _read_trimmed(path: Path) -> np.ndarray:
    """合成した WAV を読み、前後の無音を削って返す。"""
    rate, samples = wavfile.read(path)
    assert rate == SAMPLE_RATE
    assert samples.dtype == np.int16
    loud = np.flatnonzero(np.abs(samples.astype(np.int32)) > TRIM_AMPLITUDE)
    return samples[loud[0] : loud[-1] + 1]


def main() -> int:
    """発話を合成し、間に無音を挟んでつないだ WAV を書き出す。"""
    gap = np.zeros(round(SAMPLE_RATE * GAP_SEC), dtype=np.int16)
    with tempfile.TemporaryDirectory() as work_dir:
        spoken = [_read_trimmed(path) for path in _synthesize(Path(work_dir))]
    joined = np.concatenate([piece for samples in spoken for piece in (gap, samples)] + [gap])
    wavfile.write(TWO_SPEAKERS_WAV, SAMPLE_RATE, joined)
    print(f"{TWO_SPEAKERS_WAV}: {len(joined) / SAMPLE_RATE:.1f} sec")  # noqa: T201 作った WAV の場所と長さを知らせる
    return 0


if __name__ == "__main__":
    sys.exit(main())
