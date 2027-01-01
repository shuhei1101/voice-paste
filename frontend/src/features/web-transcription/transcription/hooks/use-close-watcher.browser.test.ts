import { renderHook } from "@testing-library/react";
import { userEvent } from "vitest/browser";

import { useCloseWatcher } from "./use-close-watcher";

// ファイルを切り替えた直後の Esc のキー入力が、前のファイルの frame の取り外しと重なって「Frame was detached」で落ちることがある（Vitest の frame の入れ替えによる）
// 開いている間の Esc で閉じる処理を 1 回呼び、CloseWatcher に対応していることを返却する（正常系）
test("test_use_close_watcher", { retry: 2 }, async () => {
  const onClose = vi.fn();
  const { result } = renderHook(() => useCloseWatcher(true, onClose));

  await userEvent.keyboard("{Escape}");

  await vi.waitFor(() => {
    expect(onClose).toHaveBeenCalledTimes(1);
  });
  expect(result.current).toBe(true);
});

// 閉じている間は、Esc を押しても閉じる処理を呼ばない（正常系）
test("test_use_close_watcher_when_closed", async () => {
  const onClose = vi.fn();
  renderHook(() => useCloseWatcher(false, onClose));

  await userEvent.keyboard("{Escape}");
  await new Promise((resolve) => setTimeout(resolve, 50));

  expect(onClose).not.toHaveBeenCalled();
});
