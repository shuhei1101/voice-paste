import { useEffect, useEffectEvent } from "react";

/** 開いている間、Android の戻る操作と Esc で `onClose` を呼ぶ。CloseWatcher に対応しているかを返却する */
export const useCloseWatcher = (opened: boolean, onClose: () => void): boolean => {
  const supported = "CloseWatcher" in window;
  const handleClose = useEffectEvent(onClose);

  useEffect(() => {
    if (!opened || !supported) return;
    const watcher = new CloseWatcher();
    watcher.onclose = () => {
      handleClose();
    };
    return () => {
      watcher.destroy();
    };
  }, [opened, supported]);

  return supported;
};
