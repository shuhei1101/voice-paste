import { screen } from "@testing-library/react";

import { fetchEngine, fetchGlossaryPresets } from "@/shared/adapters/api-client";
import { type KeptAudio, loadKeptAudio } from "@/shared/adapters/kept-audio-db";
import { renderWithProviders } from "@/testing/render";

import { initialState, useTranscriptionStore } from "./store";
import { TranscriptionScreen } from "./transcription-screen";

vi.mock("@/shared/adapters/api-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/adapters/api-client")>()),
  fetchGlossaryPresets: vi.fn(),
  fetchEngine: vi.fn(),
  fetchJobStatus: vi.fn(),
  uploadAudio: vi.fn(),
}));
vi.mock("@/shared/adapters/kept-audio-db", () => ({
  loadKeptAudio: vi.fn(),
  saveKeptAudio: vi.fn().mockResolvedValue(undefined),
  deleteKeptAudio: vi.fn().mockResolvedValue(undefined),
}));

beforeEach(() => {
  useTranscriptionStore.setState(initialState());
  vi.mocked(fetchGlossaryPresets).mockResolvedValue({ presets: ["会議"], active: "会議" });
  vi.mocked(fetchEngine).mockResolvedValue({
    engine: "haas",
    model: "m",
    supports_diarize: true,
    supports_line_breaks: true,
  });
  vi.mocked(loadKeptAudio).mockResolvedValue(null);
});

afterEach(() => {
  vi.clearAllMocks();
});

// 画面のタイトルと、音声送信・結果の見出しを表示する（正常系）
test("test_transcription_screen", () => {
  // 実行
  const { container } = renderWithProviders(<TranscriptionScreen />);

  // 検証
  expect(screen.getByRole("heading", { name: "音声送信" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "結果" })).toBeInTheDocument();
  expect(container.querySelector('[data-element="page_title"]')).toHaveTextContent("voice-paste 文字起こし");
});

// 端末内に送信失敗の音声が残っていれば、状態と「再送信」を表示する（正常系）
test("test_transcription_screen_restores_kept_audio", async () => {
  // 準備
  const kept: KeptAudio = {
    blob: new Blob(["x"]),
    mime_type: "audio/webm",
    recorded_at: new Date().toISOString(),
    duration_sec: 3,
    size_bytes: 1,
    state: "send_failed",
    job_id: null,
  };
  vi.mocked(loadKeptAudio).mockResolvedValue(kept);
  // 実行
  const { container } = renderWithProviders(<TranscriptionScreen />);

  // 検証
  expect(await screen.findByRole("button", { name: "再送信" })).toBeInTheDocument();
  expect(container.querySelector('[data-element="kept_state"]')).toHaveTextContent("送信失敗");
});
