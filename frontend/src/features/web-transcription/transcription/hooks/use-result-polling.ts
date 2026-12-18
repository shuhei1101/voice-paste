import { useQuery } from "@tanstack/react-query";

import { fetchJobStatus } from "@/shared/adapters/api-client";
import { logger } from "@/shared/lib/logger";

import { POLL_INTERVAL_MS } from "../constants";
import { QUERY_KEYS } from "../queries";
import { type ResultEntry, useTranscriptionStore } from "../store";

const log = logger.create("web-transcription:result-polling");

const isPending = (entry: ResultEntry): boolean => entry.state === "queued" || entry.state === "running";

/** 取得する時点の終わっていない件を 1 件ずつ取得して反映する。届かない・5xx の件は次の間隔で取得し直す */
const pollPending = async (): Promise<null> => {
  const pending = useTranscriptionStore.getState().results.filter(isPending);
  for (const entry of pending) {
    let status: Awaited<ReturnType<typeof fetchJobStatus>>;
    try {
      status = await fetchJobStatus(entry.jobId);
    } catch (error) {
      log.debug("結果を取得できない", { jobId: entry.jobId, error });
      continue;
    }
    await useTranscriptionStore.getState().applyJobStatus(entry.jobId, status);
  }
  return null;
};

/** 終わっていない件がある間、間隔を空けて結果を取得してストアへ反映する */
export const useResultPolling = (): void => {
  const hasPending = useTranscriptionStore((state) => state.results.some(isPending));
  // 取得は refetchInterval だけにし、送信の直後には取得しない
  useQuery({
    queryKey: QUERY_KEYS.results,
    queryFn: pollPending,
    enabled: hasPending,
    refetchInterval: POLL_INTERVAL_MS,
    initialData: null,
    staleTime: Infinity,
  });
};
