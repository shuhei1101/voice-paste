import { MantineProvider } from "@mantine/core";
import { render } from "@testing-library/react";

import { openAudioLevelMeter } from "@/shared/adapters/audio-level";
import { cssVariablesResolver, theme } from "@/shared/styles/theme";

import { RecordingWaveform } from "./recording-waveform";

const log = vi.hoisted(() => ({ debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() }));
vi.mock("@/shared/lib/logger", () => ({ logger: { ...log, create: () => log } }));

const meter = vi.hoisted(() => ({ read: vi.fn<() => number | null>(), resume: vi.fn(), close: vi.fn() }));
vi.mock("@/shared/adapters/audio-level", () => ({ openAudioLevelMeter: vi.fn() }));

const WIDTH = 200;
/** 幅 200 の波形で、右端の棒の中央の列 */
const LAST_BAR_X = 198;
/** 今の音量の表示で、左端と右端の棒の中央の列 */
const METER_FIRST_X = 1;
const METER_LAST_X = 196;
const RECORDING_COLOR = [209, 36, 47];
const PAUSED_COLOR = [154, 103, 0];
const PAUSED_DARK_COLOR = [210, 153, 34];
const REST_COLOR = [209, 217, 224];

type Options = { paused?: boolean; scheme?: "light" | "dark" };

/** 描画と途切れの判定を待つ上限 */
const WAIT_OPTIONS = { timeout: 10_000 };

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => {
    setTimeout(resolve, ms);
  });
}

function renderWaveform() {
  const host = document.createElement("div");
  host.style.width = `${String(WIDTH)}px`;
  document.body.append(host);
  const stream = new MediaStream();
  const ui = ({ paused = false, scheme = "light" }: Options) => (
    <MantineProvider theme={theme} cssVariablesResolver={cssVariablesResolver} forceColorScheme={scheme} env="test">
      <RecordingWaveform stream={stream} paused={paused} />
    </MantineProvider>
  );
  const { rerender, unmount } = render(ui({}), { container: host });
  return {
    host,
    unmount,
    update: (options: Options) => {
      rerender(ui(options));
    },
  };
}

function findCanvas(host: HTMLElement): HTMLCanvasElement | null {
  return host.querySelector<HTMLCanvasElement>('[data-element="recording_waveform"]');
}

function column(host: HTMLElement, x: number): number[][] {
  const canvas = findCanvas(host);
  const context = canvas?.getContext("2d");
  if (canvas === null || context === null || context === undefined || canvas.width === 0) return [];
  const { data } = context.getImageData(x, 0, 1, canvas.height);
  return Array.from({ length: canvas.height }, (_, y) => Array.from(data.slice(y * 4, y * 4 + 4)));
}

/** その列で塗られた画素の高さ */
function paintedHeight(host: HTMLElement, x: number): number {
  return column(host, x).filter((pixel) => pixel[3] !== 0).length;
}

/** その列の中央の色 */
function paintedColor(host: HTMLElement, x: number): number[] {
  const pixels = column(host, x);
  return pixels[Math.floor(pixels.length / 2)]?.slice(0, 3) ?? [];
}

/** 塗られた画素の位置（色を含まない） */
function shape(host: HTMLElement): string {
  const canvas = findCanvas(host);
  return Array.from({ length: canvas?.width ?? 0 }, (_, x) => paintedHeight(host, x)).join(",");
}

/** 「動きを減らす」設定を差し替える */
function mockReducedMotion(initial: boolean) {
  const native = window.matchMedia.bind(window);
  const query = Object.assign(new EventTarget(), { matches: initial });
  vi.spyOn(window, "matchMedia").mockImplementation((media) =>
    media.includes("prefers-reduced-motion") ? (query as unknown as MediaQueryList) : native(media),
  );
  return {
    change: (matches: boolean) => {
      query.matches = matches;
      query.dispatchEvent(Object.assign(new Event("change"), { matches }));
    },
  };
}

