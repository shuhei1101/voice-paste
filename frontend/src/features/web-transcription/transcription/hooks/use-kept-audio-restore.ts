import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import { deleteKeptAudio } from "@/shared/adapters/kept-audio-db";

import { keptAudioQueryOptions } from "../queries";
import { isExpired } from "../send-rules";
import { useTranscriptionStore } from "../store";

/** 起動時に端末内の音声を 1 回だけ取得して状態を整え、ストアへ入れる */
export const useKeptAudioRestore = (): void => {
  const { data } = useQuery(keptAudioQueryOptions());
  const restoredRef = useRef(false);

  useEffect(() => {
    if (data === undefined || restoredRef.current) return;
    restoredRef.current = true;
    if (data === null) return;
    if (isExpired(data.recorded_at, Date.now())) {
      void deleteKeptAudio();
      return;
    }
    // 送信の途中で画面を閉じた音声は届いたか分からないため、送信失敗として再送信させる
    if (data.state === "sending") {
      void useTranscriptionStore.getState().setKept({ ...data, state: "send_failed" });
      return;
    }
    useTranscriptionStore.setState({ kept: data });
  }, [data]);
};
