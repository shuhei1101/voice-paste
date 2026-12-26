// PR 438 の画面モックの波形。決めた音量の並びを canvas に描く（マイクは使用しない）。
// ?motion=reduce は端末の「動きを減らす」設定、?wave=still は撮影用に動きを止めた表示

const SAMPLE_MS = 50;
const BAR_WIDTH = 3;
const BAR_GAP = 2;
const BAR_MIN = 2;
const BAR_RADIUS = 1;
const METER_HEIGHT = 0.6;
/** 音量の並びの周期（SAMPLE_MS ごとの本数）と、そのうち話している本数 */
const CYCLE = 64;
const TALK = 46;
const STILL_AT = 1000;

const params = new URLSearchParams(location.search);
const settings = {
  motion: params.get("motion") === "reduce" || (!params.has("motion") && matchMedia("(prefers-reduced-motion: reduce)").matches) ? "reduce" : "normal",
  wave: params.get("wave") === "still" ? "still" : "play",
};

/** index 番目の音量（0〜1）。話している区間は音節の山、間は無音に近い値 */
const talkLevel = (index) => {
  const at = ((index % CYCLE) + CYCLE) % CYCLE;
  if (at >= TALK) return 0.03;
  const syllable = Math.abs(Math.sin(at * 0.62)) * 0.55 + Math.abs(Math.sin(at * 1.7 + 0.8)) * 0.35;
  return Math.min(0.12 + syllable * Math.sin((Math.PI * (at + 4)) / (TALK + 8)), 1);
};

const levelAt = (state, index) => (state === "silent" ? 0 : talkLevel(index));

/** 右端を最新にした棒の並び */
const drawBars = ({ context, width, height, state, head, color }) => {
  context.beginPath();
  for (let x = width - BAR_WIDTH, index = head; x >= 0; x -= BAR_WIDTH + BAR_GAP, index -= 1) {
    const bar = Math.max(BAR_MIN, levelAt(state, index) * height);
    context.roundRect(x, (height - bar) / 2, BAR_WIDTH, bar, BAR_RADIUS);
  }
  context.fillStyle = color;
  context.fill();
};

/** 動きを減らす設定: 棒を流さず、今の音量の分だけ左から塗る */
const drawMeter = ({ context, width, height, state, head, color, rest }) => {
  const count = Math.floor((width + BAR_GAP) / (BAR_WIDTH + BAR_GAP));
  const lit = Math.round(levelAt(state, head) * count);
  const bar = height * METER_HEIGHT;
  for (let i = 0; i < count; i += 1) {
    context.beginPath();
    context.roundRect(i * (BAR_WIDTH + BAR_GAP), (height - bar) / 2, BAR_WIDTH, bar, BAR_RADIUS);
    context.fillStyle = i < lit ? color : rest;
    context.fill();
  }
};

const draw = (canvas, head) => {
  const { clientWidth: width, clientHeight: height } = canvas;
  if (width === 0) return;
  const scale = devicePixelRatio;
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  const context = canvas.getContext("2d");
  context.scale(scale, scale);
  const style = getComputedStyle(canvas);
  const reduce = (canvas.dataset.waveMotion ?? settings.motion) === "reduce";
  (reduce ? drawMeter : drawBars)({
    context, width, height, head,
    state: canvas.dataset.waveState,
    color: style.getPropertyValue("--wave-color"),
    rest: style.getPropertyValue("--wave-rest"),
  });
};

let head = STILL_AT;
const isShown = (state) => [...document.querySelectorAll(`canvas[data-wave-state="${state}"]`)].some((canvas) => canvas.clientWidth > 0);
/** 画面で一時停止中か（部品の見本は、録音中と一時停止中を同時に並べるため除く） */
const isPaused = () => isShown("paused") && !isShown("talk");

const drawAll = () => {
  const held = isPaused() ? head : STILL_AT;
  document.querySelectorAll("canvas[data-wave-state]").forEach((canvas) => {
    // 一時停止中は、止めた時点の形状のまま動かさない
    draw(canvas, canvas.dataset.waveState === "paused" ? held : head);
  });
};

/** モック専用の操作列のボタンと URL をそろえる */
const setupBar = (name) => {
  const buttons = document.querySelectorAll(`.mock-bar [data-${name}]`);
  const apply = (value) => {
    settings[name] = value;
    buttons.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset[name] === value)));
    const url = new URL(location.href);
    url.searchParams.set(name, value);
    history.replaceState(null, "", url);
    document.documentElement.toggleAttribute("data-wave-still", settings.wave === "still");
    if (settings.wave === "still") head = STILL_AT;
    drawAll();
  };
  buttons.forEach((b) => b.addEventListener("click", () => apply(b.dataset[name])));
  if (buttons.length > 0) apply(settings[name]);
};
setupBar("motion");
setupBar("wave");

new ResizeObserver(drawAll).observe(document.body);
// 場面・明暗の切り替えの後に描き直す
new MutationObserver(drawAll).observe(document.documentElement, { attributes: true, subtree: true, attributeFilter: ["hidden", "data-mantine-color-scheme"] });
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", drawAll);
setInterval(() => {
  if (settings.wave !== "play" || document.hidden || isPaused()) return;
  head += 1;
  drawAll();
}, SAMPLE_MS);
drawAll();
