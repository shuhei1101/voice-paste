import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { renderWithProviders } from "@/testing/render";

import { AppErrorFallback } from "./app-error-fallback";

// 例外の内容を表示せずに代わりの画面を表示し、「再試行」で復帰の処理を 1 回呼ぶ（異常系）
test("test_app_error_fallback", async () => {
  // 準備
  const resetErrorBoundary = vi.fn();
  const user = userEvent.setup();
  renderWithProviders(<AppErrorFallback error={new Error("secret detail")} resetErrorBoundary={resetErrorBoundary} />);

  // 実行
  await user.click(screen.getByRole("button", { name: "再試行" }));

  // 検証
  expect(resetErrorBoundary).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("alert")).toHaveTextContent("画面を表示できません");
  expect(screen.queryByText(/secret detail/)).toBeNull();
});
