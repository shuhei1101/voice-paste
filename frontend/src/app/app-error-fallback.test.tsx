import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { renderWithProviders } from "@/testing/render";

import { AppErrorFallback } from "./app-error-fallback";

test("test_app_error_fallback", async () => {
  const resetErrorBoundary = vi.fn();
  const user = userEvent.setup();
  renderWithProviders(<AppErrorFallback error={new Error("secret detail")} resetErrorBoundary={resetErrorBoundary} />);

  await user.click(screen.getByRole("button", { name: "再試行" }));

  expect(resetErrorBoundary).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("alert")).toHaveTextContent("画面を表示できません");
  expect(screen.queryByText(/secret detail/)).toBeNull();
});
