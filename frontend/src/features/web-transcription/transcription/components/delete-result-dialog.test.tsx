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
  const user = userEvent.setup();
  const props = renderDialog();

  await waitFor(() => {
    expect(screen.getByRole("button", { name: "キャンセル" })).toHaveFocus();
  });
  const dialog = screen.getByRole("dialog", { name: "結果を削除しますか" });
  expect(within(dialog).getAllByRole("button").map((b) => b.textContent)).toEqual(["キャンセル", "削除"]);
  await user.click(screen.getByRole("button", { name: "削除" }));

  expect(props.onConfirm).toHaveBeenCalledTimes(1);
});

// 「キャンセル」で、削除せずに閉じる処理を呼ぶ（正常系）
test("test_delete_result_dialog_cancel", async () => {
  const user = userEvent.setup();
  const props = renderDialog();

  await user.click(await screen.findByRole("button", { name: "キャンセル" }));

  expect(props.onClose).toHaveBeenCalledTimes(1);
  expect(props.onConfirm).not.toHaveBeenCalled();
});
