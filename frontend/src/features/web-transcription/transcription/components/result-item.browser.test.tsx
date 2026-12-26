import "@mantine/core/styles.layer.css";

import { MantineProvider } from "@mantine/core";
import { render } from "@testing-library/react";

import { cssVariablesResolver, theme } from "@/shared/styles/theme";

import type { ResultEntry } from "../store";
import { ResultItem } from "./result-item";

/** 高さの比較で許す差（px）。ブラウザーが小数の高さを丸める分 */
const HEIGHT_TOLERANCE_PX = 0.5;

function entry(lines: number): ResultEntry {
  return {
    jobId: "j1",
    state: "done",
    source: "a.mp3",
    durationSec: null,
    sentAt: "2026-03-01T15:04:05.000Z",
    text: Array.from({ length: lines }, (_, index) => `${String(index + 1)} 行目`).join("\n"),
    progress: 0,
    reportsProgress: false,
    error: null,
  };
}

function renderLines(lines: number): HTMLElement {
  const { container } = render(
    <MantineProvider theme={theme} cssVariablesResolver={cssVariablesResolver} env="test">
      <ResultItem entry={entry(lines)} position={1} onDelete={vi.fn()} />
    </MantineProvider>,
  );
  return container;
}

function findToggle(container: HTMLElement): HTMLElement | null {
  return container.querySelector<HTMLElement>('[data-element="result_toggle"]');
}

function lineHeight(container: HTMLElement): number {
  const text = container.querySelector('[data-element="result_text"]');
  return text === null ? Number.NaN : Number.parseFloat(getComputedStyle(text).lineHeight);
}

/** 本文が表示されている領域の高さが、指定した行数分か */
function expectVisibleLines(container: HTMLElement, lines: number): void {
  const height = container.querySelector('[role="region"]')?.getBoundingClientRect().height ?? Number.NaN;
  expect(Math.abs(height - lineHeight(container) * lines)).toBeLessThan(HEIGHT_TOLERANCE_PX);
}

afterEach(() => {
  document.documentElement.removeAttribute("style");
});

// 5 行を超える文字を折りたたむ（正常系）
test("test_result_item_collapse_when_six_lines", async () => {
  // 実行
  const container = renderLines(6);
  // 検証
  await vi.waitFor(() => {
    expect(findToggle(container)).not.toBeNull();
    expectVisibleLines(container, 5);
  });
});

// 5 行ちょうどの文字は折りたたまない（正常系）
test("test_result_item_collapse_when_five_lines", async () => {
  // 実行
  const container = renderLines(5);
  // 検証
  await vi.waitFor(() => {
    expectVisibleLines(container, 5);
  });
  // ボタンは高さの監視の後に出るため、監視が届くまで待ってから無いことを確認する
  await new Promise((resolve) => {
    setTimeout(resolve, 200);
  });
  expect(findToggle(container)).toBeNull();
});

// テーマの行の高さが変わっても 5 行で折りたたむ（正常系）
test("test_result_item_collapse_when_line_height_changed", async () => {
  // 準備
  const before = lineHeight(renderLines(1));
  document.documentElement.style.setProperty("--mantine-line-height-sm", "2");
  // 実行
  const container = renderLines(6);
  // 検証
  await vi.waitFor(() => {
    expect(findToggle(container)).not.toBeNull();
    expectVisibleLines(container, 5);
  });
  expect(lineHeight(container)).toBeGreaterThan(before);
});

// ブラウザーの文字の大きさの既定が変わっても 5 行で折りたたむ（正常系）
test("test_result_item_collapse_when_root_font_size_changed", async () => {
  // 準備
  document.documentElement.style.fontSize = "20px";
  const container = renderLines(7);
  await vi.waitFor(() => {
    expect(findToggle(container)).not.toBeNull();
    expectVisibleLines(container, 5);
  });
  // 実行
  findToggle(container)?.click();
  // 検証
  await vi.waitFor(() => {
    expectVisibleLines(container, 7);
  });
});
