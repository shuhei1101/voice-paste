import { useQuery } from "@tanstack/react-query";
import { waitFor } from "@testing-library/react";

import { fetchEngine, fetchGlossaryPresets } from "@/shared/adapters/api-client";
import { renderHookWithProviders } from "@/testing/render";

import { engineQueryOptions, glossaryPresetsQueryOptions, invalidateGlossaryPresets } from "./queries";

vi.mock("@/shared/adapters/api-client", () => ({
  fetchGlossaryPresets: vi.fn(),
  fetchEngine: vi.fn(),
}));

beforeEach(() => {
  vi.mocked(fetchGlossaryPresets).mockResolvedValue({ presets: ["会議"], active: "会議" });
  vi.mocked(fetchEngine).mockResolvedValue({
    engine: "haas",
    model: "m",
    supports_diarize: true,
    supports_line_breaks: false,
  });
});

afterEach(() => {
  vi.clearAllMocks();
});

// 用語集のプリセットの一覧を 1 回取得して返却する（正常系）
test("test_glossary_presets_query_options", async () => {
  // 実行
  const { result } = renderHookWithProviders(() => useQuery(glossaryPresetsQueryOptions()));

  // 検証
  await waitFor(() => {
    expect(result.current.data).toEqual({ presets: ["会議"], active: "会議" });
  });
  expect(fetchGlossaryPresets).toHaveBeenCalledTimes(1);
});

// エンジンの情報を取得して返却する（正常系）
test("test_engine_query_options", async () => {
  // 実行
  const { result } = renderHookWithProviders(() => useQuery(engineQueryOptions()));

  // 検証
  await waitFor(() => {
    expect(result.current.data?.supports_diarize).toBe(true);
  });
});

// 無効化したら、用語集のプリセットの一覧を再取得する（正常系）
test("test_invalidate_glossary_presets", async () => {
  // 準備
  const { result, queryClient } = renderHookWithProviders(() => useQuery(glossaryPresetsQueryOptions()));
  await waitFor(() => {
    expect(result.current.isSuccess).toBe(true);
  });

  // 実行
  await invalidateGlossaryPresets(queryClient);

  // 検証
  await waitFor(() => {
    expect(fetchGlossaryPresets).toHaveBeenCalledTimes(2);
  });
});
