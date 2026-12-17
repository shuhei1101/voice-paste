import { QueryClient } from "@tanstack/react-query";

const STALE_TIME_MS = 60 * 1000;

/** 画面で 1 つだけ使用する QueryClient。取得の失敗は再試行せずに取得失敗のメッセージへ出す */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: STALE_TIME_MS, refetchOnWindowFocus: false, retry: false },
    mutations: { retry: false },
  },
});
