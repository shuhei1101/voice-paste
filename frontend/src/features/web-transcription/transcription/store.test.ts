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

test("test_select_preset", () => {
  useTranscriptionStore.getState().selectPreset("会議");

  expect(useTranscriptionStore.getState().selectedPreset).toBe("会議");
  expect(localStorage.getItem("voice-paste.glossary_preset")).toBe("会議");
});

test("test_set_diarize", () => {
  useTranscriptionStore.getState().setDiarize(false);

  expect(localStorage.getItem("voice-paste.diarize")).toBe("0");
});

test("test_set_keep_screen_on", () => {
  useTranscriptionStore.getState().setKeepScreenOn(true);

  expect(localStorage.getItem("voice-paste.keep_screen_on")).toBe("1");
});

test("test_update_kept", async () => {
  useTranscriptionStore.setState({ kept: kept("sending", null) });

  await useTranscriptionStore.getState().updateKept({ state: "sent", job_id: "j1" });

  expect(useTranscriptionStore.getState().kept?.state).toBe("sent");
  expect(saveKeptAudio).toHaveBeenCalledWith(expect.objectContaining({ state: "sent", job_id: "j1" }));
});

test("test_add_result_when_full", () => {
  const results = Array.from({ length: 10 }, (_, i) => entry(`j${String(i)}`));
  useTranscriptionStore.setState({ results });

  useTranscriptionStore.getState().addResult({ jobId: "new", source: "b.mp3", durationSec: null });

  const after = useTranscriptionStore.getState().results;
  expect(after).toHaveLength(10);
  expect(after[0]?.jobId).toBe("new");
  expect(after[0]?.state).toBe("queued");
  expect(after.map((r) => r.jobId)).not.toContain("j9");
});

test("test_apply_job_status_when_done", async () => {
  useTranscriptionStore.setState({ results: [entry("j1")] });

  await useTranscriptionStore.getState().applyJobStatus("j1", {
    kind: "found",
    job: { job_id: "j1", state: "done", progress: 1, reports_progress: false, text: "こんにちは", error: null },
  });

  const [result] = useTranscriptionStore.getState().results;
  expect(result?.state).toBe("done");
  expect(result?.text).toBe("こんにちは");
  expect(storedResults()).toEqual([expect.objectContaining({ job_id: "j1", state: "done", text: "こんにちは" })]);
});

test("test_apply_job_status_when_failed", async () => {
  useTranscriptionStore.setState({ results: [entry("j1", "running")], kept: kept("sent", "j1") });

  await useTranscriptionStore.getState().applyJobStatus("j1", {
    kind: "found",
    job: { job_id: "j1", state: "failed", progress: 0, reports_progress: false, text: null, error: "x" },
  });

  expect(useTranscriptionStore.getState().kept?.state).toBe("not_transcribed");
  expect(storedResults().map((r) => r.job_id)).not.toContain("j1");
});

test("test_apply_job_status_when_not_found", async () => {
  useTranscriptionStore.setState({ results: [entry("j1")] });

  await useTranscriptionStore.getState().applyJobStatus("j1", { kind: "not_found" });

  expect(useTranscriptionStore.getState().results[0]?.state).toBe("not_found");
});

test("test_remove_result", () => {
  useTranscriptionStore.setState({ results: [entry("j1"), entry("j2")] });

  useTranscriptionStore.getState().removeResult("j1");

  expect(useTranscriptionStore.getState().results.map((r) => r.jobId)).toEqual(["j2"]);
  expect(storedResults()).toHaveLength(1);
});
