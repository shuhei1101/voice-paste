import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, renderHook } from "@testing-library/react";
import type { ReactElement, ReactNode } from "react";

import { cssVariablesResolver, theme } from "@/shared/styles/theme";

/** テストごとに作る QueryClient（再試行しない） */
export function createTestQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: Infinity },
      mutations: { retry: false },
    },
  });
}

function providers(queryClient: QueryClient) {
  return function Providers({ children }: { children: ReactNode }) {
    return (
      <MantineProvider
        theme={theme}
        cssVariablesResolver={cssVariablesResolver}
        env="test"
        withCssVariables={false}
        withGlobalClasses={false}
      >
        <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
      </MantineProvider>
    );
  };
}

/** 部品を MantineProvider・QueryClientProvider で包んで描画する（CSS 変数の style は描画先に入れない） */
export function renderWithProviders(ui: ReactElement, queryClient = createTestQueryClient()) {
  return { queryClient, ...render(ui, { wrapper: providers(queryClient) }) };
}

/** フックを MantineProvider・QueryClientProvider で包んで描画する */
export function renderHookWithProviders<Result>(hook: () => Result, queryClient = createTestQueryClient()) {
  return { queryClient, ...renderHook(hook, { wrapper: providers(queryClient) }) };
}
