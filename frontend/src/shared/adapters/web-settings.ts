import { logger } from "@/shared/lib/logger";

const log = logger.create("shared:web-settings");

/** 設定値の JSON を持つ script 要素の id。常駐アプリの `web_page.py` と同じ値にする */
const WEB_SETTINGS_ELEMENT_ID = "web-settings";

/** 常駐アプリが画面へ引き渡す設定値。読めなかった値は null（上限を付けない） */
export type WebSettings = { requestTimeoutSec: number | null; uploadTimeoutSec: number | null };

/** 埋め込まれた JSON をオブジェクトにする。無い・読めないときは空にする */
const parseEmbedded = (text: string | undefined): Record<string, unknown> => {
  try {
    const parsed: unknown = JSON.parse(text ?? "");
    return typeof parsed === "object" && parsed !== null ? (parsed as Record<string, unknown>) : {};
  } catch {
    return {};
  }
};

const toPositive = (value: unknown): number | null => (typeof value === "number" && value > 0 ? value : null);

/** HTML に埋め込まれた設定値を返却する。埋め込みの無い画面（開発サーバー・テスト）では、上限を持たない設定値にする */
export const readWebSettings = (): WebSettings => {
  const embedded = parseEmbedded(document.getElementById(WEB_SETTINGS_ELEMENT_ID)?.textContent);
  const settings: WebSettings = {
    requestTimeoutSec: toPositive(embedded["request_timeout_sec"]),
    uploadTimeoutSec: toPositive(embedded["upload_timeout_sec"]),
  };
  const missing = Object.entries(settings)
    .filter(([, value]) => value === null)
    .map(([name]) => name);
  if (missing.length > 0) log.warn("画面の設定値を読めない", { missing });
  return settings;
};
