import { logger } from "@/shared/lib/logger";

const log = logger.create("shared:browser-storage");

/** キーの文字列を返却する。無い・ブラウザが localStorage を使用させないときは null */
export const readStorage = (key: string): string | null => {
  try {
    return localStorage.getItem(key);
  } catch (error) {
    log.warn("localStorage を読めない", { key, error });
    return null;
  }
};

/** キーへ文字列を記録する。記録できなくても画面は動かすため、例外は warn に出して続ける */
export const writeStorage = (key: string, value: string): void => {
  try {
    localStorage.setItem(key, value);
  } catch (error) {
    log.warn("localStorage へ記録できない", { key, error });
  }
};
