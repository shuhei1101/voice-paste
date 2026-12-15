import { readStorage, writeStorage } from "./browser-storage";

const log = vi.hoisted(() => ({ debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() }));
vi.mock("@/shared/lib/logger", () => ({ logger: { ...log, create: () => log } }));

afterEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

describe("readStorage", () => {
  test("test_read_storage_when_throws", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("denied", "SecurityError");
    });

    expect(readStorage("k")).toBeNull();
  });
});

describe("writeStorage", () => {
  test("test_write_storage", () => {
    writeStorage("k", "1");

    expect(readStorage("k")).toBe("1");
  });

  test("test_write_storage_when_quota_exceeded", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });

    expect(() => {
      writeStorage("k", "1");
    }).not.toThrow();
    expect(log.warn).toHaveBeenCalledTimes(1);
  });
});
