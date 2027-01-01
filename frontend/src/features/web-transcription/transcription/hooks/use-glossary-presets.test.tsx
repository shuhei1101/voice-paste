import { waitFor } from "@testing-library/react";

import { ApiError, fetchGlossaryPresets } from "@/shared/adapters/api-client";
import { renderHookWithProviders } from "@/testing/render";

import { initialState, useTranscriptionStore } from "../store";
import { useGlossaryPresets } from "./use-glossary-presets";

vi.mock("@/shared/adapters/api-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/adapters/api-client")>()),
  fetchGlossaryPresets: vi.fn(),
}));

beforeEach(() => {
  useTranscriptionStore.setState(initialState());
});

afterEach(() => {
  vi.clearAllMocks();
});

// 選択していたプリセットが一覧に無ければ、選択を「設定に従う」に戻して保存する（正常系）
test("test_use_glossary_presets_when_missing", async () => {
  // 準備
  localStorage.setItem("voice-paste.glossary_preset", "旧会議");
  useTranscriptionStore.setState({ selectedPreset: "旧会議" });
  vi.mocked(fetchGlossaryPresets).mockResolvedValue({ presets: ["会議"], active: "会議" });

  // 実行
  renderHookWithProviders(() => useGlossaryPresets());

  // 検証
  await waitFor(() => {
    expect(useTranscriptionStore.getState().selectedPreset).toBe("");
  });
  expect(localStorage.getItem("voice-paste.glossary_preset")).toBe("");
});

// 一覧の取得に失敗しても、選択していたプリセットを変更しない（異常系）
test("test_use_glossary_presets_when_failed", async () => {
  // 準備
  useTranscriptionStore.setState({ selectedPreset: "会議" });
  vi.mocked(fetchGlossaryPresets).mockRejectedValue(new ApiError(500));

  // 実行
  const { result } = renderHookWithProviders(() => useGlossaryPresets());

  // 検証
  await waitFor(() => {
    expect(result.current.isError).toBe(true);
  });
  expect(useTranscriptionStore.getState().selectedPreset).toBe("会議");
});
