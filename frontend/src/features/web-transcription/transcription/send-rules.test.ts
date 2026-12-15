import type { KeptAudio } from "@/shared/adapters/kept-audio-db";

import {
  errorForStatus,
  isExpired,
  keptNeedsResend,
  optionsForSend,
  optionsSuffix,
  optionUnsupportedError,
  presetForSend,
  presetLabel,
  presetNotFoundBody,
  unsupportedOptions,
} from "./send-rules";

const engine = (diarize: boolean, lineBreaks: boolean) => ({
  engine: "haas",
  model: "m",
  supports_diarize: diarize,
  supports_line_breaks: lineBreaks,
});

function kept(state: KeptAudio["state"]): KeptAudio {
  return {
    blob: new Blob(["x"]),
    mime_type: "audio/webm",
    recorded_at: "2026-03-01T15:04:05.000Z",
    duration_sec: 3,
    size_bytes: 1,
    state,
    job_id: null,
  };
}

test("test_preset_label", () => {
  expect(presetLabel("", { presets: ["会議"], active: "会議" })).toBe("設定に従う（会議）");
  expect(presetLabel("", undefined)).toBe("設定に従う");
  expect(presetLabel("会議", { presets: ["会議"], active: "会議" })).toBe("会議");
});

test("test_preset_for_send_when_fetch_failed", () => {
  expect(presetForSend("会議", true)).toBe("");
});

test("test_options_for_send", () => {
  expect(optionsForSend({ diarize: true, lineBreaks: true }, engine(true, false))).toEqual({
    diarize: true,
    lineBreaks: false,
  });
});

test("test_options_for_send_when_engine_unknown", () => {
  expect(optionsForSend({ diarize: true, lineBreaks: true }, undefined)).toEqual({
    diarize: false,
    lineBreaks: false,
  });
});

test("test_options_suffix", () => {
  expect(optionsSuffix({ diarize: true, lineBreaks: true })).toBe("・話者分離・改行");
});

test("test_error_for_status_when_unsupported_media", () => {
  const error = errorForStatus({ status: 415, name: "a.flac", size: 1000, isFile: true });

  expect(error.title).toBe("非対応形式");
  expect(error.body).toContain("a.flac は未送信");
});

test("test_error_for_status_when_too_large", () => {
  const error = errorForStatus({ status: 413, name: "b.wav", size: 120_000_000, isFile: true });

  expect(error.title).toBe("ファイルサイズ超過");
  expect(error.body).toContain("b.wav（120 MB）");
});

test("test_error_for_status_when_recorded", () => {
  const error = errorForStatus({ status: 0, name: "画面録音", size: 1000, isFile: false });

  expect(error.title).toBe("送信失敗");
  expect(error.body).toContain("音声は端末内に保存済み。");
});

test("test_preset_not_found_body_when_file", () => {
  const body = presetNotFoundBody({ name: "会議", fileName: "a.mp3" });

  expect(body.startsWith("「会議」は PC の設定から削除済みのため、a.mp3 は未送信です。")).toBe(true);
  expect(body.endsWith("ファイルをもう一度選択してください。")).toBe(true);
});

test("test_unsupported_options", () => {
  expect(
    unsupportedOptions(JSON.stringify({ detail: "line_breaks is not supported" }), {
      diarize: true,
      lineBreaks: true,
    }),
  ).toEqual(["line_breaks"]);
});

test("test_unsupported_options_when_not_json", () => {
  expect(unsupportedOptions("Bad", { diarize: true, lineBreaks: false })).toEqual(["diarize"]);
});

test("test_option_unsupported_error", () => {
  const error = optionUnsupportedError(["diarize", "line_breaks"], null);

  expect(error.title).toBe("非対応のオプション");
  expect(error.body.startsWith("今のエンジンは話者分離と改行に対応していないため、録った音声は未送信です。")).toBe(true);
});

test("test_kept_needs_resend", () => {
  expect(keptNeedsResend(kept("not_transcribed"))).toBe(true);
  expect(keptNeedsResend(kept("sent"))).toBe(false);
  expect(keptNeedsResend(null)).toBe(false);
});

test("test_is_expired", () => {
  const now = Date.parse("2026-03-08T15:04:05.000Z");

  expect(isExpired(new Date(now - 7 * 24 * 60 * 60 * 1000 - 1).toISOString(), now)).toBe(true);
  expect(isExpired(new Date(now - 7 * 24 * 60 * 60 * 1000).toISOString(), now)).toBe(false);
});
