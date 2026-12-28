"""ブラウザの音声を文字に起こす（ワーカースレッド）の結合テスト。

本物の app とブラウザの音声のキュー（ワーカースレッドつき）を立て、音声を受け付けさせてから、起こす流れを確かめる。
文字起こしのエンジンは偽物、履歴は一時フォルダに書く。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, cast

import pytest

from tests.integration.helpers import (
    DIARIZATION_RESULT_KEY,
    DIARIZATION_RESULT_TIMEOUT_SEC,
    SAMPLE_RATE,
    WAIT_SEC,
    FakeDiarizer,
    Stack,
    build_diarization_client,
    make_audio,
    record_processes,
    start_fake_whisper_engine,
    use_fake_diarization_worker,
    wait_until,
    windows,
)
from tests.support.settings import make_settings
from voice_paste.integrations.vad.adapter import VAD_WINDOW
from voice_paste.shared.settings import GlossaryPresetSettings
from voice_paste.shared.types import GlossaryEntry

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from voice_paste.integrations.diarization.client import DiarizationWorkerClient

HISTORY_DATE = "20261001"
"""偽の時計（2026-10-01 12:00）の日付のフォルダ。"""


LINE_AUDIO_SECONDS = 3.0
SILENT_WINDOWS = 9
SPEECH_START_SEC = SILENT_WINDOWS * VAD_WINDOW / SAMPLE_RATE
"""行の始まりを合わせる話し声の始まり（無音の窓の数 × 窓の秒）。"""
FIRST_LINE_START_SEC = 0.1
SECOND_LINE_START_SEC = 0.6
WINDOW_SEC = VAD_WINDOW / SAMPLE_RATE
"""話し声の始まりの許容差（検出の窓の長さ）。"""
THREE_TURNS = [(0.0, 1 / 3, 0), (1 / 3, 2 / 3, 1), (2 / 3, 1.0, 0)]
"""12 秒の音声で A（0〜4 秒）・B（4〜8 秒）・A（8〜12 秒）になる話者の範囲（音声の長さに対する割合）。"""

SILENCE_AT_1_5_SEC = ((1.0, windows(1.5)), (0.0, windows(1.2)))
"""1.5〜2.7 秒を無音にする話し声の確率の並び（後ろは tail の話し声）。"""


def _speech_phases(*spans: tuple[float, float]) -> tuple[tuple[float, int], ...]:
    """話し声の（始まり, 終了）の秒の並びを、窓ごとの話し声の確率の並びにする（窓の数の丸めの誤差を重ねない）。"""
    phases: list[tuple[float, int]] = []
    position = 0
    for start_sec, end_sec in spans:
        start, end = round(start_sec / WINDOW_SEC), round(end_sec / WINDOW_SEC)
        phases += [(0.0, start - position), (1.0, end - start)]
        position = end
    return tuple(phases)


UNRESPONSIVE_SEC = 0.5
"""応答しないワーカーを止めるまでの上限。テストで待てる短い値にする。"""

OUTPUT_IDLE_KEY = "transcription.local_whisper.timeouts.output_idle_sec"
"""文字起こしワーカーの無出力の時間の設定のキー。"""


@pytest.fixture
def whisper_stops() -> Iterator[list[Callable[[], None]]]:
    """テストが起動したエンジンを止める関数を覚え、テストの後に呼ぶ。"""
    stops: list[Callable[[], None]] = []
    yield stops
    for stop in stops:
        stop()


@pytest.fixture
def diarization_clients() -> Iterator[list[DiarizationWorkerClient]]:
    """テストが作った話者分離ワーカーの窓口を覚え、テストの後に子プロセスを止める。"""
    clients: list[DiarizationWorkerClient] = []
    yield clients
    for client in clients:
        client.close()


def _use_worker_client(
    stack: Stack,
    tmp_path: Path,
    clients: list[DiarizationWorkerClient],
    *,
    result_timeout_sec: float = DIARIZATION_RESULT_TIMEOUT_SEC,
) -> None:
    """一式の文字起こしの話者分離を、偽の話者分離ワーカーを起動する本物の窓口にする。"""
    client = build_diarization_client(tmp_path, result_timeout_sec=result_timeout_sec)
    clients.append(client)
    stack.diarization.diarize = client.diarize


def _job_id_of(audio_path: Path) -> str:
    """履歴に移した音声のパス（`{日時}_web_{job_id}{拡張子}`）から job_id を取り出す。"""
    return audio_path.stem.split("_web_", 1)[1]


def _history_files(stack: Stack) -> list[Path]:
    """履歴に残ったファイルを返す。"""
    return sorted(path for path in stack.paths.history_dir.rglob("*") if path.is_file())


def test_normal(stack: Stack, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """ジョブを 1 件起こし、補正した文字を履歴とジョブに残す（正常系）。"""
    # 準備: 文字を 2 区間にして区間ごとに進みを返し、起こしている間のジョブの進みを控える
    # 1 つ目の区間は無音の中、2 つ目の区間は話し声の中で始まる
    caplog.set_level(logging.INFO)
    stack.engine.segments = ["今日は晴れ", "です"]
    stack.engine.starts = [FIRST_LINE_START_SEC, SECOND_LINE_START_SEC]
    stack.line_vad.phases = ((0.0, SILENT_WINDOWS),)
    stack.line_vad.tail = 1.0
    stack.web.glossary = [GlossaryEntry(wrong="晴れ", right="快晴")]
    progress_seen: list[float] = []

    def hook(audio_path: Path, on_progress: Callable[[float, float], None]) -> None:
        on_progress(5.0, 10.0)
        progress_seen.append(stack.web_queue.get(_job_id_of(audio_path)).progress)

    stack.engine.hook = hook
    job_id = stack.submit_audio(make_audio("webm", tmp_path, seconds=LINE_AUDIO_SECONDS))

    # 実行
    assert stack.wait_for_job(job_id, "done")

    # 検証
    body = stack.get_job(job_id).json()
    assert body["progress"] == 1.0
    assert body["text"] == "今日は快晴\nです"
    # 無音の中で始まる行は次の話し声の始まりへ合わせ、話し声の中で始まる行は区間の始まりのまま
    assert "\n".join(line["text"] for line in body["lines"]) == body["text"]
    assert [line["start_sec"] for line in body["lines"]] == pytest.approx(
        [SPEECH_START_SEC, SECOND_LINE_START_SEC]
    )
    assert progress_seen == [pytest.approx(0.5)]
    audio_files = [path for path in _history_files(stack) if path.suffix == ".webm"]
    assert len(audio_files) == 1
    assert audio_files[0].parent.name == HISTORY_DATE
    assert audio_files[0].with_suffix(".txt").read_text(encoding="utf-8") == "今日は快晴\nです"
    assert list(stack.web_tmp_dir.iterdir()) == []
    assert any(job_id in line and "起こし終えた" in line for line in caplog.text.splitlines())
    assert "今日は快晴" not in caplog.text
    stack.notify.assert_not_called()


def test_normal_when_history_disabled(stack: Stack, tmp_path: Path) -> None:
    """履歴を残さない設定では、起こし終えた後に一時のファイルを削除する（正常系）。"""
    # 準備
    stack.web.history_enabled = False
    stack.engine.segments = ["決めた文"]
    job_id = stack.submit_audio(make_audio("mp4", tmp_path), filename="recording.mp4")

    # 実行
    assert stack.wait_for_job(job_id, "done")

    # 検証
    assert stack.get_job(job_id).json()["text"] == "決めた文"
    assert _history_files(stack) == []
    assert wait_until(lambda: list(stack.web_tmp_dir.iterdir()) == [])


def test_normal_when_queued_in_order(stack: Stack, tmp_path: Path) -> None:
    """積んだ順に 1 件ずつ起こし、後のジョブは queued のまま待つ（正常系）。"""
    # 準備: エンジンをテストが放すまで戻らない関数にして、2 件積む
    started: list[str] = []

    def hook(audio_path: Path, on_progress: Callable[[float, float], None]) -> None:
        started.append(_job_id_of(audio_path))
        stack.engine.release.wait(timeout=WAIT_SEC)

    stack.engine.hook = hook
    audio = make_audio("webm", tmp_path)
    first_id = stack.submit_audio(audio)
    assert wait_until(lambda: len(started) == 1)
    second_id = stack.submit_audio(audio)

    # 実行: 1 件目を起こしている間の 2 件目の状態を見てから放す
    waiting_state = stack.get_job(second_id).json()["state"]
    stack.engine.release.set()

    # 検証
    assert waiting_state == "queued"
    assert stack.wait_for_job(first_id, "done")
    assert stack.wait_for_job(second_id, "done")
    assert started == [first_id, second_id]


def test_error_when_transcription_failed(
    stack: Stack, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """文字起こしワーカーがエラーを返したジョブを failed にして、次のジョブへ進む（異常系）。"""
    # 準備: 1 回目はエラー、2 回目は決めた文を返す
    caplog.set_level(logging.INFO)
    stack.engine.error_on_calls = {1}
    stack.engine.segments = ["二件目の文"]
    audio = make_audio("webm", tmp_path)
    first_id = stack.submit_audio(audio)
    assert stack.wait_for_job(first_id, "failed")

    # 実行
    second_id = stack.submit_audio(audio)
    assert stack.wait_for_job(second_id, "done")

    # 検証
    first = stack.get_job(first_id).json()
    assert "文字起こしに失敗した" in first["error"]
    assert first["text"] is None
    assert first["lines"] is None
    assert stack.get_job(second_id).json()["text"] == "二件目の文"
    history_audio = [path for path in _history_files(stack) if path.suffix == ".webm"]
    assert first_id in [_job_id_of(path) for path in history_audio]
    assert any(first_id in line and "失敗" in line for line in caplog.text.splitlines())
    stack.notify.assert_not_called()


def test_error_when_transcription_worker_unresponsive(
    web_stack: Callable[..., Stack],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    whisper_stops: list[Callable[[], None]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """出力が途絶えた文字起こしワーカーを停止し、ジョブを failed にして、起動し直したワーカーで次のジョブへ進む（異常系）。"""
    # 準備: 無出力の時間を短くした本物のエンジンで、1 件目に応答しないワーカーを起動する
    caplog.set_level(logging.INFO)
    processes = record_processes(monkeypatch)
    settings = make_settings(
        transcription={"local_whisper": {"timeouts": {"output_idle_sec": UNRESPONSIVE_SEC}}}
    )
    engine_fn, stop, worker = start_fake_whisper_engine(
        tmp_path, monkeypatch, settings, "二件目の文"
    )
    whisper_stops.append(stop)
    stack = web_stack(settings=settings, engine_fn=engine_fn)
    audio = make_audio("webm", tmp_path)

    # 実行
    first_id = stack.submit_audio(audio)
    second_id = stack.submit_audio(audio)
    assert stack.wait_for_job(first_id, "failed")
    assert stack.wait_for_job(second_id, "done")

    # 検証: 1 件目は失敗し、理由に上限値と設定のキーが残る。起動し直したワーカーが受けたのは 2 件目だけ
    first = cast("dict[str, object]", stack.get_job(first_id).json())
    assert "文字起こしに失敗した" in str(first["error"])
    assert first["text"] is None
    assert first["lines"] is None
    assert any(
        first_id in line and f"0.5 秒（設定 {OUTPUT_IDLE_KEY}）" in line
        for line in caplog.text.splitlines()
    )
    assert processes[0].poll() is not None
    first_pid, second_pid = worker.pids("start")
    assert worker.pids("transcribe") == [first_pid, second_pid]
    assert stack.get_job(second_id).json()["text"] == "二件目の文"


def test_normal_when_glossary_preset(web_stack: Callable[..., Stack], tmp_path: Path) -> None:
    """ジョブが持つ用語集のプリセットで補正する（正常系）。"""
    # 準備: 設定に「既定」と「会議」があり、設定で選んでいるのは「既定」。同じ言葉を別の言葉へ置き換える
    settings = make_settings(
        glossary_presets=[
            GlossaryPresetSettings(name="既定", glossaries=[]),
            GlossaryPresetSettings(name="会議", glossaries=[]),
        ],
        active_glossary_preset="既定",
    )
    stack = web_stack(settings=settings)
    stack.engine.segments = ["今日は晴れ"]
    stack.web.preset_glossaries = {
        "既定": [GlossaryEntry(wrong="晴れ", right="既定の晴れ")],
        "会議": [GlossaryEntry(wrong="晴れ", right="会議の晴れ")],
    }
    audio = make_audio("webm", tmp_path)

    # 実行: 「会議」のジョブと、プリセットが空のジョブを 1 件ずつ積む
    meeting_id = stack.submit_audio(audio, glossary_preset="会議")
    assert stack.wait_for_job(meeting_id, "done")
    default_id = stack.submit_audio(audio)
    assert stack.wait_for_job(default_id, "done")

    # 検証
    assert stack.get_job(meeting_id).json()["text"] == "今日は会議の晴れ"
    assert stack.get_job(default_id).json()["text"] == "今日は既定の晴れ"
    assert stack.web.settings.active_glossary_preset == "既定"


def test_normal_when_segment_start_late(stack: Stack, tmp_path: Path) -> None:
    """直前に始まった話し声へ行の始まりを合わせ、前の行が始まりにした話し声へは合わせない（正常系）。"""
    # 準備: 1 つ目と 2 つ目の区間は 1 つ目の話し声の末尾、3 つ目の区間は短い途切れを持つ話し声の中で始まる
    stack.engine.segments = ["一つ目", "二つ目", "三つ目"]
    stack.engine.starts = [1.3, 1.35, 3.8]
    stack.line_vad.phases = _speech_phases((1.0, 1.4), (2.5, 3.4), (3.45, 5.0))
    job_id = stack.submit_audio(make_audio("webm", tmp_path, seconds=5.0))

    # 実行
    assert stack.wait_for_job(job_id, "done")

    # 検証: 3 行目は区間の始まりのまま（途切れの後の 3.45 秒へ合わせない）
    lines = stack.get_job(job_id).json()["lines"]
    assert [line["text"] for line in lines] == ["一つ目", "二つ目", "三つ目"]
    assert [line["start_sec"] for line in lines] == [
        pytest.approx(1.0, abs=WINDOW_SEC),
        pytest.approx(2.5, abs=WINDOW_SEC),
        pytest.approx(3.8),
    ]


def test_normal_when_diarize_and_line_breaks(stack: Stack, tmp_path: Path) -> None:
    """話者の変わり目と無音の位置で音声を区切ってから起こし、話者のラベルと改行を付けて補正する（正常系）。"""
    # 準備: 話者は A・B・A、無音は 1.5〜2.7 秒、区切った音声ごとに文を返し、用語集は文の言葉とラベルの言葉を置き換える行を持つ
    # 行の始まりを合わせる話し声は、話者の変わり目（4.0 秒）の直前に短い話し声（3.7〜4.0 秒）を持つ
    diarizer = FakeDiarizer([THREE_TURNS])
    stack.diarization.diarize = diarizer
    stack.split_vad.phases = SILENCE_AT_1_5_SEC
    stack.split_vad.tail = 1.0
    stack.line_vad.phases = _speech_phases(
        (0.3, 1.5), (2.7, 3.4), (3.7, 4.0), (4.3, 7.9), (8.2, 11.8)
    )
    stack.engine.responses = [["今日は晴れ"], ["です"], ["話者の発言"], ["ありがとう"]]
    stack.web.glossary = [
        GlossaryEntry(wrong="晴れ", right="快晴"),
        GlossaryEntry(wrong="話者", right="発言者"),
    ]
    progress_seen: list[float] = []

    def hook(audio_path: Path, on_progress: Callable[[float, float], None]) -> None:
        progress_seen.append(next(iter(stack.web_queue.jobs.values())).progress)

    stack.engine.hook = hook
    job_id = stack.submit_audio(
        make_audio("webm", tmp_path, seconds=12.0), options={"diarize": True, "line_breaks": True}
    )

    # 実行
    assert stack.wait_for_job(job_id, "done")

    # 検証: A の行は無音の位置で改行し、ラベルは置き換えず、区切った音声 4 つを 1 つずつ起こした
    body = stack.get_job(job_id).json()
    assert body["text"] == "話者A: 今日は快晴\nです\n話者B: 発言者の発言\n話者A: ありがとう"
    assert len(diarizer.audio_paths) == 1
    assert len(stack.engine.audio_paths) == 4
    assert progress_seen == [0.0, 0.25, 0.5, 0.75]
    assert body["progress"] == 1.0
    assert [path.exists() for path in [*diarizer.audio_paths, *stack.engine.audio_paths]] == [
        False
    ] * 5
    # 行の始まりは、行の最初の区切った音声の始まりの後の話し声の始まり。話者B の行を、直前の話者A の短い話し声（3.7 秒）へ合わせない
    starts = [line["start_sec"] for line in body["lines"]]
    assert [line["text"] for line in body["lines"]] == body["text"].split("\n")
    assert starts == pytest.approx([0.3, 2.7, 4.3, 8.2], abs=WINDOW_SEC)


def test_normal_when_line_breaks_only(stack: Stack, tmp_path: Path) -> None:
    """話者分離ワーカーを使用せず、無音の位置だけで区切って改行する（正常系）。"""
    # 準備
    diarizer = FakeDiarizer([THREE_TURNS])
    stack.diarization.diarize = diarizer
    stack.split_vad.phases = SILENCE_AT_1_5_SEC
    stack.split_vad.tail = 1.0
    stack.engine.responses = [["今日は晴れ"], ["です"]]
    job_id = stack.submit_audio(
        make_audio("webm", tmp_path, seconds=12.0), options={"line_breaks": True}
    )

    # 実行
    assert stack.wait_for_job(job_id, "done")

    # 検証
    assert stack.get_job(job_id).json()["text"] == "今日は晴れ\nです"
    assert diarizer.audio_paths == []


def test_normal_when_empty(stack: Stack, tmp_path: Path) -> None:
    """話し声の無い音声を、失敗にせず空の結果で終える（正常系）。"""
    # 準備
    stack.engine.segments = []
    stack.web.glossary = [GlossaryEntry(wrong="晴れ", right="快晴")]
    job_id = stack.submit_audio(make_audio("webm", tmp_path))

    # 実行
    assert stack.wait_for_job(job_id, "done")

    # 検証
    body = cast("dict[str, object]", stack.get_job(job_id).json())
    assert body["progress"] == 1.0
    assert body["text"] == ""
    assert body["lines"] == []
    assert body["error"] is None
    audio_files = [path for path in _history_files(stack) if path.suffix == ".webm"]
    assert len(audio_files) == 1
    assert audio_files[0].with_suffix(".txt").read_text(encoding="utf-8") == ""


def test_normal_when_edge_phrases_removed_all(edge_phrase_stack: Stack, tmp_path: Path) -> None:
    """文頭・文末の文言の削除で全ての行が消えた音声を、空の結果で終える（正常系）。"""
    # 準備
    edge_phrase_stack.engine.segments = ["ありがとうございました。"]
    edge_phrase_stack.web.glossary = [GlossaryEntry(wrong="晴れ", right="快晴")]
    job_id = edge_phrase_stack.submit_audio(make_audio("webm", tmp_path))

    # 実行
    assert edge_phrase_stack.wait_for_job(job_id, "done")

    # 検証
    body = cast("dict[str, object]", edge_phrase_stack.get_job(job_id).json())
    assert body["text"] == ""
    assert body["lines"] == []
    assert body["error"] is None


def test_normal_when_diarization_worker_crashed_once(
    stack: Stack,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    diarization_clients: list[DiarizationWorkerClient],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """分離の処理中に異常終了した話者分離ワーカーを 1 回だけ起動し直して、同じ音声を引き渡し直す（正常系）。"""
    # 準備: 最初の分離で異常終了し、起動し直した後は A・B を返すワーカー
    caplog.set_level(logging.INFO)
    worker = use_fake_diarization_worker(tmp_path, monkeypatch, "crash_once")
    _use_worker_client(stack, tmp_path, diarization_clients)
    stack.engine.responses = [["一人目の文"], ["二人目の文"]]
    job_id = stack.submit_audio(
        make_audio("webm", tmp_path, seconds=4.0), options={"diarize": True}
    )

    # 実行
    assert stack.wait_for_job(job_id, "done")

    # 検証
    assert stack.get_job(job_id).json()["text"] == "話者A: 一人目の文\n話者B: 二人目の文"
    assert len(worker.pids("start")) == 2
    assert "話者分離ワーカーが落ちたので再起動する" in caplog.text

    # 準備: 分離のたびに異常終了するワーカーを起動する窓口へ差し替える
    monkeypatch.setenv("VOICE_PASTE_FAKE_DIARIZATION_MODE", "crash_always")
    _use_worker_client(stack, tmp_path, diarization_clients)
    again_id = stack.submit_audio(
        make_audio("webm", tmp_path, seconds=4.0), options={"diarize": True}
    )

    # 実行
    assert stack.wait_for_job(again_id, "failed")

    # 検証: 起動し直したワーカーも異常終了したら、ジョブを failed にする
    assert "再送した話者分離ワーカーも異常終了した" in stack.get_job(again_id).json()["error"]
    assert len(worker.pids("start")) == 4


def test_error_when_diarization_model_load_failed(
    stack: Stack,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    diarization_clients: list[DiarizationWorkerClient],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """話者分離ワーカーがモデルを読み込めなかったジョブを failed にして、次のジョブへ進む（異常系）。"""
    # 準備: モデルの読み込みに失敗するワーカーで、話者分離を指定したジョブと指定しないジョブを積む
    caplog.set_level(logging.INFO)
    use_fake_diarization_worker(tmp_path, monkeypatch, "load_fail")
    _use_worker_client(stack, tmp_path, diarization_clients)
    stack.engine.segments = ["二件目の文"]
    audio = make_audio("webm", tmp_path)
    first_id = stack.submit_audio(audio, options={"diarize": True})
    second_id = stack.submit_audio(audio)

    # 実行
    assert stack.wait_for_job(first_id, "failed")
    assert stack.wait_for_job(second_id, "done")

    # 検証: 1 件目はエンジンへ引き渡さずに失敗し、2 件目は起こし終える
    first = stack.get_job(first_id).json()
    assert "話者分離のモデルを読み込めません" in first["error"]
    assert first["text"] is None
    assert len(stack.engine.audio_paths) == 1
    assert stack.get_job(second_id).json()["text"] == "二件目の文"
    assert any(first_id in line and "失敗" in line for line in caplog.text.splitlines())


def test_error_when_diarization_worker_unresponsive(
    stack: Stack,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    diarization_clients: list[DiarizationWorkerClient],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """結果のタイムアウトを過ぎた話者分離ワーカーを停止し、ジョブを failed にして、次に話者分離を指定したジョブで起動し直す（異常系）。"""
    # 準備: 最初の分離に応答しないワーカーで、話者分離を指定したジョブを 2 件積む
    caplog.set_level(logging.INFO)
    processes = record_processes(monkeypatch)
    worker = use_fake_diarization_worker(tmp_path, monkeypatch, "hang_once")
    _use_worker_client(stack, tmp_path, diarization_clients, result_timeout_sec=UNRESPONSIVE_SEC)
    stack.engine.responses = [["一人目の文"], ["二人目の文"]]
    audio = make_audio("webm", tmp_path, seconds=4.0)

    # 実行
    first_id = stack.submit_audio(audio, options={"diarize": True})
    second_id = stack.submit_audio(audio, options={"diarize": True})
    assert stack.wait_for_job(first_id, "failed")
    assert stack.wait_for_job(second_id, "done")

    # 検証: 1 件目は失敗し、理由に上限値と設定のキーが残る。起動し直したワーカーが受けたのは 2 件目だけ
    assert stack.get_job(first_id).json()["text"] is None
    assert any(
        first_id in line and f"0.5 秒（設定 {DIARIZATION_RESULT_KEY}）" in line
        for line in caplog.text.splitlines()
    )
    assert processes[0].poll() is not None
    first_pid, second_pid = worker.pids("start")
    assert worker.pids("diarize") == [first_pid, second_pid]
    assert stack.get_job(second_id).json()["text"] == "話者A: 一人目の文\n話者B: 二人目の文"
