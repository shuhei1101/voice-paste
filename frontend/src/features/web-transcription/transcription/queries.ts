import { type QueryClient, queryOptions } from "@tanstack/react-query";

import { fetchEngine, fetchGlossaryPresets } from "@/shared/adapters/api-client";
import { loadKeptAudio } from "@/shared/adapters/kept-audio-db";

/** クエリと無効化で使用するキー */
export const QUERY_KEYS = {
  glossaryPresets: ["glossary-presets"],
  engine: ["engine"],
  keptAudio: ["kept-audio"],
  results: ["results"],
} as const;

/** 用語集のプリセットの一覧のクエリ */
export const glossaryPresetsQueryOptions = () =>
  queryOptions({ queryKey: QUERY_KEYS.glossaryPresets, queryFn: fetchGlossaryPresets });

/** エンジンの情報のクエリ（取得しても端末に記録した話者分離・改行の選択は変えない） */
export const engineQueryOptions = () => queryOptions({ queryKey: QUERY_KEYS.engine, queryFn: fetchEngine });

/** 端末内の音声のクエリ（起動時に 1 回だけ取得する） */
export const keptAudioQueryOptions = () =>
  queryOptions({ queryKey: QUERY_KEYS.keptAudio, queryFn: loadKeptAudio, staleTime: Infinity, gcTime: Infinity });

/** プリセットの一覧を再取得させる */
export const invalidateGlossaryPresets = (queryClient: QueryClient): Promise<void> =>
  queryClient.invalidateQueries({ queryKey: QUERY_KEYS.glossaryPresets });

/** エンジンの情報を再取得させる */
export const invalidateEngine = (queryClient: QueryClient): Promise<void> =>
  queryClient.invalidateQueries({ queryKey: QUERY_KEYS.engine });
