import "@testing-library/jest-dom/vitest";

import { screen, waitFor, within } from "@testing-library/react";
import { userEvent } from "vitest/browser";

import { renderWithProviders } from "@/testing/render";

import { initialState, useTranscriptionStore } from "../store";
import { SendSection } from "./send-section";

beforeEach(() => {
  // 実ブラウザーの操作は act の外で描画を進めるため、act の警告を出さない（@testing-library/react が beforeAll で真にする）
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = false;
  useTranscriptionStore.setState(initialState());
});

// 録音を破棄したら「録音開始」にフォーカスを戻す（正常系）
test("test_send_section_discard_focus", async () => {
  // 準備
  renderWithProviders(<SendSection />);

  // 実行
  await userEvent.click(screen.getByRole("button", { name: "録音開始" }));
  await userEvent.click(await screen.findByRole("button", { name: "破棄" }));
  const dialog = await screen.findByRole("dialog", { name: "録音を破棄しますか" });
  await userEvent.click(within(dialog).getByRole("button", { name: "破棄" }));

  // 検証
  await waitFor(() => {
    expect(screen.getByRole("button", { name: "録音開始" })).toHaveFocus();
  });
});
