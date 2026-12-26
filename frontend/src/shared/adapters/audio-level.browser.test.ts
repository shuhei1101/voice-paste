import { userEvent } from "vitest/browser";

import { openAudioLevelMeter } from "./audio-level";

const log = vi.hoisted(() => ({ debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() }));
vi.mock("@/shared/lib/logger", () => ({ logger: { ...log, create: () => log } }));

const NativeAudioContext = globalThis.AudioContext;
const toneContexts: AudioContext[] = [];

/** 音量を変えられる音と、その音声 */
function createTone() {
  const context = new NativeAudioContext();
  toneContexts.push(context);
  const oscillator = context.createOscillator();
  const gain = context.createGain();
  const destination = context.createMediaStreamDestination();
  oscillator.connect(gain).connect(destination);
  oscillator.start();
  return { stream: destination.stream, gain };
}

/** テスト対象が作成した AudioContext を記録する */
function recordContexts(onCreate: (context: AudioContext) => void = () => {}): AudioContext[] {
  const contexts: AudioContext[] = [];
  vi.stubGlobal(
    "AudioContext",
    class extends NativeAudioContext {
      constructor() {
        super();
        contexts.push(this);
        onCreate(this);
      }
    },
  );
  return contexts;
}

// ブラウザは、利用者の操作が無いページの AudioContext を止めたままにする
beforeAll(async () => {
  await userEvent.click(document.body);
});

afterEach(async () => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.clearAllMocks();
  await Promise.all(toneContexts.splice(0).map((context) => context.close()));
});

// 音がある間は大きく、無音では 0 に近い音量を返却する（正常系）
test("test_open_audio_level_meter", async () => {
  // 準備
  const { stream, gain } = createTone();
  // 実行
  const meter = openAudioLevelMeter(stream);
  // 検証
  await vi.waitFor(() => {
    expect(meter?.read()).toBeGreaterThan(0.5);
  });
  gain.gain.value = 0;
  await vi.waitFor(() => {
    expect(meter?.read()).toBeLessThan(0.02);
  });
  meter?.close();
});

// 止まった取得を再開する（正常系）
test("test_open_audio_level_meter_when_suspended", async () => {
  // 準備
  const contexts = recordContexts();
  const meter = openAudioLevelMeter(createTone().stream);
  await contexts[0]?.suspend();
  expect(meter?.read()).toBeNull();
  // 実行
  meter?.resume();
  // 検証
  await vi.waitFor(() => {
    expect(meter?.read()).toEqual(expect.any(Number));
  });
  meter?.close();
});

// 停止した状態で始まった場合は、作成した直後に再開する（正常系）
test("test_open_audio_level_meter_when_started_suspended", () => {
  // 準備
  let state: AudioContextState = "suspended";
  const resume = vi.fn().mockResolvedValue(undefined);
  recordContexts((context) => {
    Object.defineProperty(context, "state", { get: () => state });
    context.resume = resume;
  });
  // 実行
  const meter = openAudioLevelMeter(createTone().stream);
  // 検証
  expect(resume).toHaveBeenCalledTimes(1);
  expect(meter?.read()).toBeNull();
  state = "running";
  expect(meter?.read()).toEqual(expect.any(Number));
  meter?.close();
});

// 2 回閉じても失敗せず、録音の音声は止めない（正常系）
test("test_open_audio_level_meter_when_closed", async () => {
  // 準備
  const contexts = recordContexts();
  const { stream } = createTone();
  const meter = openAudioLevelMeter(stream);
  // 実行
  meter?.close();
  await vi.waitFor(() => {
    expect(contexts[0]?.state).toBe("closed");
  });
  // 検証
  expect(() => meter?.close()).not.toThrow();
  expect(stream.getTracks()[0]?.readyState).toBe("live");
});

// AudioContext が無いブラウザでは null を返却する（異常系）
test("test_open_audio_level_meter_when_unsupported", () => {
  // 準備
  const { stream } = createTone();
  vi.stubGlobal("AudioContext", undefined);
  // 実行
  const meter = openAudioLevelMeter(stream);
  // 検証
  expect(meter).toBeNull();
  expect(log.warn).toHaveBeenCalledTimes(1);
});

// 接続に失敗した場合は、作成した AudioContext を閉じて null を返却する（異常系）
test("test_open_audio_level_meter_when_connect_failed", async () => {
  // 準備
  const contexts = recordContexts();
  // 実行
  const meter = openAudioLevelMeter(new MediaStream());
  // 検証
  expect(meter).toBeNull();
  expect(log.warn).toHaveBeenCalledTimes(1);
  await vi.waitFor(() => {
    expect(contexts[0]?.state).toBe("closed");
  });
});

// 再開を拒否されても失敗しない（異常系）
test("test_open_audio_level_meter_when_resume_denied", async () => {
  // 準備
  const contexts = recordContexts();
  const meter = openAudioLevelMeter(createTone().stream);
  await contexts[0]?.suspend();
  vi.spyOn(NativeAudioContext.prototype, "resume").mockRejectedValue(new DOMException("denied", "NotAllowedError"));
  // 実行
  expect(() => meter?.resume()).not.toThrow();
  // 検証
  await vi.waitFor(() => {
    expect(log.warn).toHaveBeenCalledTimes(1);
  });
  meter?.close();
});
