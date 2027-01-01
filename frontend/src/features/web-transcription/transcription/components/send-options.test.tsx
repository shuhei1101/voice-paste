import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { renderWithProviders } from "@/testing/render";

import { initialState, useTranscriptionStore } from "../store";
import { SendOptions } from "./send-options";

const queryFns = vi.hoisted(() => ({ presets: vi.fn(), engine: vi.fn() }));
vi.mock("../queries", () => ({
  QUERY_KEYS: { glossaryPresets: ["glossary-presets"], engine: ["engine"], keptAudio: ["kept-audio"], results: ["results"] },
  glossaryPresetsQueryOptions: () => ({ queryKey: ["glossary-presets"], queryFn: queryFns.presets }),
  engineQueryOptions: () => ({ queryKey: ["engine"], queryFn: queryFns.engine }),
  keptAudioQueryOptions: () => ({ queryKey: ["kept-audio"], queryFn: () => null }),
  invalidateGlossaryPresets: vi.fn(),
  invalidateEngine: vi.fn(),
}));

function engine(diarize: boolean, lineBreaks: boolean) {
  return { engine: "haas", model: "m", supports_diarize: diarize, supports_line_breaks: lineBreaks };
}

function element(container: HTMLElement, id: string): HTMLElement | null {
  return container.querySelector(`[data-element="${id}"]`);
}

beforeEach(() => {
  useTranscriptionStore.setState(initialState());
  queryFns.presets.mockResolvedValue({ presets: ["会議", "医療"], active: "会議" });
  queryFns.engine.mockResolvedValue(engine(true, true));
});

afterEach(() => {
  vi.clearAllMocks();
});

// プリセットの一覧を「設定に従う」から順に表示し、選択したプリセットをストアに保存する（正常系）
test("test_send_options", async () => {
  // 準備
  const user = userEvent.setup();
  renderWithProviders(<SendOptions />);
  const select = screen.getByRole("combobox", { name: "用語集のプリセット" });

  // 実行
  await user.click(select);

  // 検証
  const options = await screen.findAllByRole("option");
  expect(options.map((o) => o.textContent)).toEqual(["設定に従う（会議）", "会議", "医療"]);
  // 実行
  await user.click(screen.getByRole("option", { name: "医療" }));
  // 検証
  expect(useTranscriptionStore.getState().selectedPreset).toBe("医療");
});

// プリセットの一覧の取得に失敗したら、選択欄に「設定に従う」を表示し、選択欄に関連付けた通知を表示する（異常系）
test("test_send_options_when_presets_failed", async () => {
  // 準備
  useTranscriptionStore.setState({ selectedPreset: "会議" });
  queryFns.presets.mockRejectedValue(new Error("503"));
  // 実行
  const { container } = renderWithProviders(<SendOptions />);

  // 検証
  const notice = await waitFor(() => {
    const found = element(container, "preset_fetch_notice");
    expect(found).not.toBeNull();
    return found as HTMLElement;
  });

  const select = screen.getByRole("combobox", { name: "用語集のプリセット" });
  expect(select).toHaveValue("設定に従う");
  expect(notice.id).not.toBe("");
  expect(select.getAttribute("aria-describedby")?.split(" ")).toContain(notice.id);
});

// 録音中は全ての項目を操作不可にし、変更できないことを表示する（正常系）
test("test_send_options_when_recording", async () => {
  // 準備
  useTranscriptionStore.setState({ recording: { status: "recording", elapsedSec: 0 } });
  // 実行
  const { container } = renderWithProviders(<SendOptions />);

  // 検証
  await screen.findByRole("checkbox", { name: "話者分離" });

  expect(screen.getByRole("combobox", { name: "用語集のプリセット" })).toBeDisabled();
  expect(screen.getByRole("checkbox", { name: "話者分離" })).toBeDisabled();
  expect(screen.getByRole("checkbox", { name: "改行" })).toBeDisabled();
  expect(screen.getByRole("checkbox", { name: "録音中は画面を暗くしない" })).toBeDisabled();
  expect(element(container, "preset_help")).toHaveTextContent("録音中は変更不可");
});

// エンジンが話者分離のみに対応する場合は、改行を表示せず、話者分離を選択できる（正常系）
test("test_send_options_when_engine_supports_diarize_only", async () => {
  // 準備
  queryFns.engine.mockResolvedValue(engine(true, false));
  const user = userEvent.setup();
  renderWithProviders(<SendOptions />);

  // 実行
  await user.click(await screen.findByRole("checkbox", { name: "話者分離" }));

  // 検証
  expect(screen.queryByRole("checkbox", { name: "改行" })).toBeNull();
  expect(useTranscriptionStore.getState().diarize).toBe(true);
});

// 画面の消灯を防止できないブラウザでは、項目を操作不可にして理由を表示する（異常系）
test("test_send_options_when_wake_lock_unsupported", () => {
  // 実行
  const { container } = renderWithProviders(<SendOptions />);

  // 検証
  expect(screen.getByRole("checkbox", { name: "録音中は画面を暗くしない" })).toBeDisabled();
  expect(element(container, "keep_screen_unsupported")).toHaveTextContent("このブラウザでは使えません。録音はできます");
});
