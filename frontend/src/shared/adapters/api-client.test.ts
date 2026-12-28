import { ApiError, fetchEngine, fetchGlossaryPresets, fetchJobStatus, uploadAudio } from "./api-client";
import type { WebSettings } from "./web-settings";

const log = vi.hoisted(() => ({ debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() }));
vi.mock("@/shared/lib/logger", () => ({ logger: { ...log, create: () => log } }));

const readWebSettings = vi.hoisted(() => vi.fn<() => WebSettings>());
vi.mock("./web-settings", () => ({ readWebSettings }));

beforeEach(() => {
  readWebSettings.mockReturnValue({ requestTimeoutSec: 60, uploadTimeoutSec: 600 });
});

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("fetchGlossaryPresets", () => {
  test("test_fetch_glossary_presets", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, { presets: ["a"], active: "a" }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchGlossaryPresets()).resolves.toEqual({ presets: ["a"], active: "a" });
    expect(fetchMock).toHaveBeenCalledWith("glossary-presets", { signal: expect.any(AbortSignal) as unknown });
  });

  test("test_fetch_glossary_presets_when_not_ok", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(503, {})));

    const error = await fetchGlossaryPresets().catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(503);
  });

  test("test_fetch_glossary_presets_when_timeout", async () => {
    readWebSettings.mockReturnValue({ requestTimeoutSec: 0.01, uploadTimeoutSec: 600 });
    vi.stubGlobal(
      "fetch",
      vi.fn(
        (_path: string, { signal }: { signal: AbortSignal }) =>
          new Promise<Response>((_resolve, reject) => {
            signal.addEventListener("abort", () => {
              reject(signal.reason as Error);
            });
          }),
      ),
    );

    await expect(fetchGlossaryPresets()).rejects.toMatchObject({ name: "TimeoutError" });
    expect(log.warn).toHaveBeenCalledWith(
      expect.any(String),
      expect.objectContaining({ timeoutSec: 0.01, settingKey: "api.web.timeouts.request_sec" }),
    );
  });

  test("test_fetch_glossary_presets_when_no_limit", async () => {
    readWebSettings.mockReturnValue({ requestTimeoutSec: null, uploadTimeoutSec: null });
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, { presets: ["a"], active: "a" }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchGlossaryPresets()).resolves.toEqual({ presets: ["a"], active: "a" });
    expect(fetchMock).toHaveBeenCalledWith("glossary-presets", {});
  });
});

describe("fetchEngine", () => {
  test("test_fetch_engine", async () => {
    const engine = { engine: "haas", model: "m", supports_diarize: true, supports_line_breaks: false };
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, engine));
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchEngine()).resolves.toEqual(engine);
    expect(fetchMock).toHaveBeenCalledWith("engine", { signal: expect.any(AbortSignal) as unknown });
  });

  test("test_fetch_engine_when_not_ok", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(500, {})));

    const error = await fetchEngine().catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(500);
  });
});

describe("fetchJobStatus", () => {
  test("test_fetch_job_status", async () => {
    const job = { job_id: "a/b", state: "done", progress: 1, reports_progress: false, text: "x", error: null };
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, job));
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchJobStatus("a/b")).resolves.toEqual({ kind: "found", job });
    expect(fetchMock).toHaveBeenCalledWith("transcriptions/a%2Fb", { signal: expect.any(AbortSignal) as unknown });
  });

  test("test_fetch_job_status_when_not_found", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(404, {})));

    await expect(fetchJobStatus("j1")).resolves.toEqual({ kind: "not_found" });
  });

  test("test_fetch_job_status_when_server_error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(503, {})));

    const error = await fetchJobStatus("j1").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(503);
  });
});

/** 送信した FormData と、進捗・完了のイベントを再現する XMLHttpRequest の偽物 */
class FakeXhr {
  static last: FakeXhr | null = null;
  static respond: (xhr: FakeXhr) => void = () => {};

  status = 0;
  responseText = "";
  sent: FormData | null = null;
  method = "";
  url = "";
  upload: { onprogress: ((event: ProgressEvent) => void) | null } = { onprogress: null };
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onabort: (() => void) | null = null;
  ontimeout: (() => void) | null = null;
  timeout = 0;

  constructor() {
    FakeXhr.last = this;
  }

  open(method: string, url: string): void {
    this.method = method;
    this.url = url;
  }

  setRequestHeader(): void {}

  send(body: FormData): void {
    this.sent = body;
    queueMicrotask(() => {
      FakeXhr.respond(this);
    });
  }

  abort(): void {
    this.onabort?.();
  }
}

function uploadParams(onProgress = vi.fn()) {
  return {
    blob: new Blob(["x"], { type: "audio/webm" }),
    filename: "recording.webm",
    glossaryPreset: "",
    options: { diarize: true, lineBreaks: false },
    onProgress,
  };
}

describe("uploadAudio", () => {
  beforeEach(() => {
    vi.stubGlobal("XMLHttpRequest", FakeXhr);
  });

  test("test_upload_audio", async () => {
    FakeXhr.respond = (xhr) => {
      xhr.upload.onprogress?.({ lengthComputable: true, loaded: 50, total: 100 } as ProgressEvent);
      xhr.status = 202;
      xhr.responseText = JSON.stringify({ job_id: "j1" });
      xhr.onload?.();
    };
    const onProgress = vi.fn();

    const result = await uploadAudio(uploadParams(onProgress));

    expect(result).toMatchObject({ status: 202, jobId: "j1" });
    const sent = FakeXhr.last?.sent;
    expect(sent?.get("diarize")).toBe("true");
    expect(sent?.has("line_breaks")).toBe(false);
    expect(sent?.get("glossary_preset")).toBe("");
    expect(sent?.get("audio")).toBeInstanceOf(Blob);
    expect(onProgress).toHaveBeenCalledWith(50);
  });

  test("test_upload_audio_when_network_error", async () => {
    FakeXhr.respond = (xhr) => {
      xhr.onerror?.();
    };

    await expect(uploadAudio(uploadParams())).resolves.toEqual({ status: 0, jobId: null, text: "" });
  });

  test("test_upload_audio_when_timeout", async () => {
    FakeXhr.respond = (xhr) => {
      xhr.ontimeout?.();
    };

    await expect(uploadAudio(uploadParams())).resolves.toEqual({ status: 0, jobId: null, text: "" });
    expect(FakeXhr.last?.timeout).toBe(600_000);
    expect(log.warn).toHaveBeenCalledWith(
      expect.any(String),
      expect.objectContaining({ timeoutSec: 600, settingKey: "api.web.timeouts.upload_sec" }),
    );
  });

  test("test_upload_audio_when_not_json", async () => {
    const html = "<html><body>Bad Gateway</body></html>";
    FakeXhr.respond = (xhr) => {
      xhr.status = 502;
      xhr.responseText = html;
      xhr.onload?.();
    };

    await expect(uploadAudio(uploadParams())).resolves.toEqual({ status: 502, jobId: null, text: html });
  });
});
