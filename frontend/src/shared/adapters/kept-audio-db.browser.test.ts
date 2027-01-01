import { deleteKeptAudio, KEPT_AUDIO_DB, type KeptAudio, loadKeptAudio, saveKeptAudio } from "./kept-audio-db";

function kept(jobId: string): KeptAudio {
  return {
    blob: new Blob([jobId], { type: "audio/webm" }),
    mime_type: "audio/webm;codecs=opus",
    recorded_at: "2026-03-01T15:04:05.000Z",
    duration_sec: 3,
    size_bytes: jobId.length,
    state: "sent",
    job_id: jobId,
  };
}

beforeEach(async () => {
  await new Promise<void>((resolve, reject) => {
    const request = indexedDB.deleteDatabase(KEPT_AUDIO_DB.name);
    request.onsuccess = () => {
      resolve();
    };
    request.onerror = () => {
      reject(request.error ?? new Error("deleteDatabase failed"));
    };
  });
});

// 保存した音声が無ければ null を返却する（正常系）
test("test_load_kept_audio_when_empty", async () => {
  // 実行・検証
  await expect(loadKeptAudio()).resolves.toBeNull();
});

// 続けて保存したら、最後の 1 件のみを返却する（正常系）
test("test_save_kept_audio", async () => {
  // 準備
  await saveKeptAudio(kept("j1"));
  // 実行
  await saveKeptAudio(kept("j2"));

  // 検証
  const loaded = await loadKeptAudio();
  expect(loaded?.job_id).toBe("j2");
  expect(await loaded?.blob.text()).toBe("j2");
});

// 削除したら、読み込みで null を返却する（正常系）
test("test_delete_kept_audio", async () => {
  // 準備
  await saveKeptAudio(kept("j1"));

  // 実行
  await deleteKeptAudio();

  // 検証
  await expect(loadKeptAudio()).resolves.toBeNull();
});
