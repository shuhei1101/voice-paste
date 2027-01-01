import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { renderWithProviders } from "@/testing/render";

import { initialState, useTranscriptionStore } from "../store";
import { RecorderPanel } from "./recorder-panel";
import { RecordingWaveform } from "./recording-waveform";

vi.mock("./recording-waveform", () => ({ RecordingWaveform: vi.fn(() => null) }));

function renderPanel(stream: MediaStream | null = null) {
  const props = { stream, onStop: vi.fn(), onTogglePause: vi.fn(), onDiscard: vi.fn() };
  const rendered = renderWithProviders(<RecorderPanel {...props} />);
  return { ...rendered, props };
}

function element(container: HTMLElement, id: string): HTMLElement | null {
  return container.querySelector(`[data-element="${id}"]`);
}

beforeEach(() => {
  useTranscriptionStore.setState(initialState());
  vi.mocked(RecordingWaveform).mockClear();
});

// 録音中は、経過時間を表示し、残り時間を補足の色で表示する（正常系）
test("test_recorder_panel", () => {
  // 準備
  useTranscriptionStore.setState({ recording: { status: "recording", elapsedSec: 65 } });
  // 実行
  const { container } = renderPanel();

  // 検証
  const timer = screen.getByRole("timer");
  expect(timer).toHaveTextContent("01:05");
  expect(timer).toHaveAttribute("aria-label", "経過時間 1 分 5 秒");
  const remaining = element(container, "recording_remaining");
  expect(remaining).toHaveTextContent("残り 28:55");
  expect(remaining).toHaveAttribute("data-variant", "dimmed");
  expect(remaining).not.toHaveAttribute("data-low");
});

// 残り時間が少なくなったら、上限で自動送信することを表示して残り時間を強調する（正常系）
test("test_recorder_panel_when_low_remaining", () => {
  // 準備
  useTranscriptionStore.setState({ recording: { status: "recording", elapsedSec: 1750 } });
  // 実行
  const { container } = renderPanel();

  // 検証
  const remaining = element(container, "recording_remaining");
  expect(remaining).toHaveTextContent("残り 0:50（上限で自動送信）");
  expect(remaining).toHaveAttribute("data-variant", "text");
  expect(remaining).toHaveAttribute("data-low");
});

// 一時停止中は「一時停止中」と表示し、「再開」で一時停止の切り替えを呼ぶ（正常系）
test("test_recorder_panel_when_paused", async () => {
  // 準備
  useTranscriptionStore.setState({ recording: { status: "paused", elapsedSec: 10 } });
  const user = userEvent.setup();
  const { container, props } = renderPanel();

  // 実行
  await user.click(screen.getByRole("button", { name: "再開" }));

  // 検証
  expect(element(container, "recording_state")).toHaveTextContent("一時停止中");
  expect(props.onTogglePause).toHaveBeenCalledTimes(1);
});

// 「破棄」の確認で破棄を選択したら、破棄の処理を呼ぶ（正常系）
test("test_recorder_panel_discard", async () => {
  // 準備
  useTranscriptionStore.setState({ recording: { status: "recording", elapsedSec: 10 } });
  const user = userEvent.setup();
  const { props } = renderPanel();

  // 実行
  await user.click(screen.getByRole("button", { name: "破棄" }));
  const dialog = await screen.findByRole("dialog", { name: "録音を破棄しますか" });
  await user.click(within(dialog).getByRole("button", { name: "破棄" }));

  // 検証
  expect(props.onDiscard).toHaveBeenCalledTimes(1);
});

// 破棄の確認中に録音が終了したら、次の録音で確認を表示しない（正常系）
test("test_recorder_panel_when_stopped_with_discard_opened", async () => {
  // 準備
  useTranscriptionStore.setState({ recording: { status: "recording", elapsedSec: 1799 } });
  const user = userEvent.setup();
  renderPanel();
  await user.click(screen.getByRole("button", { name: "破棄" }));
  await screen.findByRole("dialog", { name: "録音を破棄しますか" });

  // 実行
  act(() => {
    useTranscriptionStore.setState({ recording: null });
  });
  act(() => {
    useTranscriptionStore.setState({ recording: { status: "recording", elapsedSec: 0 } });
  });

  // 検証
  await waitFor(() => {
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

// 波形へ録音の音声と一時停止中かを指定する（正常系）
test("test_recorder_panel_waveform", () => {
  // 準備
  useTranscriptionStore.setState({ recording: { status: "paused", elapsedSec: 10 } });
  // jsdom に MediaStream が無いため、同じ参照が届くことのみを確認する
  const stream = new EventTarget() as MediaStream;
  // 実行
  renderPanel(stream);
  // 検証
  const [props] = vi.mocked(RecordingWaveform).mock.calls[0] ?? [];
  expect(props?.stream).toBe(stream);
  expect(props?.paused).toBe(true);
});

// 音声が無ければ波形を描画しない（正常系）
test("test_recorder_panel_when_no_stream", () => {
  // 準備
  useTranscriptionStore.setState({ recording: { status: "recording", elapsedSec: 10 } });
  // 実行
  renderPanel(null);
  // 検証
  expect(RecordingWaveform).not.toHaveBeenCalled();
});

// 一時停止中のみ経過時間を補足の色にする（正常系）
test("test_recorder_panel_elapsed_color", () => {
  // 準備
  useTranscriptionStore.setState({ recording: { status: "recording", elapsedSec: 10 } });
  renderPanel();
  const variantOf = (): string | null => screen.getByRole("timer").getAttribute("data-variant");
  const recordingVariant = variantOf();
  // 実行
  act(() => {
    useTranscriptionStore.setState({ recording: { status: "paused", elapsedSec: 10 } });
  });
  const pausedVariant = variantOf();
  act(() => {
    useTranscriptionStore.setState({ recording: { status: "recording", elapsedSec: 11 } });
  });
  // 検証
  expect(recordingVariant).toBe("text");
  expect(pausedVariant).toBe("dimmed");
  expect(variantOf()).toBe("text");
});
