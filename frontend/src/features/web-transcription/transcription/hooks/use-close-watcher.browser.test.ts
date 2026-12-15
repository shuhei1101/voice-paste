import { renderHook } from "@testing-library/react";
import { userEvent } from "vitest/browser";

import { useCloseWatcher } from "./use-close-watcher";

test("test_use_close_watcher", async () => {
  const onClose = vi.fn();
  const { result } = renderHook(() => useCloseWatcher(true, onClose));

  await userEvent.keyboard("{Escape}");

  await vi.waitFor(() => {
    expect(onClose).toHaveBeenCalledTimes(1);
  });
  expect(result.current).toBe(true);
});

test("test_use_close_watcher_when_closed", async () => {
  const onClose = vi.fn();
  renderHook(() => useCloseWatcher(false, onClose));

  await userEvent.keyboard("{Escape}");
  await new Promise((resolve) => setTimeout(resolve, 50));

  expect(onClose).not.toHaveBeenCalled();
});
