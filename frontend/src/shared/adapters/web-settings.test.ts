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
  test("test_read_web_settings", () => {
    embedSettings('{"request_timeout_sec": 60, "upload_timeout_sec": 600}');

    expect(readWebSettings()).toEqual({ requestTimeoutSec: 60, uploadTimeoutSec: 600 });
    expect(log.warn).not.toHaveBeenCalled();
  });

  test("test_read_web_settings_when_missing", () => {
    expect(readWebSettings()).toEqual({ requestTimeoutSec: null, uploadTimeoutSec: null });
    expect(log.warn).toHaveBeenCalledTimes(1);
  });

  test("test_read_web_settings_when_invalid", () => {
    embedSettings('{"request_timeout_sec": 0, "upload_timeout_sec": 600}');

    expect(readWebSettings()).toEqual({ requestTimeoutSec: null, uploadTimeoutSec: 600 });
  });
});
