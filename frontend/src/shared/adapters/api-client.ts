import { readWebSettings } from "@/shared/adapters/web-settings";
import { logger } from "@/shared/lib/logger";

const log = logger.create("shared:api-client");

/** 応答が `ok` でないこと */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number) {
    super(`API responded with ${String(status)}`);
    this.name = "ApiError";
    this.status = status;
  }
}

/** 画面は `/web/` で開くため、`/web/` からの相対パスで呼ぶ */
export const API_PATHS = {
  transcriptions: "transcriptions",
  glossaryPresets: "glossary-presets",
  engine: "engine",
} as const;

/** `GET /web/glossary-presets` の本文 */
export type GlossaryPresets = { presets: string[]; active: string };

/** `GET /web/engine` の本文 */
export type EngineInfo = {
  engine: string;
  model: string;
  supports_diarize: boolean;
  supports_line_breaks: boolean;
};

/** ジョブの状態 */
export type JobState = "queued" | "running" | "done" | "failed";

/** `GET /web/transcriptions/{job_id}` の 200 の本文 */
export type JobStatus = {
  job_id: string;
  state: JobState;
  progress: number;
  reports_progress: boolean;
  text: string | null;
  error: string | null;
};

/** 結果の取得の戻り値（404 は結果が無いこと） */
export type JobStatusResult = { kind: "found"; job: JobStatus } | { kind: "not_found" };

/** 音声の送信の引数 */
export type UploadParams = {
  blob: Blob;
  filename: string;
  /** 補正に使用するプリセット（「設定に従う」は空文字） */
  glossaryPreset: string;
  /** オンの項目だけ `true` で送信する */
  options: { diarize: boolean; lineBreaks: boolean };
  onProgress: (percent: number) => void;
};

/** 音声の送信の結果。届かない・中断・タイムアウトは `status` 0 */
export type UploadResult = { status: number; jobId: string | null; text: string };

const NOT_FOUND = 404;
const FORM_TRUE = "true";
const MILLISECONDS_PER_SECOND = 1000;

/** 上限を変える設定のキー（ログに出す） */
const TIMEOUT_KEYS = {
  request: "api.web.timeouts.request_sec",
  upload: "api.web.timeouts.upload_sec",
} as const;

/** `AbortSignal.timeout` の時間切れか（実行環境で DOMException の実体が違うため、名前で見分ける） */
const isTimeoutError = (error: unknown): boolean =>
  typeof error === "object" && error !== null && "name" in error && error.name === "TimeoutError";

/** 応答を本文の受信まで待って読む。設定の上限を過ぎたら `TimeoutError` のまま throw する */
const requestWithTimeout = async <T,>(path: string, read: (response: Response) => Promise<T>): Promise<T> => {
  const { requestTimeoutSec } = readWebSettings();
  const init =
    requestTimeoutSec === null ? {} : { signal: AbortSignal.timeout(requestTimeoutSec * MILLISECONDS_PER_SECOND) };
  try {
    return await read(await fetch(path, init));
  } catch (error) {
    if (isTimeoutError(error)) {
      log.warn("応答が上限までに終わらない", {
        path,
        timeoutSec: requestTimeoutSec,
        settingKey: TIMEOUT_KEYS.request,
      });
    }
    throw error;
  }
};

const getJson = <T,>(path: string): Promise<T> =>
  requestWithTimeout(path, async (response) => {
    if (!response.ok) throw new ApiError(response.status);
    return (await response.json()) as T;
  });

/** 用語集のプリセットの一覧を取得する */
export const fetchGlossaryPresets = (): Promise<GlossaryPresets> => getJson<GlossaryPresets>(API_PATHS.glossaryPresets);

/** エンジンの情報を取得する */
export const fetchEngine = (): Promise<EngineInfo> => getJson<EngineInfo>(API_PATHS.engine);

/** ジョブの状態を取得する。404 は結果が無いことを返却する */
export const fetchJobStatus = (jobId: string): Promise<JobStatusResult> =>
  requestWithTimeout<JobStatusResult>(
    `${API_PATHS.transcriptions}/${encodeURIComponent(jobId)}`,
    async (response) => {
      if (response.status === NOT_FOUND) return { kind: "not_found" };
      if (!response.ok) throw new ApiError(response.status);
      return { kind: "found", job: (await response.json()) as JobStatus };
    },
  );

/** 202 の本文の `job_id`。JSON でなければ null */
const parseJobId = (text: string): string | null => {
  try {
    const parsed: unknown = JSON.parse(text);
    if (typeof parsed === "object" && parsed !== null && "job_id" in parsed && typeof parsed.job_id === "string") {
      return parsed.job_id;
    }
    return null;
  } catch {
    return null;
  }
};

const unreachable: UploadResult = { status: 0, jobId: null, text: "" };

/** 音声を multipart で `POST /web/transcriptions` へ送信する（進捗を通知するため XMLHttpRequest で送信する） */
export const uploadAudio = (params: UploadParams): Promise<UploadResult> => {
  const { blob, filename, glossaryPreset, options, onProgress } = params;
  const { uploadTimeoutSec } = readWebSettings();
  return new Promise((resolve) => {
    const request = new XMLHttpRequest();
    request.open("POST", API_PATHS.transcriptions);
    // 送信を始めてから応答を受け取るまでの全体に掛かる
    if (uploadTimeoutSec !== null) request.timeout = uploadTimeoutSec * MILLISECONDS_PER_SECOND;
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100));
    };
    request.onload = () => {
      resolve({ status: request.status, jobId: parseJobId(request.responseText), text: request.responseText });
    };
    request.onerror = () => {
      resolve(unreachable);
    };
    request.onabort = () => {
      resolve(unreachable);
    };
    request.ontimeout = () => {
      log.warn("音声の送信が上限までに終わらない", { timeoutSec: uploadTimeoutSec, settingKey: TIMEOUT_KEYS.upload });
      resolve(unreachable);
    };
    const form = new FormData();
    form.append("audio", blob, filename);
    form.append("glossary_preset", glossaryPreset);
    // オフの項目は入れない（常駐アプリでは指定なしとして扱う）
    if (options.diarize) form.append("diarize", FORM_TRUE);
    if (options.lineBreaks) form.append("line_breaks", FORM_TRUE);
    request.send(form);
  });
};
