import { readStorage, writeStorage } from "./browser-storage";

const log = vi.hoisted(() => ({ debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() }));
vi.mock("@/shared/lib/logger", () => ({ logger: { ...log, create: () => log } }));

afterEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

describe("readStorage", () => {
  // ストレージの読み取りで例外が発生したら null を返却する（異常系）
  test("test_read_storage_when_throws", () => {
    // 準備
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("denied", "SecurityError");
    });

    // 実行・検証
    expect(readStorage("k")).toBeNull();
  });
});

describe("writeStorage", () => {
  // 書き込んだ値を読み取れる（正常系）
  test("test_write_storage", () => {
    // 実行
    writeStorage("k", "1");

    // 検証
    expect(readStorage("k")).toBe("1");
  });

  // 容量の超過で書き込めなくても例外を送出せず、警告をログに残す（異常系）
  test("test_write_storage_when_quota_exceeded", () => {
    // 準備
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });

    // 実行・検証
    expect(() => {
      writeStorage("k", "1");
    }).not.toThrow();
    expect(log.warn).toHaveBeenCalledTimes(1);
  });
});
