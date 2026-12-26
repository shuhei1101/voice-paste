import { useComputedColorScheme } from "@mantine/core";
import { useReducedMotion } from "@mantine/hooks";
import { useEffect, useRef, useState } from "react";

import { type AudioLevelMeter, openAudioLevelMeter } from "@/shared/adapters/audio-level";
import { logger } from "@/shared/lib/logger";

import { drawBars, drawMeter } from "../waveform";
import classes from "./recording-waveform.module.css";

const log = logger.create("web-transcription:recording-waveform");

/** 音量を取得する間隔 */
const WAVE_SAMPLE_MS = 50;

/** 保持する音量の件数（幅 2,000 px まで埋まる） */
const WAVE_LEVELS_MAX = 400;

/** 取得が途切れたと判定する時間 */
const WAVE_STALL_MS = 1000;

type RecordingWaveformProps = {
  /** 録音のために開いたマイクの音声 */
  stream: MediaStream;
  paused: boolean;
};

const draw = (canvas: HTMLCanvasElement, levels: readonly number[], reducedMotion: boolean): void => {
  const { clientWidth: width, clientHeight: height } = canvas;
  const context = canvas.getContext("2d");
  if (context === null || width === 0) return;
  const scale = window.devicePixelRatio;
  const pixelWidth = Math.round(width * scale);
  const pixelHeight = Math.round(height * scale);
  // 大きさを代入すると内容が消えるため、変わったときのみ代入する
  if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
  if (canvas.height !== pixelHeight) canvas.height = pixelHeight;
  const style = getComputedStyle(canvas);
  const size = { width, height, scale };
  if (reducedMotion) {
    const restColor = style.getPropertyValue("--waveform-rest-color");
    drawMeter({ context, level: levels.at(-1) ?? 0, size, color: style.color, restColor });
  } else {
    drawBars({ context, levels, size, color: style.color });
  }
};

/** 録音中の音量の波形。取得のたびに再描画せず、canvas へ直接描く。音量を取得できない間は表示しない */
export const RecordingWaveform = ({ stream, paused }: RecordingWaveformProps) => {
  const [available, setAvailable] = useState(true);
  // 初回の描画から設定に合わせる
  const reducedMotion = useReducedMotion(undefined, { getInitialValueInEffect: false });
  const colorScheme = useComputedColorScheme();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const meterRef = useRef<AudioLevelMeter | null>(null);
  const levelsRef = useRef<number[]>([]);
  const lastReadAtRef = useRef(0);

  // 録音の音声から音量の取得を始める
  useEffect(() => {
    const meter = openAudioLevelMeter(stream);
    if (meter === null) {
      setAvailable(false);
      return;
    }
    meterRef.current = meter;
    const onVisibilityChange = (): void => {
      if (document.visibilityState !== "visible") return;
      lastReadAtRef.current = performance.now();
      meter.resume();
    };
    // 開始時の再開を拒否するブラウザで、次の操作から取得を始める
    const onClick = (): void => {
      meter.resume();
    };
    document.addEventListener("visibilitychange", onVisibilityChange);
    document.addEventListener("click", onClick);
    return () => {
      document.removeEventListener("visibilitychange", onVisibilityChange);
      document.removeEventListener("click", onClick);
      meterRef.current = null;
      meter.close();
    };
  }, [stream]);

  // 一時停止していない間、音量を取得して描く
  useEffect(() => {
    if (paused) return;
    let stalled = false;
    lastReadAtRef.current = performance.now();
    const sample = (): void => {
      const meter = meterRef.current;
      if (meter === null) return;
      const level = meter.read();
      if (level !== null) {
        stalled = false;
        lastReadAtRef.current = performance.now();
        levelsRef.current = [...levelsRef.current, level].slice(-WAVE_LEVELS_MAX);
        setAvailable(true);
        if (canvasRef.current !== null) draw(canvasRef.current, levelsRef.current, reducedMotion);
        return;
      }
      // 画面が隠れている間は、ブラウザが取得を止めることがある
      if (stalled || document.visibilityState !== "visible") return;
      if (performance.now() - lastReadAtRef.current <= WAVE_STALL_MS) return;
      stalled = true;
      setAvailable(false);
      log.warn("音量の取得が途切れた");
    };
    const timer = setInterval(sample, WAVE_SAMPLE_MS);
    return () => {
      clearInterval(timer);
    };
  }, [paused, reducedMotion]);

  // 一時停止中も、大きさ・色・動きの設定の変化を反映する
  useEffect(() => {
    const canvas = canvasRef.current;
    if (canvas === null) return;
    let frame = 0;
    const redraw = (): void => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        draw(canvas, levelsRef.current, reducedMotion);
      });
    };
    const observer = new ResizeObserver(redraw);
    observer.observe(canvas);
    redraw();
    return () => {
      observer.disconnect();
      cancelAnimationFrame(frame);
    };
  }, [paused, reducedMotion, colorScheme, available]);

  if (!available) return null;
  return (
    <canvas
      ref={canvasRef}
      className={classes["waveform"]}
      data-paused={paused || undefined}
      data-element="recording_waveform"
      aria-hidden
    />
  );
};
