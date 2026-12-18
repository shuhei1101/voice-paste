import { useEffect } from "react";

import { logger } from "@/shared/lib/logger";

const log = logger.create("web-transcription:wake-lock");

/** `active` の間は画面を暗くしない。画面へ戻ったら取り直す（ブラウザは画面が隠れると解除する） */
export const useWakeLock = (active: boolean): void => {
  useEffect(() => {
    if (!active || !("wakeLock" in navigator)) return;
    let sentinel: WakeLockSentinel | null = null;
    let released = false;

    const acquire = async (): Promise<void> => {
      try {
        const acquired = await navigator.wakeLock.request("screen");
        if (released) {
          await acquired.release();
          return;
        }
        sentinel = acquired;
      } catch (error) {
        // 断られても録音は続けられるため、画面を止めない
        log.warn("画面を暗くしない指定を取れない", { error });
      }
    };

    const onVisibilityChange = (): void => {
      if (document.visibilityState === "visible") void acquire();
    };

    void acquire();
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      released = true;
      document.removeEventListener("visibilitychange", onVisibilityChange);
      void sentinel?.release();
    };
  }, [active]);
};
