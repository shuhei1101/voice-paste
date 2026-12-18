/** 端末内の音声の保存先（データベース・ストア・キー） */
export const KEPT_AUDIO_DB = { name: "voice-paste", version: 1, store: "kept_audio", key: "latest" } as const;

/** 端末内の音声の送信と文字起こしの状態 */
export type KeptAudioState =
  | "sending"
  | "sent"
  | "send_failed"
  | "preset_not_found"
  | "option_unsupported"
  | "not_transcribed";

/** 画面で録った直近 1 件の音声 */
export type KeptAudio = {
  blob: Blob;
  mime_type: string;
  recorded_at: string;
  duration_sec: number;
  size_bytes: number;
  state: KeptAudioState;
  job_id: string | null;
};

const openDatabase = (): Promise<IDBDatabase> =>
  new Promise((resolve, reject) => {
    const request = indexedDB.open(KEPT_AUDIO_DB.name, KEPT_AUDIO_DB.version);
    request.onupgradeneeded = () => {
      request.result.createObjectStore(KEPT_AUDIO_DB.store);
    };
    request.onsuccess = () => {
      resolve(request.result);
    };
    request.onerror = () => {
      reject(request.error ?? new Error("IndexedDB を開けません"));
    };
  });

/** ストアへの 1 回の操作をトランザクションの完了まで待ち、その結果を返却する */
const withStore = async <T,>(
  mode: IDBTransactionMode,
  operation: (store: IDBObjectStore) => IDBRequest<T>,
): Promise<T> => {
  const db = await openDatabase();
  try {
    return await new Promise<T>((resolve, reject) => {
      const transaction = db.transaction(KEPT_AUDIO_DB.store, mode);
      const request = operation(transaction.objectStore(KEPT_AUDIO_DB.store));
      transaction.oncomplete = () => {
        resolve(request.result);
      };
      transaction.onerror = () => {
        reject(transaction.error ?? new Error("IndexedDB の操作に失敗しました"));
      };
    });
  } finally {
    db.close();
  }
};

/** 保存した音声を返却する。無ければ null */
export const loadKeptAudio = async (): Promise<KeptAudio | null> => {
  const kept = await withStore<KeptAudio | undefined>(
    "readonly",
    (store) => store.get(KEPT_AUDIO_DB.key) as IDBRequest<KeptAudio | undefined>,
  );
  return kept ?? null;
};

/** 音声を同じキーへ保存し、前の 1 件を置き換える */
export const saveKeptAudio = async (kept: KeptAudio): Promise<void> => {
  await withStore("readwrite", (store) => store.put(kept, KEPT_AUDIO_DB.key));
};

/** 保存した音声を削除する */
export const deleteKeptAudio = async (): Promise<void> => {
  await withStore("readwrite", (store) => store.delete(KEPT_AUDIO_DB.key));
};
