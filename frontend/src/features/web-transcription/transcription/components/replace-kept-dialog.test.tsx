import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import type { KeptAudio } from "@/shared/adapters/kept-audio-db";
import { renderWithProviders } from "@/testing/render";

import { ReplaceKeptDialog } from "./replace-kept-dialog";

const kept: KeptAudio = {
  blob: new Blob(["x"]),
  mime_type: "audio/webm",
  recorded_at: "2026-03-01T15:04:05.000Z",
  duration_sec: 134,
  size_bytes: 1,
  state: "not_transcribed",
  job_id: "j0",
};

function renderDialog() {
  const props = { onClose: vi.fn(), onConfirm: vi.fn() };
  renderWithProviders(<ReplaceKeptDialog opened kept={kept} {...props} />);
  return props;
}

// 置換する音声の日時と長さを表示し、「置換して録音」で置換の処理を呼ぶ（正常系）
test("test_replace_kept_dialog", async () => {
  const user = userEvent.setup();
  const props = renderDialog();

  const dialog = await screen.findByRole("dialog", { name: "文字起こし前の音声を置換しますか" });
  expect(dialog).toHaveTextContent("（03/02 00:04・2:14）");
  expect(within(dialog).getAllByRole("button").map((b) => b.textContent)).toEqual(["キャンセル", "置換して録音"]);
  await user.click(screen.getByRole("button", { name: "置換して録音" }));

  expect(props.onConfirm).toHaveBeenCalledTimes(1);
});

// 「キャンセル」で閉じる処理を呼ぶ（正常系）
test("test_replace_kept_dialog_cancel", async () => {
  const user = userEvent.setup();
  const props = renderDialog();

  await user.click(await screen.findByRole("button", { name: "キャンセル" }));

  expect(props.onClose).toHaveBeenCalledTimes(1);
});
