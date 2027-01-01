import { readWebSettings } from "./web-settings";

const log = vi.hoisted(() => ({ debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() }));
vi.mock("@/shared/lib/logger", () => ({ logger: { ...log, create: () => log } }));

const embedSettings = (json: string): void => {
  document.head.innerHTML = `<script type="application/json" id="web-settings">${json}</script>`;
};

afterEach(() => {
  document.head.innerHTML = "";
  vi.clearAllMocks();
});

describe("readWebSettings", () => {
  // 画面に埋め込んだ設定から、時間の上限を読み取る（正常系）
  test("test_read_web_settings", () => {
    // 準備
    embedSettings('{"request_timeout_sec": 60, "upload_timeout_sec": 600}');

    // 実行・検証
    expect(readWebSettings()).toEqual({ requestTimeoutSec: 60, uploadTimeoutSec: 600 });
    expect(log.warn).not.toHaveBeenCalled();
  });

  // 埋め込んだ設定が無ければ、上限なしとして警告をログに残す（異常系）
  test("test_read_web_settings_when_missing", () => {
    // 実行・検証
    expect(readWebSettings()).toEqual({ requestTimeoutSec: null, uploadTimeoutSec: null });
    expect(log.warn).toHaveBeenCalledTimes(1);
  });

  // 範囲外の値のみを上限なしにし、ほかの値は読み取る（異常系）
  test("test_read_web_settings_when_invalid", () => {
    // 準備
    embedSettings('{"request_timeout_sec": 0, "upload_timeout_sec": 600}');

    // 実行・検証
    expect(readWebSettings()).toEqual({ requestTimeoutSec: null, uploadTimeoutSec: 600 });
  });
});
