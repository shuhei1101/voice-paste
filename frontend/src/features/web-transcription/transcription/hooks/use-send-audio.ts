import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { uploadAudio, type UploadResult } from "@/shared/adapters/api-client";
import type { KeptAudioState } from "@/shared/adapters/kept-audio-db";
import { formatName } from "@/shared/lib/format";

import { BODY_LIMIT_BYTES, FOLLOW_SETTINGS, RECORDED_SOURCE } from "../constants";
import { engineQueryOptions, glossaryPresetsQueryOptions, invalidateEngine, invalidateGlossaryPresets } from "../queries";
import {
  errorForStatus,
  type OptionChoice,
  optionsForSend,
  optionUnsupportedError,
  presetForSend,
  presetLabel,
  unsupportedOptions,
} from "../send-rules";
import { type SentWith, useTranscriptionStore } from "../store";
import type { RecordedAudio } from "./use-recorder";

/** 送信した音声。端末内の音声は `file` が null */
type Sent = { file: File | null; preset: string; options: OptionChoice; size: number; durationSec: number | null };

const STATUS_ACCEPTED = 202;
const STATUS_BAD_REQUEST = 400;
const STATUS_UNPROCESSABLE = 422;

/** 選んだファイルと録った音声の送信と、送信の結果の反映 */
export const useSendAudio = () => {
  const queryClient = useQueryClient();
  const presets = useQuery(glossaryPresetsQueryOptions());
  const engine = useQuery(engineQueryOptions());
  const { mutateAsync: upload } = useMutation({ mutationFn: uploadAudio });

  /** 送信した時点の選択から、送信するプリセット・オプションと表示の文言を決める */
  const currentSend = (): { preset: string; sentWith: SentWith } => {
    const { selectedPreset, diarize, lineBreaks } = useTranscriptionStore.getState();
    const preset = presetForSend(selectedPreset, presets.isError);
    const options = optionsForSend({ diarize, lineBreaks }, engine.data);
    return { preset, sentWith: { presetLabel: presetLabel(preset, presets.data), options } };
  };

  const keptStateFor = (result: UploadResult, sent: Sent): KeptAudioState => {
    if (result.status === STATUS_ACCEPTED && result.jobId !== null) return "sent";
    if (result.status === STATUS_BAD_REQUEST && sent.preset !== FOLLOW_SETTINGS) return "preset_not_found";
    if (result.status === STATUS_UNPROCESSABLE) return "option_unsupported";
    return "send_failed";
  };

  const applyResult = (result: UploadResult, sent: Sent): void => {
    const store = useTranscriptionStore.getState();
    const fileName = sent.file?.name ?? null;
    const name = fileName ?? RECORDED_SOURCE;
    switch (keptStateFor(result, sent)) {
      case "sent":
        store.setSendError(null);
        store.addResult({ jobId: result.jobId ?? "", source: name, durationSec: sent.durationSec });
        return;
      case "preset_not_found":
        store.setSendError(null);
        store.selectPreset(FOLLOW_SETTINGS);
        store.setPresetNotFound({ name: sent.preset, fileName });
        void invalidateGlossaryPresets(queryClient);
        return;
      case "option_unsupported":
        store.setSendError(optionUnsupportedError(unsupportedOptions(result.text, sent.options), fileName));
        void invalidateEngine(queryClient);
        return;
      default:
        store.setSendError(errorForStatus({ status: result.status, name, size: sent.size, isFile: sent.file !== null }));
    }
  };

  /** 端末内の音声を送信し、結果を端末内の音声にも残す */
  const sendKept = async (): Promise<void> => {
    const store = useTranscriptionStore.getState();
    const { kept } = store;
    if (kept === null) return;
    const { preset, sentWith } = currentSend();
    store.setKeptPercent(0);
    store.setKeptSentWith(sentWith);
    store.setPresetNotFound(null);
    const result = await upload({
      blob: kept.blob,
      filename: `recording.${formatName(kept.mime_type)}`,
      glossaryPreset: preset,
      options: sentWith.options,
      onProgress: store.setKeptPercent,
    });
    store.setLimitNotice(false);
    const sent: Sent = { file: null, preset, options: sentWith.options, size: kept.size_bytes, durationSec: kept.duration_sec };
    const state = keptStateFor(result, sent);
    applyResult(result, sent);
    await store.updateKept({ state, job_id: state === "sent" ? result.jobId : null });
  };

  const sendFile = async (file: File): Promise<void> => {
    const store = useTranscriptionStore.getState();
    store.setSendError(null);
    store.setPresetNotFound(null);
    // 本文の上限以上は送信せずに断る
    if (file.size >= BODY_LIMIT_BYTES) {
      store.setSendError(errorForStatus({ status: 413, name: file.name, size: file.size, isFile: true }));
      return;
    }
    const { preset, sentWith } = currentSend();
    store.setFileSending({ name: file.name, size: file.size, percent: 0, ...sentWith });
    const result = await upload({
      blob: file,
      filename: file.name,
      glossaryPreset: preset,
      options: sentWith.options,
      onProgress: store.setFileSendingPercent,
    });
    store.setFileSending(null);
    applyResult(result, { file, preset, options: sentWith.options, size: file.size, durationSec: null });
  };

  const sendRecorded = async (recorded: RecordedAudio): Promise<void> => {
    await useTranscriptionStore.getState().setKept({
      blob: recorded.blob,
      mime_type: recorded.mimeType,
      recorded_at: new Date().toISOString(),
      duration_sec: recorded.durationSec,
      size_bytes: recorded.blob.size,
      state: "sending",
      job_id: null,
    });
    await sendKept();
  };

  const resendKept = async (): Promise<void> => {
    const store = useTranscriptionStore.getState();
    const { kept } = store;
    if (kept === null) return;
    store.setSendError(null);
    if (kept.job_id !== null) store.removeResult(kept.job_id);
    await store.updateKept({ state: "sending", job_id: null });
    await sendKept();
  };

  return { sendFile, sendRecorded, resendKept };
};
