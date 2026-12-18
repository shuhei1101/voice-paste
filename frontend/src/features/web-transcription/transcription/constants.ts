/** この大きさ以上のファイルは送信せずに断る（API の本文の上限と同じ値） */
export const BODY_LIMIT_BYTES = 100_000_000;

/** 録った時間がこの秒数に達したら録音を止めて送信する */
export const RECORDING_LIMIT_SEC = 1800;

/** 録音のビットレート（30 分の録音が本文の上限に収まる値） */
export const AUDIO_BITS_PER_SECOND = 32000;

/** 残りがこの秒数未満で残り時間を強調する */
export const LOW_REMAINING_SEC = 60;

/** 録音の形式の候補（前から順に対応する形式を使用する） */
export const MIME_CANDIDATES = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"] as const;

/** 終わっていない件の結果を取得する間隔 */
export const POLL_INTERVAL_MS = 2000;

/** 端末内の音声と結果を保存する期間（7 日） */
export const RETENTION_MS = 7 * 24 * 60 * 60 * 1000;

/** 結果の件数の上限（超えたら送信日時が前の件から削除する） */
export const MAX_RESULTS = 10;

/** コピー済みの表示の時間 */
export const COPIED_MS = 2000;

/** 「設定に従う」の値（PC の設定で選択中のプリセットで補正する） */
export const FOLLOW_SETTINGS = "";

/** 画面で録った音声の元の名前 */
export const RECORDED_SOURCE = "画面録音";

/** 端末に記録する localStorage のキー。チェックの値はオンが `1`、オフが `0` */
export const STORAGE_KEYS = {
  glossaryPreset: "voice-paste.glossary_preset",
  diarize: "voice-paste.diarize",
  lineBreaks: "voice-paste.line_breaks",
  keepScreenOn: "voice-paste.keep_screen_on",
  results: "voice-paste.results",
} as const;

/** 端末内の音声の失敗の状態の文言 */
export const KEPT_ERROR_LABELS = {
  send_failed: "送信失敗",
  preset_not_found: "未送信",
  option_unsupported: "未送信",
  not_transcribed: "文字起こし前",
} as const;

/** クリップボードへ書き込めなかったときに結果の下へ出す文言 */
export const COPY_FAILED_TEXT = "コピーできませんでした。ブラウザがクリップボードへの書き込みを許可していません。";
