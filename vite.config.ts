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
          exclude: ["src/**/*.browser.test.ts"],
          setupFiles: ["src/testing/setup-tests.ts"],
        },
      },
      {
        extends: true,
        test: {
          name: "browser",
          include: ["src/**/*.browser.test.ts"],
          // キー入力は表示中のテストの frame へ送るため、ファイルを並べて開かない
          fileParallelism: false,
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
