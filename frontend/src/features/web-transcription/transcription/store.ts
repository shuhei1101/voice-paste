import { create } from "zustand";

import type { JobStatusResult } from "@/shared/adapters/api-client";
import { readStorage, writeStorage } from "@/shared/adapters/browser-storage";
import { deleteKeptAudio, type KeptAudio, saveKeptAudio } from "@/shared/adapters/kept-audio-db";

import { FOLLOW_SETTINGS, MAX_RESULTS, STORAGE_KEYS } from "./constants";
import { isExpired, type OptionChoice, type PresetNotFound, type SendError } from "./send-rules";

/** 結果 1 件の状態。API の状態に、結果が無いこと（404）を加える */
export type ResultState = "queued" | "running" | "done" | "failed" | "not_found";

/** 画面が持つ結果 1 件。失敗・結果消失の件は画面を開いている間だけ持つ */
export type ResultEntry = {
  jobId: string;
  state: ResultState;
  source: string;
  durationSec: number | null;
  sentAt: string;
  text: string | null;
  progress: number;
  reportsProgress: boolean;
  error: string | null;
};

/** 録音中・一時停止中の状態 */
export type Recording = { status: "recording" | "paused"; elapsedSec: number };

/** 送信した時点のプリセットの表示文言とオプション */
export type SentWith = { presetLabel: string; options: OptionChoice };

/** 選んで送信中のファイル */
export type FileSending = { name: string; size: number; percent: number } & SentWith;

type TranscriptionState = {
  selectedPreset: string;
  diarize: boolean;
  lineBreaks: boolean;
  keepScreenOn: boolean;
  kept: KeptAudio | null;
  keptPercent: number;
  keptSentWith: SentWith | null;
  fileSending: FileSending | null;
  recording: Recording | null;
  sendError: SendError | null;
  presetNotFound: PresetNotFound | null;
  limitNotice: boolean;
  results: ResultEntry[];
};

type TranscriptionActions = {
  selectPreset: (name: string) => void;
  setDiarize: (on: boolean) => void;
  setLineBreaks: (on: boolean) => void;
  setKeepScreenOn: (on: boolean) => void;
  setKept: (kept: KeptAudio | null) => Promise<void>;
  updateKept: (patch: Partial<KeptAudio>) => Promise<void>;
  setKeptPercent: (percent: number) => void;
  setKeptSentWith: (sentWith: SentWith | null) => void;
  setFileSending: (fileSending: FileSending | null) => void;
  setFileSendingPercent: (percent: number) => void;
  setRecording: (recording: Recording | null) => void;
  setSendError: (sendError: SendError | null) => void;
  setPresetNotFound: (presetNotFound: PresetNotFound | null) => void;
  setLimitNotice: (limitNotice: boolean) => void;
  addResult: (added: { jobId: string; source: string; durationSec: number | null }) => void;
  applyJobStatus: (jobId: string, status: JobStatusResult) => Promise<void>;
  removeResult: (jobId: string) => void;
};

/** localStorage に記録する結果 1 件 */
type StoredResult = {
  job_id: string;
  state: "queued" | "running" | "done";
  source: string;
  duration_sec: number | null;
  sent_at: string;
  text: string | null;
};

const ON = "1";
const OFF = "0";
const PERCENT = 100;

const toFlag = (on: boolean): string => (on ? ON : OFF);

const isStoredState = (state: ResultState): state is StoredResult["state"] =>
  state === "queued" || state === "running" || state === "done";

const readStoredResults = (): StoredResult[] => {
  try {
    const stored: unknown = JSON.parse(readStorage(STORAGE_KEYS.results) ?? "[]");
    return Array.isArray(stored) ? (stored as StoredResult[]) : [];
  } catch {
    return [];
  }
};

const loadResults = (): ResultEntry[] => {
  const now = Date.now();
  return readStoredResults()
    .filter((stored) => !isExpired(stored.sent_at, now))
    .map((stored) => ({
      jobId: stored.job_id,
      state: stored.state,
      source: stored.source,
      durationSec: stored.duration_sec,
      sentAt: stored.sent_at,
      text: stored.text,
      progress: 0,
      reportsProgress: false,
      error: null,
    }));
};

