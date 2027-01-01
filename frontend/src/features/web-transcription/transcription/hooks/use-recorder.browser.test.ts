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

// 停止したら、録音した音声と秒単位の長さを返却し、録音中の状態を解除する（正常系）
test("test_use_recorder", async () => {
  // 準備
  const { result, onFinished } = renderRecorder();

  // 実行
  await act(() => result.current.start());
  await sleep(1200);
  act(() => {
    result.current.stop();
  });

  // 検証
  await vi.waitFor(() => {
    expect(onFinished).toHaveBeenCalledTimes(1);
  });
  const [recorded] = onFinished.mock.calls[0] as [{ blob: Blob; mimeType: string; durationSec: number }];
  expect(recorded.blob.size).toBeGreaterThan(0);
  expect(recorded.durationSec).toBe(1);
  expect(useTranscriptionStore.getState().recording).toBeNull();
});

// 一時停止していた時間は、録音の長さに含めない（正常系）
test("test_use_recorder_when_paused", async () => {
  // 準備
  const { result, onFinished } = renderRecorder();

  // 実行
  await act(() => result.current.start());
  await sleep(1200);
  act(() => {
    result.current.togglePause();
  });
  await sleep(1500);
  act(() => {
    result.current.stop();
  });

  // 検証
  await vi.waitFor(() => {
    expect(onFinished).toHaveBeenCalledTimes(1);
  });
  const [recorded] = onFinished.mock.calls[0] as [{ durationSec: number }];
  expect(recorded.durationSec).toBe(1);
});

// 破棄したら、録音の完了ではなく破棄の処理を呼ぶ（正常系）
test("test_use_recorder_when_discarded", async () => {
  // 準備
  const { result, onFinished, onDiscarded } = renderRecorder();

  // 実行
  await act(() => result.current.start());
  act(() => {
    result.current.discard();
  });

  // 検証
  await vi.waitFor(() => {
    expect(onDiscarded).toHaveBeenCalledTimes(1);
  });
  expect(onFinished).not.toHaveBeenCalled();
});

// マイクの使用を拒否されたら、録音を開始せずにエラーを表示する（異常系）
test("test_use_recorder_when_mic_denied", async () => {
  // 準備
  vi.spyOn(navigator.mediaDevices, "getUserMedia").mockRejectedValue(new DOMException("denied", "NotAllowedError"));
  const { result } = renderRecorder();

  // 実行
  await act(() => result.current.start());

  // 検証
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
