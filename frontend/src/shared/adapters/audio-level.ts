import { logger } from "@/shared/lib/logger";

const log = logger.create("web-transcription:audio-level");

/** 1 回に確認する波の長さ（48 kHz で約 43 ms） */
const FFT_SIZE = 2048;

/** 波の値の無音 */
const SILENCE = 128;

/** 開いた音量の取得の操作（iPhone の Safari での動作は未確認） */
export type AudioLevelMeter = {
  /** 今の音量（0〜1）。取得が止まっていれば null */
  read: () => number | null;
  /** 止まっている取得を再開する */
  resume: () => void;
  /** 取得を終える（録音の音声は止めない） */
  close: () => void;
};

const levelOf = (values: Uint8Array): number => {
  let peak = 0;
  for (const value of values) peak = Math.max(peak, Math.abs(value - SILENCE));
  return Math.min(peak / SILENCE, 1);
};

const closeContext = (context: AudioContext): void => {
  if (context.state !== "closed") void context.close();
};

const createMeter = (context: AudioContext, stream: MediaStream): AudioLevelMeter => {
  const analyser = context.createAnalyser();
  analyser.fftSize = FFT_SIZE;
  // スピーカーへ出力しないよう、destination には接続しない
  context.createMediaStreamSource(stream).connect(analyser);
  const values = new Uint8Array(analyser.fftSize);
  return {
    read: () => {
      if (context.state !== "running") return null;
      analyser.getByteTimeDomainData(values);
      return levelOf(values);
    },
    resume: () => {
      if (context.state === "running" || context.state === "closed") return;
      context.resume().catch((error: unknown) => {
        log.warn("音量の取得を再開できない", { error });
      });
    },
    close: () => {
      closeContext(context);
    },
  };
};

/** 録音の音声から音量の取得を始める。始められなければ null */
export const openAudioLevelMeter = (stream: MediaStream): AudioLevelMeter | null => {
  const Context = (globalThis as { AudioContext?: typeof AudioContext }).AudioContext;
  if (Context === undefined) {
    log.warn("音量の取得に対応しないブラウザ");
    return null;
  }
  let context: AudioContext | null = null;
  try {
    context = new Context();
    const meter = createMeter(context, stream);
    // 利用者の操作の外で作った AudioContext は、ブラウザによって止まった状態で始まる
    meter.resume();
    return meter;
  } catch (error) {
    if (context !== null) closeContext(context);
    log.warn("音量の取得を始められない", { error });
    return null;
  }
};
