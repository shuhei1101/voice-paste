import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { renderWithProviders } from "@/testing/render";

import { COPY_FAILED_TEXT } from "../constants";
import type { ResultEntry } from "../store";
import { ResultItem } from "./result-item";

const log = vi.hoisted(() => ({ debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() }));
vi.mock("@/shared/lib/logger", () => ({ logger: { ...log, create: () => log } }));

function entry(patch: Partial<ResultEntry>): ResultEntry {
  return {
    jobId: "j1",
    state: "done",
    source: "a.mp3",
    durationSec: null,
    sentAt: "2026-03-01T15:04:05.000Z",
    text: "こんにちは",
    progress: 0,
    reportsProgress: false,
    error: null,
    ...patch,
  };
}

function element(container: HTMLElement, id: string): HTMLElement | null {
  return container.querySelector(`[data-element="${id}"]`);
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

// 進捗を報告するエンジンの文字起こし中は、進捗の割合とバーを表示する（正常系）
test("test_result_item_when_running", () => {
  // 実行
  const { container } = renderWithProviders(
    <ResultItem entry={entry({ state: "running", text: null, reportsProgress: true, progress: 30 })} position={1} onDelete={vi.fn()} />,
  );

  // 検証
  const status = element(container, "result_status");
  expect(status).toHaveTextContent("文字起こし中");
  expect(status).toHaveTextContent("30%");
  expect(element(container, "result_progress")).not.toBeNull();
});

// 進捗を報告しないエンジンの文字起こし中は、進捗の割合とバーを表示しない（正常系）
test("test_result_item_when_running_without_progress", () => {
  // 実行
  const { container } = renderWithProviders(
    <ResultItem entry={entry({ state: "running", text: null, reportsProgress: false, progress: 30 })} position={1} onDelete={vi.fn()} />,
  );

  // 検証
  expect(element(container, "result_status")?.textContent).not.toContain("%");
  expect(element(container, "result_progress")).toBeNull();
});

// 「コピー」で起こした文字をクリップボードへ書き込み、コピーの完了を表示する（正常系）
test("test_result_item_copy", async () => {
  // 準備
  const user = userEvent.setup();
  const writeText = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue(undefined);
  renderWithProviders(<ResultItem entry={entry({})} position={1} onDelete={vi.fn()} />);

  // 実行
  await user.click(screen.getByRole("button", { name: /コピー/ }));

  // 検証
  expect(writeText).toHaveBeenCalledWith("こんにちは");
  expect(await screen.findByText("コピーしました")).toBeInTheDocument();
});

// クリップボードへの書き込みを拒否されたら、コピーのボタンの下にエラーを表示する（異常系）
test("test_result_item_copy_when_denied", async () => {
  // 準備
  const user = userEvent.setup();
  vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new DOMException("denied", "NotAllowedError"));
  const { container } = renderWithProviders(<ResultItem entry={entry({})} position={1} onDelete={vi.fn()} />);

  // 実行
  await user.click(screen.getByRole("button", { name: /コピー/ }));

  // 検証
  const error = await screen.findByRole("alert");
  expect(error).toHaveTextContent(COPY_FAILED_TEXT);
  expect(error).toBe(element(container, "copy_error"));
  expect(error.previousElementSibling).toContainElement(element(container, "copy_button"));
});

// 失敗の後にもう一度コピーすると、失敗のメッセージが消える（正常系）
test("test_result_item_copy_after_denied", async () => {
  // 準備
  const user = userEvent.setup();
  vi.spyOn(navigator.clipboard, "writeText")
    .mockRejectedValueOnce(new DOMException("denied", "NotAllowedError"))
    .mockResolvedValueOnce(undefined);
  const { container } = renderWithProviders(<ResultItem entry={entry({})} position={1} onDelete={vi.fn()} />);
  await user.click(screen.getByRole("button", { name: /コピー/ }));
  await screen.findByRole("alert");
  // 実行
  await user.click(screen.getByRole("button", { name: /コピー/ }));
  // 検証
  expect(await screen.findByText("コピーしました")).toBeInTheDocument();
  expect(element(container, "copy_error")).toBeNull();
});

// 文字起こしに失敗した結果は、失敗の詳細を表示し、コピーのボタンを表示しない（異常系）
test("test_result_item_when_failed", () => {
  // 実行
  const { container } = renderWithProviders(
    <ResultItem entry={entry({ state: "failed", text: null, error: "CUDA out of memory" })} position={1} onDelete={vi.fn()} />,
  );

  // 検証
  expect(element(container, "result_status")).toHaveTextContent("文字起こし失敗");
  expect(element(container, "result_detail")).toHaveTextContent("詳細: CUDA out of memory");
  expect(screen.queryByRole("button", { name: /コピー/ })).toBeNull();
});

// 起こした文字が空なら「文字なし」と表示する（正常系）
test("test_result_item_when_empty_text", () => {
  // 実行
  const { container } = renderWithProviders(<ResultItem entry={entry({ text: "" })} position={1} onDelete={vi.fn()} />);

  // 検証
  expect(element(container, "result_text")).toHaveTextContent("文字なし");
});

// 起こした文字の領域に読み上げ名を付ける（正常系）
test("test_result_item_region_name", () => {
  // 実行
  const { container } = renderWithProviders(<ResultItem entry={entry({})} position={2} onDelete={vi.fn()} />);
  // 検証
  expect(screen.getByRole("region", { name: "2 件目の起こした文字" })).toContainElement(element(container, "result_text"));
});
