import { MantineProvider } from "@mantine/core";
import { QueryClientProvider } from "@tanstack/react-query";
import { ErrorBoundary } from "react-error-boundary";

import { TranscriptionScreen } from "@/features/web-transcription/transcription/transcription-screen";
import { logger } from "@/shared/lib/logger";
import "@/shared/styles/global.css";
import { cssVariablesResolver, theme } from "@/shared/styles/theme";

import { AppErrorFallback } from "./app-error-fallback";
import { queryClient } from "./query-client";

const log = logger.create("app:error-boundary");

const reportRenderError = (error: unknown): void => {
  log.error("描画中にエラーが起きた", { message: error instanceof Error ? error.message : String(error) });
};

/** Provider とエラーバウンダリで文字起こしの画面を包む。明暗は OS の設定に従う */
export const App = () => (
  <MantineProvider theme={theme} cssVariablesResolver={cssVariablesResolver} defaultColorScheme="auto">
    <QueryClientProvider client={queryClient}>
      <ErrorBoundary FallbackComponent={AppErrorFallback} onError={reportRenderError}>
        <TranscriptionScreen />
      </ErrorBoundary>
    </QueryClientProvider>
  </MantineProvider>
);
