import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { renderWithProviders } from "@/testing/render";

import { DeleteResultDialog } from "./delete-result-dialog";

function renderDialog() {
  const props = { onClose: vi.fn(), onConfirm: vi.fn() };
  renderWithProviders(<DeleteResultDialog opened text="こんにちは" {...props} />);
  return props;
}

// 開いたら「キャンセル」にフォーカスし、「削除」で削除の処理を呼ぶ（正常系）
test("test_delete_result_dialog", async () => {
  // 準備
  const user = userEvent.setup();
  // 実行
  const props = renderDialog();

  // 検証
  await waitFor(() => {
    expect(screen.getByRole("button", { name: "キャンセル" })).toHaveFocus();
  });
  const dialog = screen.getByRole("dialog", { name: "結果を削除しますか" });
  expect(within(dialog).getAllByRole("button").map((b) => b.textContent)).toEqual(["キャンセル", "削除"]);
  // 実行
  await user.click(screen.getByRole("button", { name: "削除" }));

  // 検証
  expect(props.onConfirm).toHaveBeenCalledTimes(1);
});

// 「キャンセル」で、削除せずに閉じる処理を呼ぶ（正常系）
test("test_delete_result_dialog_cancel", async () => {
  // 準備
  const user = userEvent.setup();
  const props = renderDialog();

  // 実行
  await user.click(await screen.findByRole("button", { name: "キャンセル" }));

  // 検証
  expect(props.onClose).toHaveBeenCalledTimes(1);
  expect(props.onConfirm).not.toHaveBeenCalled();
});
