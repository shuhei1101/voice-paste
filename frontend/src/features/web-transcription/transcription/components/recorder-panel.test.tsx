import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { renderWithProviders } from "@/testing/render";

import { initialState, useTranscriptionStore } from "../store";
import { RecorderPanel } from "./recorder-panel";

function renderPanel() {
  const props = { onStop: vi.fn(), onTogglePause: vi.fn(), onDiscard: vi.fn() };
  const rendered = renderWithProviders(<RecorderPanel {...props} />);
  return { ...rendered, props };
}

function element(container: HTMLElement, id: string): HTMLElement | null {
  return container.querySelector(`[data-element="${id}"]`);
}

beforeEach(() => {
  useTranscriptionStore.setState(initialState());
});

test("test_recorder_panel", () => {
  useTranscriptionStore.setState({ recording: { status: "recording", elapsedSec: 65 } });
  const { container } = renderPanel();

  const timer = screen.getByRole("timer");
  expect(timer).toHaveTextContent("01:05");
  expect(timer).toHaveAttribute("aria-label", "経過時間 1 分 5 秒");
  expect(element(container, "recording_remaining")).toHaveTextContent("残り 28:55");
});

test("test_recorder_panel_when_low_remaining", () => {
  useTranscriptionStore.setState({ recording: { status: "recording", elapsedSec: 1750 } });
  const { container } = renderPanel();

  expect(element(container, "recording_remaining")).toHaveTextContent("残り 0:50（上限で自動送信）");
});

test("test_recorder_panel_when_paused", async () => {
  useTranscriptionStore.setState({ recording: { status: "paused", elapsedSec: 10 } });
  const user = userEvent.setup();
  const { container, props } = renderPanel();

  await user.click(screen.getByRole("button", { name: "再開" }));

  expect(element(container, "recording_state")).toHaveTextContent("一時停止中");
  expect(props.onTogglePause).toHaveBeenCalledTimes(1);
});

test("test_recorder_panel_discard", async () => {
  useTranscriptionStore.setState({ recording: { status: "recording", elapsedSec: 10 } });
  const user = userEvent.setup();
  const { props } = renderPanel();

  await user.click(screen.getByRole("button", { name: "破棄" }));
  const dialog = await screen.findByRole("dialog", { name: "録音を破棄しますか" });
  await user.click(within(dialog).getByRole("button", { name: "破棄" }));

  expect(props.onDiscard).toHaveBeenCalledTimes(1);
});

test("test_recorder_panel_when_stopped_with_discard_opened", async () => {
  useTranscriptionStore.setState({ recording: { status: "recording", elapsedSec: 1799 } });
  const user = userEvent.setup();
  renderPanel();
  await user.click(screen.getByRole("button", { name: "破棄" }));
  await screen.findByRole("dialog", { name: "録音を破棄しますか" });

  act(() => {
    useTranscriptionStore.setState({ recording: null });
  });
  act(() => {
    useTranscriptionStore.setState({ recording: { status: "recording", elapsedSec: 0 } });
  });

  await waitFor(() => {
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
