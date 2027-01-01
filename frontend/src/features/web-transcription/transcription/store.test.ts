import { saveKeptAudio, type KeptAudio } from "@/shared/adapters/kept-audio-db";

import type { ResultEntry } from "./store";
import { initialState, useTranscriptionStore } from "./store";

vi.mock("@/shared/adapters/kept-audio-db", () => ({
  loadKeptAudio: vi.fn().mockResolvedValue(null),
  saveKeptAudio: vi.fn().mockResolvedValue(undefined),
  deleteKeptAudio: vi.fn().mockResolvedValue(undefined),
}));

function entry(jobId: string, state: ResultEntry["state"] = "queued"): ResultEntry {
  return {
    jobId,
    state,
    source: "a.mp3",
    durationSec: null,
    sentAt: "2026-03-01T15:04:05.000Z",
    text: null,
    progress: 0,
    reportsProgress: false,
    error: null,
  };
}

function kept(state: KeptAudio["state"], jobId: string | null): KeptAudio {
  return {
    blob: new Blob(["x"]),
    mime_type: "audio/webm",
    recorded_at: "2026-03-01T15:04:05.000Z",
    duration_sec: 3,
    size_bytes: 1,
    state,
    job_id: jobId,
  };
}

function storedResults(): { job_id: string; state: string }[] {
  return JSON.parse(localStorage.getItem("voice-paste.results") ?? "[]") as { job_id: string; state: string }[];
}

beforeEach(() => {
  useTranscriptionStore.setState(initialState());
  vi.clearAllMocks();
});

// 選択したプリセットをストアと端末に保存する（正常系）
test("test_select_preset", () => {
  // 実行
  useTranscriptionStore.getState().selectPreset("会議");

  // 検証
  expect(useTranscriptionStore.getState().selectedPreset).toBe("会議");
  expect(localStorage.getItem("voice-paste.glossary_preset")).toBe("会議");
});

// 話者分離の無効を端末に「0」で保存する（正常系）
test("test_set_diarize", () => {
  // 実行
  useTranscriptionStore.getState().setDiarize(false);

  // 検証
  expect(localStorage.getItem("voice-paste.diarize")).toBe("0");
});

// 画面を暗くしない設定の有効を端末に「1」で保存する（正常系）
test("test_set_keep_screen_on", () => {
  // 実行
  useTranscriptionStore.getState().setKeepScreenOn(true);

  // 検証
  expect(localStorage.getItem("voice-paste.keep_screen_on")).toBe("1");
});

// 端末内の音声の状態を、ストアと端末の両方で更新する（正常系）
test("test_update_kept", async () => {
  // 準備
  useTranscriptionStore.setState({ kept: kept("sending", null) });

  // 実行
  await useTranscriptionStore.getState().updateKept({ state: "sent", job_id: "j1" });

  // 検証
  expect(useTranscriptionStore.getState().kept?.state).toBe("sent");
  expect(saveKeptAudio).toHaveBeenCalledWith(expect.objectContaining({ state: "sent", job_id: "j1" }));
});

// 上限の 10 件で結果を追加したら、先頭に待機中で追加し、最も古い結果を削除する（正常系）
test("test_add_result_when_full", () => {
  // 準備
  const results = Array.from({ length: 10 }, (_, i) => entry(`j${String(i)}`));
  useTranscriptionStore.setState({ results });

  // 実行
  useTranscriptionStore.getState().addResult({ jobId: "new", source: "b.mp3", durationSec: null });

  // 検証
  const after = useTranscriptionStore.getState().results;
  expect(after).toHaveLength(10);
  expect(after[0]?.jobId).toBe("new");
  expect(after[0]?.state).toBe("queued");
  expect(after.map((r) => r.jobId)).not.toContain("j9");
});

// 完了した結果の状態と起こした文字を、ストアと端末に保存する（正常系）
test("test_apply_job_status_when_done", async () => {
  // 準備
  useTranscriptionStore.setState({ results: [entry("j1")] });

  // 実行
  await useTranscriptionStore.getState().applyJobStatus("j1", {
    kind: "found",
    job: { job_id: "j1", state: "done", progress: 1, reports_progress: false, text: "こんにちは", error: null },
  });

  // 検証
  const [result] = useTranscriptionStore.getState().results;
  expect(result?.state).toBe("done");
  expect(result?.text).toBe("こんにちは");
  expect(storedResults()).toEqual([expect.objectContaining({ job_id: "j1", state: "done", text: "こんにちは" })]);
});

// 失敗した結果は端末に保存せず、送信元の音声を文字起こし前に戻す（異常系）
test("test_apply_job_status_when_failed", async () => {
  // 準備
  useTranscriptionStore.setState({ results: [entry("j1", "running")], kept: kept("sent", "j1") });

  // 実行
  await useTranscriptionStore.getState().applyJobStatus("j1", {
    kind: "found",
    job: { job_id: "j1", state: "failed", progress: 0, reports_progress: false, text: null, error: "x" },
  });

  // 検証
  expect(useTranscriptionStore.getState().kept?.state).toBe("not_transcribed");
  expect(storedResults().map((r) => r.job_id)).not.toContain("j1");
});

// サーバーに無いジョブは、結果消失の状態にする（異常系）
test("test_apply_job_status_when_not_found", async () => {
  // 準備
  useTranscriptionStore.setState({ results: [entry("j1")] });

  // 実行
  await useTranscriptionStore.getState().applyJobStatus("j1", { kind: "not_found" });

  // 検証
  expect(useTranscriptionStore.getState().results[0]?.state).toBe("not_found");
});

// 指定した結果のみを、ストアと端末から削除する（正常系）
test("test_remove_result", () => {
  // 準備
  useTranscriptionStore.setState({ results: [entry("j1"), entry("j2")] });

  // 実行
  useTranscriptionStore.getState().removeResult("j1");

  // 検証
  expect(useTranscriptionStore.getState().results.map((r) => r.jobId)).toEqual(["j2"]);
  expect(storedResults()).toHaveLength(1);
});