beforeEach(() => {
  // 描画を act の外のタイマーで進めるため、act の警告を出さない（@testing-library/react が beforeAll で真にする）
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = false;
  vi.mocked(openAudioLevelMeter).mockReturnValue(meter);
  meter.read.mockReturnValue(0.8);
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

// 声の大きさに反応する（正常系）
test("test_recording_waveform", async () => {
  // 準備
  meter.read.mockReturnValue(0);
  const { host } = renderWaveform();
  await sleep(200);
  const silent = paintedHeight(host, LAST_BAR_X);
  // 実行
  meter.read.mockReturnValue(0.8);
  // 検証
  await vi.waitFor(() => {
    expect(paintedHeight(host, LAST_BAR_X)).toBeGreaterThan(30);
  }, WAIT_OPTIONS);
  expect(silent).toBe(2);
  expect(paintedColor(host, LAST_BAR_X)).toEqual(RECORDING_COLOR);
  expect(findCanvas(host)).toHaveAttribute("aria-hidden", "true");
});

// 一時停止で最後の形状を残し、再開で続ける（正常系）
test("test_recording_waveform_when_paused", async () => {
  // 準備
  const { host, update } = renderWaveform();
  await sleep(200);
  // 実行
  update({ paused: true });
  await vi.waitFor(() => {
    expect(paintedColor(host, LAST_BAR_X)).toEqual(PAUSED_COLOR);
  });
  const before = shape(host);
  meter.read.mockClear();
  await sleep(200);
  // 検証
  expect(meter.read).not.toHaveBeenCalled();
  expect(shape(host)).toBe(before);
  update({ paused: false });
  await vi.waitFor(() => {
    expect(meter.read).toHaveBeenCalled();
  });
});

// 動きを減らす設定では、今の音量の分のみ左から塗る（正常系）
test("test_recording_waveform_when_reduced_motion", async () => {
  // 準備
  mockReducedMotion(true);
  meter.read.mockReturnValue(0.5);
  // 実行
  const { host } = renderWaveform();
  // 検証
  await vi.waitFor(() => {
    expect(paintedColor(host, METER_FIRST_X)).toEqual(RECORDING_COLOR);
  }, WAIT_OPTIONS);
  expect(paintedColor(host, METER_LAST_X)).toEqual(REST_COLOR);
});

// 録音中の設定の変更を反映する（正常系）
test("test_recording_waveform_when_reduced_motion_changed", async () => {
  // 準備
  const reducedMotion = mockReducedMotion(false);
  const { host } = renderWaveform();
  await sleep(200);
  expect(paintedHeight(host, METER_FIRST_X)).toBe(0);
  // 実行
  reducedMotion.change(true);
  // 検証
  await vi.waitFor(() => {
    expect(paintedHeight(host, METER_FIRST_X)).toBeGreaterThan(0);
  });
  expect(paintedHeight(host, METER_FIRST_X)).toBe(paintedHeight(host, METER_LAST_X));
});

// 画面へ戻ったら取得を再開する（正常系）
test("test_recording_waveform_when_returned_to_page", () => {
  // 準備
  renderWaveform();
  vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  // 実行
  document.dispatchEvent(new Event("visibilitychange"));
  // 検証
  expect(meter.resume).toHaveBeenCalledTimes(1);
});

// 画面が隠れている間と戻った直後は、途切れと判定しない（正常系）
test("test_recording_waveform_when_hidden", async () => {
  // 準備
  const { host } = renderWaveform();
  await sleep(100);
  const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
  meter.read.mockReturnValue(null);
  // 実行
  await sleep(1200);
  expect(findCanvas(host)).not.toBeNull();
  visibility.mockReturnValue("visible");
  document.dispatchEvent(new Event("visibilitychange"));
  await sleep(200);
  // 検証
  expect(findCanvas(host)).not.toBeNull();
  expect(log.warn).not.toHaveBeenCalled();
});

// 次の操作で取得を始める（正常系）
test("test_recording_waveform_when_clicked", () => {
  // 準備
  renderWaveform();
  // 実行
  document.body.click();
  // 検証
  expect(meter.resume).toHaveBeenCalledTimes(1);
});

// 一時停止中に幅が変わったら描き直す（正常系）
test("test_recording_waveform_when_paused_and_resized", async () => {
  // 準備
  const { host, update } = renderWaveform();
  await sleep(200);
  update({ paused: true });
  await sleep(100);
  // 実行
  host.style.width = "120px";
  // 検証
  await vi.waitFor(() => {
    expect(findCanvas(host)?.width).toBe(120);
    expect(paintedHeight(host, 118)).toBeGreaterThan(30);
  });
});

// 一時停止中に明暗が変わったら描き直す（正常系）
test("test_recording_waveform_when_paused_and_color_scheme_changed", async () => {
  // 準備
  const { host, update } = renderWaveform();
  await sleep(200);
  update({ paused: true });
  await sleep(100);
  // 実行
  update({ paused: true, scheme: "dark" });
  // 検証
  await vi.waitFor(() => {
    expect(paintedColor(host, LAST_BAR_X)).toEqual(PAUSED_DARK_COLOR);
  });
});

// 取得を始められない場合は表示しない（異常系）
test("test_recording_waveform_when_unavailable", async () => {
  // 準備
  vi.mocked(openAudioLevelMeter).mockReturnValue(null);
  // 実行
  const { host } = renderWaveform();
  // 検証
  await vi.waitFor(() => {
    expect(openAudioLevelMeter).toHaveBeenCalledTimes(1);
    expect(findCanvas(host)).toBeNull();
  });
});

// 取得が途切れたら消え、戻れば表示する（異常系）
test("test_recording_waveform_when_stalled", async () => {
  // 準備
  meter.read.mockReturnValue(null);
  const { host } = renderWaveform();
  expect(findCanvas(host)).not.toBeNull();
  // 実行・検証
  await vi.waitFor(() => {
    expect(findCanvas(host)).toBeNull();
  }, WAIT_OPTIONS);
  expect(log.warn).toHaveBeenCalledTimes(1);
  meter.read.mockReturnValue(0.8);
  await vi.waitFor(() => {
    expect(paintedHeight(host, LAST_BAR_X)).toBeGreaterThan(30);
  });
});

// アンマウントで取得を終える（正常系）
test("test_recording_waveform_unmount", async () => {
  // 準備
  const { unmount } = renderWaveform();
  await sleep(100);
  // 実行
  unmount();
  meter.read.mockClear();
  await sleep(200);
  // 検証
  expect(meter.close).toHaveBeenCalledTimes(1);
  expect(meter.read).not.toHaveBeenCalled();
});
