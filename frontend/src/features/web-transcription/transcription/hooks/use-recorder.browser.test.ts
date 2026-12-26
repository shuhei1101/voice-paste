import { act, renderHook } from "@testing-library/react";

import { initialState, useTranscriptionStore } from "../store";
import { useRecorder } from "./use-recorder";

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => {
    setTimeout(resolve, ms);
  });
}

function renderRecorder() {
  const onFinished = vi.fn();
  const onDiscarded = vi.fn();
  const { result } = renderHook(() => useRecorder({ onFinished, onDiscarded }));
  return { result, onFinished, onDiscarded };
}

beforeEach(() => {
  useTranscriptionStore.setState(initialState());
});

afterEach(() => {
  vi.restoreAllMocks();
});

test("test_use_recorder", async () => {
  const { result, onFinished } = renderRecorder();

  await act(() => result.current.start());
  await sleep(1200);
  act(() => {
    result.current.stop();
  });

  await vi.waitFor(() => {
    expect(onFinished).toHaveBeenCalledTimes(1);
  });
  const [recorded] = onFinished.mock.calls[0] as [{ blob: Blob; mimeType: string; durationSec: number }];
  expect(recorded.blob.size).toBeGreaterThan(0);
  expect(recorded.durationSec).toBe(1);
  expect(useTranscriptionStore.getState().recording).toBeNull();
});

test("test_use_recorder_when_paused", async () => {
  const { result, onFinished } = renderRecorder();

  await act(() => result.current.start());
  await sleep(1200);
  act(() => {
    result.current.togglePause();
  });
  await sleep(1500);
  act(() => {
    result.current.stop();
  });

  await vi.waitFor(() => {
    expect(onFinished).toHaveBeenCalledTimes(1);
  });
  const [recorded] = onFinished.mock.calls[0] as [{ durationSec: number }];
  expect(recorded.durationSec).toBe(1);
});

test("test_use_recorder_when_discarded", async () => {
  const { result, onFinished, onDiscarded } = renderRecorder();

  await act(() => result.current.start());
  act(() => {
    result.current.discard();
  });

  await vi.waitFor(() => {
    expect(onDiscarded).toHaveBeenCalledTimes(1);
  });
  expect(onFinished).not.toHaveBeenCalled();
});

test("test_use_recorder_when_mic_denied", async () => {
  vi.spyOn(navigator.mediaDevices, "getUserMedia").mockRejectedValue(new DOMException("denied", "NotAllowedError"));
  const { result } = renderRecorder();

  await act(() => result.current.start());

  expect(useTranscriptionStore.getState().sendError?.title).toBe("マイク使用不可");
  expect(useTranscriptionStore.getState().recording).toBeNull();
});

// 録音中と一時停止中のみ、録音の音声を返却する（正常系）
test("test_use_recorder_stream", async () => {
  // 準備
  const { result, onFinished } = renderRecorder();
  expect(result.current.stream).toBeNull();
  // 実行
  await act(() => result.current.start());
  const { stream } = result.current;
  act(() => {
    result.current.togglePause();
  });
  // 検証
  expect(stream).toBeInstanceOf(MediaStream);
  expect(result.current.stream).toBe(stream);
  act(() => {
    result.current.stop();
  });
  await vi.waitFor(() => {
    expect(onFinished).toHaveBeenCalledTimes(1);
    expect(result.current.stream).toBeNull();
  });
});
