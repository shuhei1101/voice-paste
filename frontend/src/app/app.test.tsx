import { render, screen } from "@testing-library/react";

import { TranscriptionScreen } from "@/features/web-transcription/transcription/transcription-screen";

import { App } from "./app";

vi.mock("@/features/web-transcription/transcription/transcription-screen", () => ({ TranscriptionScreen: vi.fn() }));
const log = vi.hoisted(() => ({ debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() }));
vi.mock("@/shared/lib/logger", () => ({ logger: { ...log, create: () => log } }));

afterEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

test("test_app", () => {
  vi.mocked(TranscriptionScreen).mockImplementation(() => <h1>差し替えた画面</h1>);

  render(<App />);

  expect(screen.getByRole("heading", { name: "差し替えた画面" })).toBeInTheDocument();
});

test("test_app_when_render_error", () => {
  vi.mocked(TranscriptionScreen).mockImplementation(() => {
    throw new Error("boom");
  });
  // React が描画のエラーを console.error へ出すのを抑える
  vi.spyOn(console, "error").mockImplementation(() => {});

  render(<App />);

  expect(screen.getByRole("alert")).toHaveTextContent("画面を表示できません");
  expect(log.error).toHaveBeenCalledWith(expect.any(String), expect.objectContaining({ message: "boom" }));
});
