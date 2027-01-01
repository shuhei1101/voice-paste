import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { renderWithProviders } from "@/testing/render";

import { DiscardRecordingDialog } from "./discard-recording-dialog";

function renderDialog() {
  const props = { onClose: vi.fn(), onConfirm: vi.fn() };
  renderWithProviders(<DiscardRecordingDialog opened elapsedSec={65} {...props} />);
  return props;
}

// 破棄する録音の長さを表示し、「破棄」で破棄の処理を呼ぶ（正常系）
test("test_discard_recording_dialog", async () => {
  // 準備
  const user = userEvent.setup();
  // 実行
  const props = renderDialog();

  // 検証
  const dialog = await screen.findByRole("dialog", { name: "録音を破棄しますか" });
  expect(dialog).toHaveTextContent("録った音声（1:05）は");
  expect(within(dialog).getAllByRole("button").map((b) => b.textContent)).toEqual(["キャンセル", "破棄"]);
  // 実行
  await user.click(screen.getByRole("button", { name: "破棄" }));

  // 検証
  expect(props.onConfirm).toHaveBeenCalledTimes(1);
});

// ダイアログの外側をクリックしても閉じない（正常系）
test("test_discard_recording_dialog_click_outside", async () => {
  // 準備
  const user = userEvent.setup();
  const props = renderDialog();
  await screen.findByRole("dialog");

  // 実行
  for (const outside of document.querySelectorAll(".mantine-Modal-overlay, .mantine-Modal-inner")) {
    await user.click(outside);
  }

  // 検証
  expect(props.onClose).not.toHaveBeenCalled();
});
