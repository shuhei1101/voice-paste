import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import type { KeptAudio } from "@/shared/adapters/kept-audio-db";
import { renderWithProviders } from "@/testing/render";

import { initialState, useTranscriptionStore } from "../store";
import { KeptAudioPanel } from "./kept-audio-panel";

function kept(state: KeptAudio["state"]): KeptAudio {
  return {
    blob: new Blob(["x"], { type: "audio/webm" }),
    mime_type: "audio/webm;codecs=opus",
    recorded_at: "2026-03-01T15:04:05.000Z",
    duration_sec: 134,
    size_bytes: 540_000,
    state,
    job_id: null,
  };
}

function element(container: HTMLElement, id: string): HTMLElement | null {
  return container.querySelector(`[data-element="${id}"]`);
}

beforeEach(() => {
  useTranscriptionStore.setState(initialState());
});

afterEach(() => {
  vi.restoreAllMocks();
});

// 送信中は、送信時のプリセットとオプション・進捗を表示し、「再送信」を表示しない（正常系）
test("test_kept_audio_panel_when_sending", () => {
  // 準備
  useTranscriptionStore.setState({
    kept: kept("sending"),
    keptPercent: 40,
    keptSentWith: { presetLabel: "会議", options: { diarize: true, lineBreaks: false } },
  });

  // 実行
  const { container } = renderWithProviders(<KeptAudioPanel onResend={vi.fn()} />);

  // 検証
  expect(element(container, "kept_meta")?.textContent?.endsWith("・プリセット「会議」・話者分離")).toBe(true);
  expect(element(container, "kept_state")).toHaveTextContent("送信中 40%");
  expect(element(container, "kept_progress")).not.toBeNull();
  expect(screen.queryByRole("button", { name: "再送信" })).toBeNull();
});

// 送信に失敗した音声は「送信失敗」と表示し、「再送信」で再送信の処理を呼ぶ（異常系）
test("test_kept_audio_panel_when_failed", async () => {
  // 準備
  useTranscriptionStore.setState({ kept: kept("send_failed") });
  const onResend = vi.fn();
  const user = userEvent.setup();
  const { container } = renderWithProviders(<KeptAudioPanel onResend={onResend} />);

  // 実行
  await user.click(screen.getByRole("button", { name: "再送信" }));

  // 検証
  expect(element(container, "kept_state")).toHaveTextContent("送信失敗");
  expect(onResend).toHaveBeenCalledTimes(1);
});

// 「ダウンロード」で端末内の音声から URL を作成し、使用後に解放する（正常系）
test("test_kept_audio_panel_download", async () => {
  // 準備
  const audio = kept("sent");
  useTranscriptionStore.setState({ kept: audio });
  Object.defineProperty(URL, "createObjectURL", { configurable: true, writable: true, value: () => "" });
  Object.defineProperty(URL, "revokeObjectURL", { configurable: true, writable: true, value: () => {} });
  const create = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:kept");
  const revoke = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  const user = userEvent.setup();
  renderWithProviders(<KeptAudioPanel onResend={vi.fn()} />);

  // 実行
  await user.click(screen.getByRole("button", { name: "ダウンロード" }));

  // 検証
  expect(create).toHaveBeenCalledWith(audio.blob);
  expect(revoke).toHaveBeenCalledWith("blob:kept");
});