/** `queued`・`running`・`done` の件だけを記録する（失敗・結果消失の件は画面を開いている間だけ出す） */
const persistResults = (results: ResultEntry[]): void => {
  const stored: StoredResult[] = results.flatMap((entry) =>
    isStoredState(entry.state)
      ? [
          {
            job_id: entry.jobId,
            state: entry.state,
            source: entry.source,
            duration_sec: entry.durationSec,
            sent_at: entry.sentAt,
            text: entry.text,
          },
        ]
      : [],
  );
  writeStorage(STORAGE_KEYS.results, JSON.stringify(stored));
};

const applyStatus = (entry: ResultEntry, status: JobStatusResult): ResultEntry => {
  if (status.kind === "not_found") return { ...entry, state: "not_found" };
  const { job } = status;
  return {
    ...entry,
    state: job.state,
    progress: Math.round(job.progress * PERCENT),
    reportsProgress: job.reports_progress,
    text: job.state === "done" ? job.text : entry.text,
    error: job.state === "failed" ? job.error : entry.error,
  };
};

/** ストアの初期値（端末に記録した選択と結果の一覧を取得する） */
export const initialState = (): TranscriptionState => ({
  selectedPreset: readStorage(STORAGE_KEYS.glossaryPreset) ?? FOLLOW_SETTINGS,
  diarize: readStorage(STORAGE_KEYS.diarize) === ON,
  lineBreaks: readStorage(STORAGE_KEYS.lineBreaks) === ON,
  keepScreenOn: "wakeLock" in navigator && readStorage(STORAGE_KEYS.keepScreenOn) !== OFF,
  kept: null,
  keptPercent: 0,
  keptSentWith: null,
  fileSending: null,
  recording: null,
  sendError: null,
  presetNotFound: null,
  limitNotice: false,
  results: loadResults(),
});

/** 文字起こしの画面の部品どうしで共有する状態と、端末への記録 */
export const useTranscriptionStore = create<TranscriptionState & TranscriptionActions>()((set, get) => ({
  ...initialState(),
  selectPreset: (name) => {
    set({ selectedPreset: name });
    writeStorage(STORAGE_KEYS.glossaryPreset, name);
  },
  setDiarize: (on) => {
    set({ diarize: on });
    writeStorage(STORAGE_KEYS.diarize, toFlag(on));
  },
  setLineBreaks: (on) => {
    set({ lineBreaks: on });
    writeStorage(STORAGE_KEYS.lineBreaks, toFlag(on));
  },
  setKeepScreenOn: (on) => {
    set({ keepScreenOn: on });
    writeStorage(STORAGE_KEYS.keepScreenOn, toFlag(on));
  },
  setKept: async (kept) => {
    set({ kept });
    await (kept === null ? deleteKeptAudio() : saveKeptAudio(kept));
  },
  updateKept: async (patch) => {
    const current = get().kept;
    if (current === null) return;
    const kept = { ...current, ...patch };
    set({ kept });
    await saveKeptAudio(kept);
  },
  setKeptPercent: (percent) => {
    set({ keptPercent: percent });
  },
  setKeptSentWith: (sentWith) => {
    set({ keptSentWith: sentWith });
  },
  setFileSending: (fileSending) => {
    set({ fileSending });
  },
  setFileSendingPercent: (percent) => {
    const current = get().fileSending;
    if (current !== null) set({ fileSending: { ...current, percent } });
  },
  setRecording: (recording) => {
    set({ recording });
  },
  setSendError: (sendError) => {
    set({ sendError });
  },
  setPresetNotFound: (presetNotFound) => {
    set({ presetNotFound });
  },
  setLimitNotice: (limitNotice) => {
    set({ limitNotice });
  },
  addResult: ({ jobId, source, durationSec }) => {
    const added: ResultEntry = {
      jobId,
      state: "queued",
      source,
      durationSec,
      sentAt: new Date().toISOString(),
      text: null,
      progress: 0,
      reportsProgress: false,
      error: null,
    };
    const results = [added, ...get().results].slice(0, MAX_RESULTS);
    set({ results });
    persistResults(results);
  },
  applyJobStatus: async (jobId, status) => {
    const results = get().results.map((entry) => (entry.jobId === jobId ? applyStatus(entry, status) : entry));
    set({ results });
    const lost = status.kind === "not_found" || status.job.state === "failed";
    if (lost && get().kept?.job_id === jobId) {
      await get().updateKept({ state: "not_transcribed" });
    }
    persistResults(get().results);
  },
  removeResult: (jobId) => {
    const results = get().results.filter((entry) => entry.jobId !== jobId);
    set({ results });
    persistResults(results);
  },
}));
