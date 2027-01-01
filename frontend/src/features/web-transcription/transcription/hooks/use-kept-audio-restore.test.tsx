import { waitFor } from "@testing-library/react";

import { deleteKeptAudio, type KeptAudio, loadKeptAudio, saveKeptAudio } from "@/shared/adapters/kept-audio-db";
import { renderHookWithProviders } from "@/testing/render";

import { initialState, useTranscriptionStore } from "../store";
import { useKeptAudioRestore } from "./use-kept-audio-restore";

vi.mock("@/shared/adapters/kept-audio-db", () => ({
  loadKeptAudio: vi.fn(),
  saveKeptAudio: vi.fn().mockResolvedValue(undefined),
  deleteKeptAudio: vi.fn().mockResolvedValue(undefined),
}));

function kept(state: KeptAudio["state"], recordedAt: string): KeptAudio {
  return {
    blob: new Blob(["x"]),
    mime_type: "audio/webm",
    recorded_at: recordedAt,
    duration_sec: 3,
    size_bytes: 1,
    state,
    job_id: null,
  };
}

beforeEach(() => {
  useTranscriptionStore.setState(initialState());
});

afterEach(() => {
  vi.clearAllMocks();
});

// 送信中のまま残っていた音声は、送信失敗として復元して保存する（正常系）
test("test_use_kept_audio_restore_when_sending", async () => {
  // 準備
  vi.mocked(loadKeptAudio).mockResolvedValue(kept("sending", new Date().toISOString()));

  // 実行
  renderHookWithProviders(() => {
    useKeptAudioRestore();
  });

  // 検証
  await waitFor(() => {
    expect(useTranscriptionStore.getState().kept?.state).toBe("send_failed");
  });
  expect(saveKeptAudio).toHaveBeenCalledWith(expect.objectContaining({ state: "send_failed" }));
});

// 保存期間を過ぎた音声は、復元せずに削除する（正常系）
test("test_use_kept_audio_restore_when_expired", async () => {
  // 準備
  const eightDaysAgo = new Date(Date.now() - 8 * 24 * 60 * 60 * 1000).toISOString();
  vi.mocked(loadKeptAudio).mockResolvedValue(kept("sent", eightDaysAgo));

  // 実行
  renderHookWithProviders(() => {
    useKeptAudioRestore();
  });

  // 検証
  await waitFor(() => {
    expect(deleteKeptAudio).toHaveBeenCalledTimes(1);
  });
  expect(useTranscriptionStore.getState().kept).toBeNull();
});
