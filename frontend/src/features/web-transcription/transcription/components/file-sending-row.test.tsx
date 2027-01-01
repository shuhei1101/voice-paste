import { screen } from "@testing-library/react";

import { renderWithProviders } from "@/testing/render";

import { initialState, useTranscriptionStore } from "../store";
import { FileSendingRow } from "./file-sending-row";

beforeEach(() => {
  useTranscriptionStore.setState(initialState());
});

// 送信中のファイルの名前・大きさ・進捗・プリセットを表示する（正常系）
test("test_file_sending_row", () => {
  useTranscriptionStore.setState({
    fileSending: { name: "a.mp3", size: 540_000, percent: 40, presetLabel: "会議", options: { diarize: false, lineBreaks: false } },
  });

  const { container } = renderWithProviders(<FileSendingRow />);

  expect(container.querySelector('[data-element="file_sending_name"]')?.textContent).toBe("a.mp3・540 KB");
  expect(screen.getByText("a.mp3")).toHaveAttribute("title", "a.mp3");
  expect(screen.getByRole("status")).toHaveTextContent("送信中 40%");
  expect(screen.getByText("プリセット「会議」")).toBeInTheDocument();
});

// 送信中のファイルが無ければ何も表示しない（正常系）
test("test_file_sending_row_when_none", () => {
  const { container } = renderWithProviders(<FileSendingRow />);

  expect(container).toBeEmptyDOMElement();
});
