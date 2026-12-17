import type { EngineInfo, GlossaryPresets } from "@/shared/adapters/api-client";
import type { KeptAudio } from "@/shared/adapters/kept-audio-db";
import { formatBytes } from "@/shared/lib/format";

import { FOLLOW_SETTINGS, RETENTION_MS } from "./constants";

/** 話者分離・改行の選択 */
export type OptionChoice = { diarize: boolean; lineBreaks: boolean };

/** 話者分離・改行の API の名前 */
export type TranscriptionOption = "diarize" | "line_breaks";

/** 画面に出すエラーの見出しと本文 */
export type SendError = { title: string; body: string };

/** 一覧に無いプリセットで断られた送信（録った音声の `fileName` は null） */
export type PresetNotFound = { name: string; fileName: string | null };

const OPTION_LABELS = { diarize: "話者分離", line_breaks: "改行" } as const satisfies Record<
  TranscriptionOption,
  string
>;

const OPTION_NAMES = Object.keys(OPTION_LABELS) as TranscriptionOption[];

const STATUS_UNSUPPORTED_MEDIA = 415;
const STATUS_TOO_LARGE = 413;

/** 「設定に従う」には一覧の `active` を添える */
export const presetLabel = (name: string, presets: GlossaryPresets | undefined): string => {
  if (name !== FOLLOW_SETTINGS) return name;
  return presets === undefined ? "設定に従う" : `設定に従う（${presets.active}）`;
};

/** 一覧の取得に失敗したときは端末に記録した名前を残したまま「設定に従う」で送信する */
export const presetForSend = (selected: string, presetsFailed: boolean): string =>
  presetsFailed ? FOLLOW_SETTINGS : selected;

/** エンジンが対応して出しているチェックのオンだけを返却する */
export const optionsForSend = (choice: OptionChoice, engine: EngineInfo | undefined): OptionChoice => ({
  diarize: engine?.supports_diarize === true && choice.diarize,
  lineBreaks: engine?.supports_line_breaks === true && choice.lineBreaks,
});

/** オンのオプションを `・話者分離`・`・改行` の順で連ねる */
export const optionsSuffix = (options: OptionChoice): string =>
  `${options.diarize ? `・${OPTION_LABELS.diarize}` : ""}${options.lineBreaks ? `・${OPTION_LABELS.line_breaks}` : ""}`;

/** 送信の失敗のステータスから、見出しと本文を作る */
export const errorForStatus = (params: { status: number; name: string; size: number; isFile: boolean }): SendError => {
  const { status, name, size, isFile } = params;
  if (status === STATUS_UNSUPPORTED_MEDIA) {
    return { title: "非対応形式", body: `${name} は未送信。対応形式: WAV・MP3・webm・ogg・mp4` };
  }
  if (status === STATUS_TOO_LARGE) {
    return {
      title: "ファイルサイズ超過",
      body: `${name}（${formatBytes(size)}）は未送信。上限: 100 MB 未満。MP3 等に圧縮して再選択`,
    };
  }
  const kept = isFile ? "" : "音声は端末内に保存済み。";
  return { title: "送信失敗", body: `PC の voice-paste に接続不可。${kept}PC の起動を確認後に再送信` };
};

/** 一覧に無いプリセットのエラーの本文 */
export const presetNotFoundBody = (notFound: PresetNotFound): string => {
  const deleted = `「${notFound.name}」は PC の設定から削除済みのため、`;
  const reset = "一覧を再取得し、「設定に従う」に戻しました。プリセットを確認して、";
  if (notFound.fileName === null) {
    return `${deleted}録った音声は未送信です。${reset}再送信してください。`;
  }
  return `${deleted}${notFound.fileName} は未送信です。${reset}ファイルをもう一度選択してください。`;
};

const detailOf = (text: string): string => {
  try {
    const parsed: unknown = JSON.parse(text);
    if (typeof parsed === "object" && parsed !== null && "detail" in parsed) return String(parsed.detail);
    return "";
  } catch {
    return "";
  }
};

/** 422 の本文の `detail` に含まれる対応していないオプション。判定できなければ送信したオンのオプション */
export const unsupportedOptions = (text: string, sent: OptionChoice): TranscriptionOption[] => {
  const detail = detailOf(text);
  const named = OPTION_NAMES.filter((name) => detail.includes(name));
  if (named.length > 0) return named;
  return [...(sent.diarize ? (["diarize"] as const) : []), ...(sent.lineBreaks ? (["line_breaks"] as const) : [])];
};

/** 非対応のオプションのエラー */
export const optionUnsupportedError = (options: TranscriptionOption[], fileName: string | null): SendError => {
  const names = options.map((name) => OPTION_LABELS[name]).join("と");
  const head = `今のエンジンは${names}に対応していないため、`;
  const body =
    fileName === null
      ? `${head}録った音声は未送信です。指定を確認して、再送信してください。`
      : `${head}${fileName} は未送信です。指定を確認して、ファイルをもう一度選択してください。`;
  return { title: "非対応のオプション", body };
};

const RESEND_STATES: ReadonlySet<KeptAudio["state"]> = new Set([
  "send_failed",
  "preset_not_found",
  "option_unsupported",
  "not_transcribed",
]);

/** 端末内の音声が送信失敗・未送信・文字起こし前か */
export const keptNeedsResend = (kept: KeptAudio | null): boolean => kept !== null && RESEND_STATES.has(kept.state);

/** 保存した日時から `RETENTION_MS` を過ぎたか */
export const isExpired = (iso: string, now: number): boolean => now - new Date(iso).getTime() > RETENTION_MS;
