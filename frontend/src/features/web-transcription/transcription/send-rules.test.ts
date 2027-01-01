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

// 未選択は「設定に従う」に有効なプリセットの名前を付け、選択済みはその名前を返却する（正常系）
test("test_preset_label", () => {
  // 実行・検証
  expect(presetLabel("", { presets: ["会議"], active: "会議" })).toBe("設定に従う（会議）");
  expect(presetLabel("", undefined)).toBe("設定に従う");
  expect(presetLabel("会議", { presets: ["会議"], active: "会議" })).toBe("会議");
});

// 一覧の取得に失敗している場合は、選択済みでも「設定に従う」で送信する（異常系）
test("test_preset_for_send_when_fetch_failed", () => {
  // 実行・検証
  expect(presetForSend("会議", true)).toBe("");
});

// エンジンが対応しないオプションのみを無効にする（正常系）
test("test_options_for_send", () => {
  // 実行・検証
  expect(optionsForSend({ diarize: true, lineBreaks: true }, engine(true, false))).toEqual({
    diarize: true,
    lineBreaks: false,
  });
});

// エンジンの情報が無ければ、全てのオプションを無効にする（異常系）
test("test_options_for_send_when_engine_unknown", () => {
  // 実行・検証
  expect(optionsForSend({ diarize: true, lineBreaks: true }, undefined)).toEqual({
    diarize: false,
    lineBreaks: false,
  });
});

// 有効なオプションの名前を「・」でつないで返却する（正常系）
test("test_options_suffix", () => {
  // 実行・検証
  expect(optionsSuffix({ diarize: true, lineBreaks: true })).toBe("・話者分離・改行");
});

// 415 は非対応形式のエラーにし、本文にファイルの名前を含める（異常系）
test("test_error_for_status_when_unsupported_media", () => {
  // 実行
  const error = errorForStatus({ status: 415, name: "a.flac", size: 1000, isFile: true });

  // 検証
  expect(error.title).toBe("非対応形式");
  expect(error.body).toContain("a.flac は未送信");
});

// 413 はファイルサイズ超過のエラーにし、本文にファイルの名前と大きさを含める（異常系）
test("test_error_for_status_when_too_large", () => {
  // 実行
  const error = errorForStatus({ status: 413, name: "b.wav", size: 120_000_000, isFile: true });

  // 検証
  expect(error.title).toBe("ファイルサイズ超過");
  expect(error.body).toContain("b.wav（120 MB）");
});

// 録音の送信で接続できなければ、送信失敗のエラーにし、音声が端末内に保存済みであることを含める（異常系）
test("test_error_for_status_when_recorded", () => {
  // 実行
  const error = errorForStatus({ status: 0, name: "画面録音", size: 1000, isFile: false });

  // 検証
  expect(error.title).toBe("送信失敗");
  expect(error.body).toContain("音声は端末内に保存済み。");
});

// ファイルの送信でプリセットが削除済みなら、未送信の理由とファイルの再選択の案内を返却する（異常系）
test("test_preset_not_found_body_when_file", () => {
  // 実行
  const body = presetNotFoundBody({ name: "会議", fileName: "a.mp3" });

  // 検証
  expect(body.startsWith("「会議」は PC の設定から削除済みのため、a.mp3 は未送信です。")).toBe(true);
  expect(body.endsWith("ファイルをもう一度選択してください。")).toBe(true);
});

// 応答の詳細に含まれる非対応のオプションのみを返却する（異常系）
test("test_unsupported_options", () => {
  // 実行・検証
  expect(
    unsupportedOptions(JSON.stringify({ detail: "line_breaks is not supported" }), {
      diarize: true,
      lineBreaks: true,
    }),
  ).toEqual(["line_breaks"]);
});

// 応答が JSON でなければ、有効にしていたオプションを非対応として返却する（異常系）
test("test_unsupported_options_when_not_json", () => {
  // 実行・検証
  expect(unsupportedOptions("Bad", { diarize: true, lineBreaks: false })).toEqual(["diarize"]);
});

// 非対応のオプションの名前をつなぎ、録った音声が未送信であることを本文に含める（異常系）
test("test_option_unsupported_error", () => {
  // 実行
  const error = optionUnsupportedError(["diarize", "line_breaks"], null);

  // 検証
  expect(error.title).toBe("非対応のオプション");
  expect(error.body.startsWith("今のエンジンは話者分離と改行に対応していないため、録った音声は未送信です。")).toBe(true);
});

// 文字起こし前の音声のみ、再送信が必要と判定する（正常系）
test("test_kept_needs_resend", () => {
  // 実行・検証
  expect(keptNeedsResend(kept("not_transcribed"))).toBe(true);
  expect(keptNeedsResend(kept("sent"))).toBe(false);
  expect(keptNeedsResend(null)).toBe(false);
});

// 7 日を超えたら期限切れと判定し、7 日ちょうどは期限内と判定する（正常系）
test("test_is_expired", () => {
  // 準備
  const now = Date.parse("2026-03-08T15:04:05.000Z");

  // 実行・検証
  expect(isExpired(new Date(now - 7 * 24 * 60 * 60 * 1000 - 1).toISOString(), now)).toBe(true);
  expect(isExpired(new Date(now - 7 * 24 * 60 * 60 * 1000).toISOString(), now)).toBe(false);
});
