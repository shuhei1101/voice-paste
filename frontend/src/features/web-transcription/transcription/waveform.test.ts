import { drawBars, drawMeter } from "./waveform";

type Bar = { x: number; y: number; width: number; height: number; color: string };

/** 塗った棒を記録する描画先 */
function fakeContext() {
  const bars: Bar[] = [];
  let pending: Omit<Bar, "color">[] = [];
  const setTransform = vi.fn();
  const context = {
    fillStyle: "",
    setTransform,
    clearRect: vi.fn(),
    beginPath: () => {
      pending = [];
    },
    roundRect: (x: number, y: number, width: number, height: number) => {
      pending.push({ x, y, width, height });
    },
    fill: () => {
      bars.push(...pending.map((bar) => ({ ...bar, color: context.fillStyle })));
    },
  };
  return { context: context as unknown as CanvasRenderingContext2D, bars, setTransform };
}

const COLOR = "red";
const REST_COLOR = "gray";

// 右端を最新の音量にして並べる（正常系）
test("test_draw_bars", () => {
  // 準備
  const { context, bars, setTransform } = fakeContext();
  // 実行
  drawBars({ context, levels: [0.5, 1], size: { width: 20, height: 48, scale: 2 }, color: COLOR });
  // 検証
  expect(bars).toEqual([
    { x: 17, y: 0, width: 3, height: 48, color: COLOR },
    { x: 12, y: 12, width: 3, height: 24, color: COLOR },
  ]);
  expect(setTransform).toHaveBeenCalledWith(2, 0, 0, 2, 0, 0);
});

// 無音の棒は最小の高さになる（正常系）
test("test_draw_bars_when_silent", () => {
  // 準備
  const { context, bars } = fakeContext();
  // 実行
  drawBars({ context, levels: [0], size: { width: 20, height: 48, scale: 1 }, color: COLOR });
  // 検証
  expect(bars.map((bar) => bar.height)).toEqual([2]);
});

// 左端からはみ出す棒を描かない（正常系）
test("test_draw_bars_when_overflow", () => {
  // 準備
  const { context, bars } = fakeContext();
  // 実行
  drawBars({ context, levels: Array.from({ length: 10 }, () => 1), size: { width: 20, height: 48, scale: 1 }, color: COLOR });
  // 検証
  expect(bars.map((bar) => bar.x)).toEqual([17, 12, 7, 2]);
});

// 今の音量の分のみ左から塗る（正常系）
test("test_draw_meter", () => {
  // 準備
  const { context, bars } = fakeContext();
  // 実行
  drawMeter({ context, level: 0.3, size: { width: 48, height: 48, scale: 1 }, color: COLOR, restColor: REST_COLOR });
  // 検証
  const sorted = [...bars].sort((a, b) => a.x - b.x);
  expect(sorted.map((bar) => bar.color)).toEqual([
    ...Array.from({ length: 3 }, () => COLOR),
    ...Array.from({ length: 7 }, () => REST_COLOR),
  ]);
  expect(new Set(sorted.map((bar) => bar.height)).size).toBe(1);
  expect(sorted[0]?.height).toBeCloseTo(28.8);
});

// 無音では塗らない（正常系）
test("test_draw_meter_when_silent", () => {
  // 準備
  const { context, bars } = fakeContext();
  // 実行
  drawMeter({ context, level: 0, size: { width: 48, height: 48, scale: 1 }, color: COLOR, restColor: REST_COLOR });
  // 検証
  expect(bars).toHaveLength(10);
  expect(bars.every((bar) => bar.color === REST_COLOR)).toBe(true);
});
