import { screen } from "@testing-library/react";

import { renderWithProviders } from "@/testing/render";

import { StatusText } from "./status-text";

// 処理中の状態は、ローダーを付けて status の役割で表示する（正常系）
test("test_status_text_when_busy", () => {
  // 実行
  renderWithProviders(<StatusText tone="busy" label="送信中 40%" element="kept_state" />);

  // 検証
  const status = screen.getByRole("status");
  expect(status).toHaveTextContent("送信中 40%");
  expect(status).toHaveAttribute("data-tone", "busy");
  expect(status.querySelector(".mantine-Loader-root")).not.toBeNull();
});

// エラーの状態は、status の役割を付けずにエラーの種類で表示する（異常系）
test("test_status_text_when_error", () => {
  // 実行
  const { container } = renderWithProviders(<StatusText tone="error" label="送信失敗" element="kept_state" />);

  // 検証
  expect(screen.queryByRole("status")).toBeNull();
  const status = container.querySelector('[data-element="kept_state"]');
  expect(status).toHaveTextContent("送信失敗");
  expect(status).toHaveAttribute("data-tone", "error");
});
