import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { renderWithProviders } from "@/testing/render";

import { initialState, type ResultEntry, useTranscriptionStore } from "../store";
import { ResultsSection } from "./results-section";

function entry(jobId: string, text: string): ResultEntry {
  return {
    jobId,
    state: "done",
    source: "a.mp3",
    durationSec: null,
    sentAt: "2026-03-01T15:04:05.000Z",
    text,
    progress: 1,
    reportsProgress: false,
    error: null,
  };
}

beforeEach(() => {
  useTranscriptionStore.setState(initialState());
});

// 結果が無ければ、0 件と保存の上限を表示し、一覧を表示しない（正常系）
test("test_results_section_when_empty", () => {
  // 実行
  renderWithProviders(<ResultsSection />);

  // 検証
  expect(screen.getByText("結果 0 件")).toBeInTheDocument();
  expect(screen.getByText("最大 10 件・保存 7 日")).toBeInTheDocument();
  expect(screen.queryByRole("list")).toBeNull();
});

// 結果の件数と、件数分の一覧を表示する（正常系）
test("test_results_section", () => {
  // 準備
  useTranscriptionStore.setState({ results: [entry("j1", "一つ目"), entry("j2", "二つ目")] });

  // 実行
  renderWithProviders(<ResultsSection />);

  // 検証
  expect(screen.getByText("2 件・最大 10 件・保存 7 日")).toBeInTheDocument();
  expect(screen.getAllByRole("listitem")).toHaveLength(2);
});

// 領域の読み上げ名を結果ごとに変える（正常系）
test("test_results_section_region_names", () => {
  // 準備
  useTranscriptionStore.setState({
    results: [entry("j1", "一つ目"), { ...entry("j2", ""), state: "running", text: null }, entry("j3", "三つ目")],
  });
  // 実行
  renderWithProviders(<ResultsSection />);
  // 検証
  const regions = screen.getAllByRole("region", { name: /件目の起こした文字$/ });
  expect(regions).toHaveLength(2);
  expect(regions[0]).toHaveAccessibleName("1 件目の起こした文字");
  expect(regions[1]).toHaveAccessibleName("3 件目の起こした文字");
});

// 確認で削除を選択したら、対象の結果のみを削除してダイアログを閉じる（正常系）
test("test_results_section_delete", async () => {
  // 準備
  useTranscriptionStore.setState({ results: [entry("j1", "一つ目"), entry("j2", "二つ目")] });
  const user = userEvent.setup();
  renderWithProviders(<ResultsSection />);

  // 実行
  const [firstDelete] = screen.getAllByRole("button", { name: "この結果を削除" });
  await user.click(firstDelete as HTMLElement);
  await screen.findByRole("dialog", { name: "結果を削除しますか" });
  await user.click(screen.getByRole("button", { name: "削除" }));

  // 検証
  expect(useTranscriptionStore.getState().results.map((r) => r.jobId)).toEqual(["j2"]);
  await waitFor(() => {
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
