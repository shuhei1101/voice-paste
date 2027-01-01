import { useQuery } from "@tanstack/react-query";
import { act, waitFor } from "@testing-library/react";

import { fetchEngine, fetchGlossaryPresets, uploadAudio } from "@/shared/adapters/api-client";
import type { KeptAudio } from "@/shared/adapters/kept-audio-db";
import { renderHookWithProviders } from "@/testing/render";

import { BODY_LIMIT_BYTES } from "../constants";
import { engineQueryOptions, glossaryPresetsQueryOptions } from "../queries";
import { initialState, type ResultEntry, useTranscriptionStore } from "../store";
import { useSendAudio } from "./use-send-audio";

vi.mock("@/shared/adapters/api-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/adapters/api-client")>()),
  fetchGlossaryPresets: vi.fn(),
  fetchEngine: vi.fn(),
  uploadAudio: vi.fn(),
}));
vi.mock("@/shared/adapters/kept-audio-db", () => ({
  loadKeptAudio: vi.fn().mockResolvedValue(null),
  saveKeptAudio: vi.fn().mockResolvedValue(undefined),
  deleteKeptAudio: vi.fn().mockResolvedValue(undefined),
}));

const recorded = { blob: new Blob(["x"], { type: "audio/webm" }), mimeType: "audio/webm;codecs=opus", durationSec: 3 };

/** 送信のフックと、プリセットの一覧・エンジンの情報のクエリを一緒に描画する（無効化で取得し直すことを確認するため） */
function renderSendAudio() {
  return renderHookWithProviders(() => {
    const presets = useQuery(glossaryPresetsQueryOptions());
    const engine = useQuery(engineQueryOptions());
    return { send: useSendAudio(), presets, engine };
  });
}

async function renderReady() {
  const rendered = renderSendAudio();
  await waitFor(() => {
    expect(rendered.result.current.presets.isSuccess && rendered.result.current.engine.isSuccess).toBe(true);
  });
  return rendered;
}

function upload(status: number, jobId: string | null, text = "") {
  vi.mocked(uploadAudio).mockResolvedValue({ status, jobId, text });
}

beforeEach(() => {
  useTranscriptionStore.setState(initialState());
  vi.mocked(fetchGlossaryPresets).mockResolvedValue({ presets: ["会議"], active: "会議" });
  vi.mocked(fetchEngine).mockResolvedValue({
    engine: "haas",
    model: "m",
    supports_diarize: true,
    supports_line_breaks: true,
  });
});

afterEach(() => {
  vi.clearAllMocks();
});

// ファイルの送信を受け付けられたら、結果を追加して送信中の状態を解除する（正常系）
test("test_use_send_audio_send_file", async () => {
  // 準備
  upload(202, "j1");
  const { result } = await renderReady();

  // 実行
  await act(() => result.current.send.sendFile(new File(["x"], "a.mp3", { type: "audio/mpeg" })));

  // 検証
  const state = useTranscriptionStore.getState();
  expect(state.results[0]).toMatchObject({ jobId: "j1", source: "a.mp3" });
  expect(state.fileSending).toBeNull();
});

// 上限に達する大きさのファイルは、送信せずにエラーを表示する（異常系）
test("test_use_send_audio_send_file_when_too_large", async () => {
  // 準備
  const file = new File(["x"], "big.wav", { type: "audio/wav" });
  Object.defineProperty(file, "size", { value: BODY_LIMIT_BYTES });
  const { result } = await renderReady();

  // 実行
  await act(() => result.current.send.sendFile(file));

  // 検証
  expect(uploadAudio).not.toHaveBeenCalled();
  expect(useTranscriptionStore.getState().sendError?.title).toBe("ファイルサイズ超過");
});

// プリセットが削除済みなら、音声を残して選択を「設定に従う」に戻し、一覧を再取得する（異常系）
test("test_use_send_audio_send_recorded_when_preset_not_found", async () => {
  // 準備
  useTranscriptionStore.setState({ selectedPreset: "会議" });
  upload(400, null);
  const { result } = await renderReady();

  // 実行
  await act(() => result.current.send.sendRecorded(recorded));

  // 検証
  const state = useTranscriptionStore.getState();
  expect(state.kept?.state).toBe("preset_not_found");
  expect(state.selectedPreset).toBe("");
  expect(state.presetNotFound?.name).toBe("会議");
  await waitFor(() => {
    expect(fetchGlossaryPresets).toHaveBeenCalledTimes(2);
  });
});

// エンジンが非対応のオプションなら、音声を残してエラーを表示し、エンジンの情報を再取得する（異常系）
test("test_use_send_audio_send_recorded_when_option_unsupported", async () => {
  // 準備
  useTranscriptionStore.setState({ diarize: true });
  upload(422, null, JSON.stringify({ detail: "diarize is not supported" }));
  const { result } = await renderReady();

  // 実行
  await act(() => result.current.send.sendRecorded(recorded));

  // 検証
  const state = useTranscriptionStore.getState();
  expect(state.kept?.state).toBe("option_unsupported");
  expect(state.sendError?.title).toBe("非対応のオプション");
  await waitFor(() => {
    expect(fetchEngine).toHaveBeenCalledTimes(2);
  });
});

// 録音の送信に失敗したら、送信失敗の状態で音声を残し、端末内に保存済みであることを表示する（異常系）
test("test_use_send_audio_send_recorded_when_failed", async () => {
  // 準備
  upload(0, null);
  const { result } = await renderReady();

  // 実行
  await act(() => result.current.send.sendRecorded(recorded));

  // 検証
  const state = useTranscriptionStore.getState();
  expect(state.kept?.state).toBe("send_failed");
  expect(state.sendError?.body).toContain("音声は端末内に保存済み。");
});

// 残っている音声の再送信を受け付けられたら、以前の結果を新規の結果に置き換える（正常系）
test("test_use_send_audio_resend_kept", async () => {
  // 準備
  const kept: KeptAudio = {
    blob: recorded.blob,
    mime_type: recorded.mimeType,
    recorded_at: "2026-03-01T15:04:05.000Z",
    duration_sec: 3,
    size_bytes: 1,
    state: "not_transcribed",
    job_id: "j0",
  };
  const failed: ResultEntry = {
    jobId: "j0",
    state: "failed",
    source: "画面録音",
    durationSec: 3,
    sentAt: "2026-03-01T15:04:05.000Z",
    text: null,
    progress: 0,
    reportsProgress: false,
    error: "x",
  };
  useTranscriptionStore.setState({ kept, results: [failed] });
  upload(202, "j1");
  const { result } = await renderReady();

  // 実行
  await act(() => result.current.send.resendKept());

  // 検証
  const state = useTranscriptionStore.getState();
  const jobIds = state.results.map((r) => r.jobId);
  expect(jobIds).not.toContain("j0");
  expect(jobIds).toContain("j1");
  expect(state.kept?.state).toBe("sent");
});
