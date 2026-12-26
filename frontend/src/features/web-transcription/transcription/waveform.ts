/** 棒の幅・間隔・最小の高さ・角丸（CSS ピクセル） */
const BAR_WIDTH = 3;
const BAR_GAP = 2;
const BAR_MIN_HEIGHT = 2;
const BAR_RADIUS = 1;

/** 今の音量の表示で、キャンバスの高さに対する棒の高さの割合 */
const METER_HEIGHT_RATIO = 0.6;

/** キャンバスの CSS ピクセルの大きさと、1 CSS ピクセルあたりの画素の数 */
export type CanvasSize = { width: number; height: number; scale: number };

type DrawBarsParams = {
  context: CanvasRenderingContext2D;
  /** 音量の並び（0〜1。末尾が最新） */
  levels: readonly number[];
  size: CanvasSize;
  color: string;
};

type DrawMeterParams = {
  context: CanvasRenderingContext2D;
  /** 今の音量（0〜1） */
  level: number;
  size: CanvasSize;
  color: string;
  /** 塗らない棒の色 */
  restColor: string;
};

const clear = (context: CanvasRenderingContext2D, { width, height, scale }: CanvasSize): void => {
  context.setTransform(scale, 0, 0, scale, 0, 0);
  context.clearRect(0, 0, width, height);
};

/** 音量の並びを、右端を最新にした棒の並びで描く。左端からはみ出す棒は描かない */
export const drawBars = ({ context, levels, size, color }: DrawBarsParams): void => {
  const { width, height } = size;
  clear(context, size);
  context.beginPath();
  [...levels].reverse().forEach((level, index) => {
    const x = width - BAR_WIDTH - index * (BAR_WIDTH + BAR_GAP);
    if (x < 0) return;
    const barHeight = Math.max(BAR_MIN_HEIGHT, level * height);
    context.roundRect(x, (height - barHeight) / 2, BAR_WIDTH, barHeight, BAR_RADIUS);
  });
  context.fillStyle = color;
  context.fill();
};

/** 同じ高さの棒を幅いっぱいに並べ、今の音量の分のみ左から塗る */
export const drawMeter = ({ context, level, size, color, restColor }: DrawMeterParams): void => {
  const { width, height } = size;
  const count = Math.floor((width + BAR_GAP) / (BAR_WIDTH + BAR_GAP));
  const lit = Math.round(level * count);
  const barHeight = height * METER_HEIGHT_RATIO;
  const fillRange = (from: number, to: number, fillStyle: string): void => {
    context.beginPath();
    for (let index = from; index < to; index += 1) {
      context.roundRect(index * (BAR_WIDTH + BAR_GAP), (height - barHeight) / 2, BAR_WIDTH, barHeight, BAR_RADIUS);
    }
    context.fillStyle = fillStyle;
    context.fill();
  };
  clear(context, size);
  fillRange(0, lit, color);
  fillRange(lit, count, restColor);
};
