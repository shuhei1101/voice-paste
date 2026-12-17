/** TypeScript の DOM の型に無い CloseWatcher（Android の戻る操作と Esc を受け取る） */
declare class CloseWatcher extends EventTarget {
  constructor(options?: { signal?: AbortSignal });
  onclose: ((event: Event) => void) | null;
  requestClose(): void;
  close(): void;
  destroy(): void;
}
