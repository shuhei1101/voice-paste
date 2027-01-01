import { act } from "@testing-library/react";

import { ApiError, fetchJobStatus } from "@/shared/adapters/api-client";
import { renderHookWithProviders } from "@/testing/render";

import { initialState, type ResultEntry, useTranscriptionStore } from "../store";
import { useResultPolling } from "./use-result-polling";

vi.mock("@/shared/adapters/api-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/adapters/api-client")>()),
  fetchJobStatus: vi.fn(),
}));
const log = vi.hoisted(() => ({ debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() }));
vi.mock("@/shared/lib/logger", () => ({ logger: { ...log, create: () => log } }));

function entry(jobId: string, state: ResultEntry["state"]): ResultEntry {
  return {
    jobId,
    state,
    source: "a.mp3",
    durationSec: null,
    sentAt: "2026-03-01T15:04:05.000Z",
    text: state === "done" ? "x" : null,
    progress: 0,
    reportsProgress: false,
    error: null,
  };
}

function job(jobId: string, state: "running" | "done") {
  return {
    kind: "found" as const,
    job: { job_id: jobId, state, progress: 0, reports_progress: false, text: state === "done" ? "こんにちは" : null, error: null },
  };
}

async function advance(ms: number): Promise<void> {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

beforeEach(() => {
  vi.useFakeTimers();
  useTranscriptionStore.setState(initialState());
});

afterEach(() => {
  vi.useRealTimers();
  vi.clearAllMocks();
});

// 待機中の結果の状態を 2 秒ごとに取得し、完了を反映する（正常系）
test("test_use_result_polling", async () => {
  // 準備
  useTranscriptionStore.setState({ results: [entry("j1", "queued")] });
  vi.mocked(fetchJobStatus).mockResolvedValue(job("j1", "done"));
  renderHookWithProviders(() => {
    useResultPolling();
  });

  // 実行
  await advance(1999);
  // 検証
  expect(fetchJobStatus).not.toHaveBeenCalled();

  // 実行
  await advance(1);
  // 検証
  expect(useTranscriptionStore.getState().results[0]?.state).toBe("done");
});

// 1 件の取得がサーバーのエラーになっても、状態を維持してほかの結果を更新する（異常系）
test("test_use_result_polling_when_server_error", async () => {
  // 準備
  useTranscriptionStore.setState({ results: [entry("j1", "queued"), entry("j2", "queued")] });
  vi.mocked(fetchJobStatus).mockImplementation((jobId: string) =>
    jobId === "j1" ? Promise.reject(new ApiError(503)) : Promise.resolve(job("j2", "running")),
  );
  renderHookWithProviders(() => {
    useResultPolling();
  });

  // 実行
  await advance(2000);

  // 検証
  const [first, second] = useTranscriptionStore.getState().results;
  expect(first?.state).toBe("queued");
  expect(second?.state).toBe("running");
});

// 終わっていない結果が無ければ、状態を取得しない（正常系）
test("test_use_result_polling_when_no_pending", async () => {
  // 準備
  useTranscriptionStore.setState({ results: [entry("j1", "done")] });
  renderHookWithProviders(() => {
    useResultPolling();
  });

  // 実行
  await advance(4000);

  // 検証
  expect(fetchJobStatus).not.toHaveBeenCalled();
});
