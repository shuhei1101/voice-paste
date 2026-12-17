import { fileURLToPath } from "node:url";

import babel from "@rolldown/plugin-babel";
import react, { reactCompilerPreset } from "@vitejs/plugin-react";
import { playwright } from "@vitest/browser-playwright";
import { defineConfig } from "vitest/config";

/** `npm run dev` の API の転送先（常駐アプリの API サーバーの既定の待ち受け。`config/defaults.yaml` の `api.port`） */
const RESIDENT_API = { target: "http://127.0.0.1:47823", changeOrigin: true };

export default defineConfig({
  root: "frontend",
  // 画面は常駐アプリの `/web/` で開くため、資産の URL の頭に付ける
  base: "/web/",
  plugins: [react(), babel({ presets: [reactCompilerPreset()] })],
  resolve: {
    alias: { "@": fileURLToPath(new URL("frontend/src", import.meta.url)) },
  },
  build: {
    outDir: fileURLToPath(new URL("src/voice_paste/server/web", import.meta.url)),
    emptyOutDir: true,
    assetsDir: "assets",
  },
  // ブラウザーの層のテストの途中で依存の事前変換をやり直すと、ページが再読み込みされて React が 2 つになるため、先に変換する
  optimizeDeps: {
    include: [
      "react",
      "react/jsx-dev-runtime",
      "react-dom",
      "react-dom/client",
      "@mantine/core",
      "@mantine/hooks",
      "@tanstack/react-query",
      "zustand",
      "lucide-react",
      "react-error-boundary",
      "@testing-library/react",
      "@testing-library/jest-dom/vitest",
    ],
  },
  server: {
    proxy: {
      "/web/transcriptions": RESIDENT_API,
      "/web/glossary-presets": RESIDENT_API,
      "/web/engine": RESIDENT_API,
    },
  },
  test: {
    globals: true,
    coverage: { include: ["src/**"] },
    projects: [
      {
        extends: true,
        test: {
          name: "jsdom",
          environment: "jsdom",
          include: ["src/**/*.test.{ts,tsx}"],
          exclude: ["src/**/*.browser.test.{ts,tsx}"],
          setupFiles: ["src/testing/setup-tests.ts"],
        },
      },
      {
        extends: true,
        test: {
          name: "browser",
          include: ["src/**/*.browser.test.{ts,tsx}"],
          // キー入力は表示中のテストの frame へ送るため、ファイルを並べて開かない
          fileParallelism: false,
          // ファイルを切り替えた直後のキー入力が、前のファイルの frame の取り外しと重なって「Frame was detached」で落ちることがある
          // （依存の再変換を無くした後もランナーで再現した）。テストの中身ではなく Vitest の frame の入れ替えで起きるため、ブラウザーの層だけ再試行する
          retry: 2,
          browser: {
            enabled: true,
            headless: true,
            provider: playwright({
              launchOptions: {
                args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
              },
            }),
            instances: [{ browser: "chromium" }],
          },
        },
      },
    ],
  },
});
