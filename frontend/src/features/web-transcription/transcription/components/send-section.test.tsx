import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import type { KeptAudio } from "@/shared/adapters/kept-audio-db";
import { renderWithProviders } from "@/testing/render";

import { useRecorder } from "../hooks/use-recorder";
import { useSendAudio } from "../hooks/use-send-audio";
import { initialState, useTranscriptionStore } from "../store";
import { RecordingWaveform } from "./recording-waveform";
import { SendSection } from "./send-section";

vi.mock("../hooks/use-recorder", () => ({ useRecorder: vi.fn() }));
vi.mock("../hooks/use-send-audio", () => ({ useSendAudio: vi.fn() }));
vi.mock("./recording-waveform", () => ({ RecordingWaveform: vi.fn(() => null) }));
vi.mock("../queries", () => ({
  QUERY_KEYS: { glossaryPresets: ["glossary-presets"], engine: ["engine"], keptAudio: ["kept-audio"], results: ["results"] },
  glossaryPresetsQueryOptions: () => ({
    queryKey: ["glossary-presets"],
    queryFn: () => Promise.resolve({ presets: ["会議"], active: "会議" }),
  }),
  engineQueryOptions: () => ({
    queryKey: ["engine"],
    queryFn: () =>
      Promise.resolve({ engine: "haas", model: "m", supports_diarize: true, supports_line_breaks: true }),
  }),
  keptAudioQueryOptions: () => ({ queryKey: ["kept-audio"], queryFn: () => null }),
  invalidateGlossaryPresets: vi.fn(),
  invalidateEngine: vi.fn(),
}));

const recorder = { start: vi.fn(), togglePause: vi.fn(), stop: vi.fn(), discard: vi.fn(), stream: null };
const sender = { sendFile: vi.fn(), sendRecorded: vi.fn(), resendKept: vi.fn() };

function kept(state: KeptAudio["state"]): KeptAudio {
  return {
    blob: new Blob(["x"]),
    mime_type: "audio/webm",
    recorded_at: "2026-03-01T15:04:05.000Z",
    duration_sec: 3,
    size_bytes: 1,
    state,
    job_id: "j0",
  };
}

function element(container: HTMLElement, id: string): HTMLElement | null {
  return container.querySelector(`[data-element="${id}"]`);
}

beforeEach(() => {
  useTranscriptionStore.setState(initialState());
  vi.mocked(useRecorder).mockReturnValue(recorder);
  vi.mocked(useSendAudio).mockReturnValue(sender);
});

afterEach(() => {
  vi.clearAllMocks();
});

// 文字起こし前の音声が残っている場合は、録音を開始せずに置換の確認を表示する（正常系）
test("test_send_section_record_click_when_needs_resend", async () => {
  // 準備
  useTranscriptionStore.setState({ kept: kept("not_transcribed") });
  const user = userEvent.setup();
  renderWithProviders(<SendSection />);
  const recordButton = screen.getByRole("button", { name: "録音開始" });

  // 実行
  await user.click(recordButton);

  // 検証
  expect(await screen.findByRole("dialog", { name: "文字起こし前の音声を置換しますか" })).toBeInTheDocument();
  expect(recorder.start).not.toHaveBeenCalled();
  expect(recordButton).toHaveAttribute("data-variant", "default");
});

// 「録音開始」で録音を開始する（正常系）
test("test_send_section_record_click", async () => {
  // 準備
  const user = userEvent.setup();
  renderWithProviders(<SendSection />);

  // 実行
  await user.click(screen.getByRole("button", { name: "録音開始" }));

  // 検証
  expect(recorder.start).toHaveBeenCalledTimes(1);
});

// ファイルを選択したら、そのファイルを送信する（正常系）
test("test_send_section_file_select", async () => {
  // 準備
  const user = userEvent.setup();
  const { container } = renderWithProviders(<SendSection />);
  const file = new File(["x"], "a.mp3", { type: "audio/mpeg" });

  // 実行
  await user.upload(container.querySelector('input[type="file"]') as HTMLInputElement, file);

  // 検証
  expect(sender.sendFile).toHaveBeenCalledWith(file);
});

// ファイルの送信中は、録音とファイル送信を操作不可にして送信の状態を表示する（正常系）
test("test_send_section_when_sending", () => {
  // 準備
  useTranscriptionStore.setState({
    fileSending: { name: "a.mp3", size: 540_000, percent: 40, presetLabel: "会議", options: { diarize: false, lineBreaks: false } },
  });
  // 実行
  const { container } = renderWithProviders(<SendSection />);

  // 検証
  expect(screen.getByRole("button", { name: "録音開始" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "ファイル送信" })).toBeDisabled();
  expect(element(container, "file_sending_state")).not.toBeNull();
});

// 録音中は「録音停止・送信」に切り替え、録音の音声を波形に指定する（正常系）
test("test_send_section_when_recording", () => {
  // 準備
  // jsdom に MediaStream が無いため、同じ参照が届くことのみを確認する
  const stream = new EventTarget() as MediaStream;
  vi.mocked(useRecorder).mockReturnValue({ ...recorder, stream });
  useTranscriptionStore.setState({ recording: { status: "recording", elapsedSec: 0 } });
  // 実行
  renderWithProviders(<SendSection />);

  // 検証
  expect(screen.queryByRole("button", { name: "録音開始" })).toBeNull();
  expect(screen.queryByText("録音 最大 30 分・ファイル 100 MB 未満")).toBeNull();
  expect(screen.getByRole("button", { name: "録音停止・送信" })).toBeInTheDocument();
  expect(vi.mocked(RecordingWaveform).mock.calls[0]?.[0].stream).toBe(stream);
});

// 送信のエラーは、見出しと本文を alert の役割で表示する（異常系）
test("test_send_section_when_error", () => {
  // 準備
  useTranscriptionStore.setState({ sendError: { title: "送信失敗", body: "PC の voice-paste に接続不可。" } });
  // 実行
  const { container } = renderWithProviders(<SendSection />);

  // 検証
  const alert = element(container, "send_error");
  expect(alert).toHaveAttribute("role", "alert");
  expect(within(alert as HTMLElement).getByText("送信失敗")).toBeInTheDocument();
  expect(alert).toHaveTextContent("PC の voice-paste に接続不可。");
});
