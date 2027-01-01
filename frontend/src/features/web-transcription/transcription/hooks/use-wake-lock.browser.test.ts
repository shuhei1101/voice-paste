import { renderHook } from "@testing-library/react";

import { useWakeLock } from "./use-wake-lock";

const log = vi.hoisted(() => ({ debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() }));
vi.mock("@/shared/lib/logger", () => ({ logger: { ...log, create: () => log } }));

function fakeSentinel() {
  const release = vi.fn().mockResolvedValue(undefined);
  const sentinel = {
    released: false,
    type: "screen",
    release,
    onrelease: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  } as unknown as WakeLockSentinel;
  return { sentinel, release };
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

// 有効な間は画面の消灯を防止し、無効になったら解除する（正常系）
test("test_use_wake_lock", async () => {
  // 準備
  const { sentinel, release } = fakeSentinel();
  const request = vi.spyOn(navigator.wakeLock, "request").mockResolvedValue(sentinel);
  const { rerender } = renderHook(({ active }) => {
    useWakeLock(active);
  }, { initialProps: { active: true } });
  await vi.waitFor(() => {
    expect(request).toHaveBeenCalledTimes(1);
  });

  // 実行
  rerender({ active: false });

  // 検証
  await vi.waitFor(() => {
    expect(release).toHaveBeenCalledTimes(1);
  });
  expect(request).toHaveBeenCalledWith("screen");
});

// 消灯の防止を拒否されても例外を送出せず、警告をログに残す（異常系）
test("test_use_wake_lock_when_denied", async () => {
  // 準備
  vi.spyOn(navigator.wakeLock, "request").mockRejectedValue(new DOMException("denied", "NotAllowedError"));

  // 実行・検証
  expect(() => renderHook(() => {
    useWakeLock(true);
  })).not.toThrow();

  await vi.waitFor(() => {
    expect(log.warn).toHaveBeenCalledTimes(1);
  });
});

// 無効なら消灯の防止を要求しない（正常系）
test("test_use_wake_lock_when_inactive", async () => {
  // 準備
  const request = vi.spyOn(navigator.wakeLock, "request");

  // 実行
  renderHook(() => {
    useWakeLock(false);
  });
  await new Promise((resolve) => setTimeout(resolve, 50));

  // 検証
  expect(request).not.toHaveBeenCalled();
});
