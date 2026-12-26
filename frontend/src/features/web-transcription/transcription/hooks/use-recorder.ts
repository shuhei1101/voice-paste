import { useEffect, useRef, useState } from "react";

import { AUDIO_BITS_PER_SECOND, MIME_CANDIDATES, RECORDING_LIMIT_SEC } from "../constants";
import { useTranscriptionStore } from "../store";

/** 止まった録音 */
export type RecordedAudio = { blob: Blob; mimeType: string; durationSec: number };

type UseRecorderParams = {
  onFinished: (recorded: RecordedAudio) => void;
  onDiscarded: () => void;
};

/** 録っている 1 回分の録音 */
type Session = {
  recorder: MediaRecorder;
  stream: MediaStream;
  chunks: Blob[];
  timer: ReturnType<typeof setInterval>;
  /** 一時停止までに録った時間の合計 */
  recordedMs: number;
  /** 今の録音の区間を始めた時刻。一時停止中は null */
  segmentStartedAt: number | null;
  discarded: boolean;
};

const TICK_MS = 1000;
const MS_PER_SEC = 1000;

/** 一時停止の間を含まずに録った秒数（上限で頭打ち） */
const recordedSec = (session: Session): number => {
  const segmentMs = session.segmentStartedAt === null ? 0 : Date.now() - session.segmentStartedAt;
  return Math.min(Math.floor((session.recordedMs + segmentMs) / MS_PER_SEC), RECORDING_LIMIT_SEC);
};

const supportedMimeType = (): string | undefined =>
  MIME_CANDIDATES.find((candidate) => MediaRecorder.isTypeSupported(candidate));

const release = (session: Session): void => {
  clearInterval(session.timer);
  for (const track of session.stream.getTracks()) track.stop();
};

/** マイクの録音の開始・一時停止・再開・停止・破棄と、上限での停止 */
export const useRecorder = ({ onFinished, onDiscarded }: UseRecorderParams) => {
  /** 録音中・一時停止中の音声（波形の表示に使用する） */
  const [stream, setStream] = useState<MediaStream | null>(null);
  const sessionRef = useRef<Session | null>(null);
  const callbacksRef = useRef({ onFinished, onDiscarded });

  useEffect(() => {
    callbacksRef.current = { onFinished, onDiscarded };
  });

  // アンマウントしたらマイクとタイマーを止める
  useEffect(
    () => () => {
      if (sessionRef.current !== null) release(sessionRef.current);
    },
    [],
  );

  const stop = (): void => {
    const session = sessionRef.current;
    if (session === null || session.recorder.state === "inactive") return;
    session.recorder.stop();
  };

  const tick = (): void => {
    const session = sessionRef.current;
    if (session === null) return;
    const elapsedSec = recordedSec(session);
    const store = useTranscriptionStore.getState();
    const status = session.segmentStartedAt === null ? "paused" : "recording";
    store.setRecording({ status, elapsedSec });
    if (elapsedSec >= RECORDING_LIMIT_SEC) {
      store.setLimitNotice(true);
      stop();
    }
  };

  const finish = (session: Session): void => {
    const durationSec = recordedSec(session);
    release(session);
    sessionRef.current = null;
    setStream(null);
    useTranscriptionStore.getState().setRecording(null);
    if (session.discarded) {
      callbacksRef.current.onDiscarded();
      return;
    }
    const { mimeType } = session.recorder;
    callbacksRef.current.onFinished({ blob: new Blob(session.chunks, { type: mimeType }), mimeType, durationSec });
  };

  const start = async (): Promise<void> => {
    const store = useTranscriptionStore.getState();
    store.setSendError(null);
    store.setPresetNotFound(null);
    let opened: MediaStream;
    try {
      opened = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      store.setSendError({ title: "マイク使用不可", body: "ブラウザのマイクの許可を確認" });
      return;
    }
    const mimeType = supportedMimeType();
    const recorder = new MediaRecorder(opened, {
      // 対応する形式が無いときは mimeType を指定せず、ブラウザの既定の形式で録る
      ...(mimeType === undefined ? {} : { mimeType }),
      audioBitsPerSecond: AUDIO_BITS_PER_SECOND,
    });
    const session: Session = {
      recorder,
      stream: opened,
      chunks: [],
      timer: setInterval(tick, TICK_MS),
      recordedMs: 0,
      segmentStartedAt: Date.now(),
      discarded: false,
    };
    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) session.chunks.push(event.data);
    };
    recorder.onstop = () => {
      finish(session);
    };
    sessionRef.current = session;
    recorder.start();
    setStream(opened);
    store.setRecording({ status: "recording", elapsedSec: 0 });
  };

  const togglePause = (): void => {
    const session = sessionRef.current;
    if (session === null) return;
    if (session.recorder.state === "recording" && session.segmentStartedAt !== null) {
      session.recorder.pause();
      session.recordedMs += Date.now() - session.segmentStartedAt;
      session.segmentStartedAt = null;
      useTranscriptionStore.getState().setRecording({ status: "paused", elapsedSec: recordedSec(session) });
      return;
    }
    if (session.recorder.state === "paused") {
      session.recorder.resume();
      session.segmentStartedAt = Date.now();
      useTranscriptionStore.getState().setRecording({ status: "recording", elapsedSec: recordedSec(session) });
    }
  };

  const discard = (): void => {
    const session = sessionRef.current;
    if (session === null) return;
    session.discarded = true;
    stop();
  };

  return { start, togglePause, stop, discard, stream };
};
