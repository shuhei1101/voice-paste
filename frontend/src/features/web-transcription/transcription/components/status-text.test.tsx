import { screen } from "@testing-library/react";

import { renderWithProviders } from "@/testing/render";

import { StatusText } from "./status-text";

test("test_status_text_when_busy", () => {
  renderWithProviders(<StatusText tone="busy" label="送信中 40%" element="kept_state" />);

  const status = screen.getByRole("status");
  expect(status).toHaveTextContent("送信中 40%");
  expect(status).toHaveAttribute("data-tone", "busy");
  expect(status.querySelector(".mantine-Loader-root")).not.toBeNull();
});

test("test_status_text_when_error", () => {
  const { container } = renderWithProviders(<StatusText tone="error" label="送信失敗" element="kept_state" />);

  expect(screen.queryByRole("status")).toBeNull();
  const status = container.querySelector('[data-element="kept_state"]');
  expect(status).toHaveTextContent("送信失敗");
  expect(status).toHaveAttribute("data-tone", "error");
});
