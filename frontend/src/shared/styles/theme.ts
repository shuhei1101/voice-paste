import { Alert, Checkbox, type CSSVariablesResolver, type MantineColorsTuple, Select, Text, createTheme } from "@mantine/core";

import classes from "./theme.module.css";

/** デザイン方針の主の色（`#1f883d` を 6 番にした 10 階調。8・9 は暗い配色の塗りと押下） */
const voice: MantineColorsTuple = [
  "#e8f7ec",
  "#d3ebd9",
  "#a6d6b2",
  "#76c088",
  "#4ead65",
  "#2da44e",
  "#1f883d",
  "#1c8139",
  "#238636",
  "#29903b",
];

const focusClassName = classes["focus"];

/** 外の端末の画面の Mantine のテーマ */
export const theme = createTheme({
  fontFamily: '"Segoe UI", "Yu Gothic UI", "Meiryo UI", system-ui, sans-serif',
  fontFamilyMonospace: '"Cascadia Mono", Consolas, "BIZ UDGothic", monospace',
  primaryColor: "voice",
  // 暗い配色は塗りを 8 番・押下を 9 番にする（文字とのコントラストを保つ）
  primaryShade: { light: 6, dark: 8 },
  colors: { voice },
  // フォーカスの枠線をデザイン方針のリンク・選択の青にする（既定は主の色）
  ...(focusClassName === undefined ? {} : { focusClassName }),
  // 押せる要素のカーソル（既定は default）
  cursorType: "pointer",
  components: {
    Checkbox: Checkbox.extend({ defaultProps: { color: "blue" } }),
    // 切れ目の無い長い値も折り返す。閉じた選択欄は 1 行の入力欄のため末尾を省略する
    Alert: Alert.extend({ classNames: { root: classes["wrap"] } }),
    Select: Select.extend({ classNames: { input: classes["selectInput"], option: classes["wrap"] } }),
    // 長い値の折り返しと、補足の文字の色（variant="dimmed"）
    Text: Text.extend({ classNames: { root: classes["text"] } }),
  },
});

/**
 * デザイン方針の色の役割（ページの背景色・面・文字・補足・境界・リンクと選択の青・危険の赤・注意の黄）に CSS 変数を合わせる。
 * Mantine の既定の補足の文字（gray-6）・青（blue-6）・赤（red-6）は白地とのコントラストが 4.5:1 に届かないため上書きする
 */
export const cssVariablesResolver: CSSVariablesResolver = () => ({
  variables: {
    "--mantine-color-blue-6": "#0969da",
    "--mantine-color-red-6": "#d1242f",
    "--mantine-color-yellow-8": "#9a6700",
  },
  light: {
    // 面（Paper・Modal・入力欄）の色。ページの背景色は --app-color-page
    "--mantine-color-body": "#ffffff",
    "--app-color-page": "#f6f8fa",
    "--mantine-color-text": "#1f2328",
    "--mantine-color-dimmed": "#59636e",
    "--mantine-color-default": "#ffffff",
    "--mantine-color-default-hover": "#f3f4f6",
    "--mantine-color-default-border": "#d1d9e0",
    "--mantine-color-default-color": "#1f2328",
    "--mantine-color-placeholder": "#818b98",
    "--mantine-color-disabled-color": "#59636e",
    "--mantine-color-anchor": "#0969da",
    "--mantine-color-blue-filled": "#0969da",
    "--mantine-color-blue-light": "color-mix(in oklab, #0969da 10%, transparent)",
    "--mantine-color-blue-light-color": "#0969da",
    "--mantine-color-blue-text": "#0969da",
    "--mantine-color-red-filled": "#d1242f",
    "--mantine-color-red-filled-hover": "#b81f29",
    "--mantine-color-red-light": "#ffebe9",
    "--mantine-color-red-light-hover": "#ffd8d3",
    "--mantine-color-red-light-color": "#d1242f",
    "--mantine-color-red-text": "#d1242f",
    "--mantine-color-error": "#d1242f",
    "--mantine-color-yellow-light": "#fff8c5",
    "--mantine-color-yellow-light-color": "#9a6700",
    "--mantine-shadow-md": "0 1px 3px rgb(31 35 40 / 0.12), 0 8px 24px rgb(66 74 83 / 0.12)",
    "--mantine-color-overlay": "rgb(31 35 40 / 0.5)",
  },
  dark: {
    "--mantine-color-body": "#0d1117",
    "--app-color-page": "#010409",
    "--mantine-color-text": "#f0f6fc",
    "--mantine-color-dimmed": "#9198a1",
    "--mantine-color-default": "#151b23",
    "--mantine-color-default-hover": "#212830",
    "--mantine-color-default-border": "#3d444d",
    "--mantine-color-default-color": "#f0f6fc",
    "--mantine-color-placeholder": "#9198a1",
    "--mantine-color-disabled-color": "#9198a1",
    "--mantine-color-anchor": "#4493f8",
    "--mantine-color-blue-filled": "#4493f8",
    "--mantine-color-blue-light": "color-mix(in oklab, #4493f8 15%, transparent)",
    "--mantine-color-blue-light-color": "#4493f8",
    "--mantine-color-blue-text": "#4493f8",
    "--mantine-color-red-filled": "#da3633",
    "--mantine-color-red-filled-hover": "#e5534b",
    "--mantine-color-red-light": "#25171c",
    "--mantine-color-red-light-hover": "#3a1d22",
    "--mantine-color-red-light-color": "#f85149",
    "--mantine-color-red-text": "#f85149",
    "--mantine-color-error": "#f85149",
    "--mantine-color-yellow-light": "#272115",
    "--mantine-color-yellow-light-color": "#d29922",
    "--mantine-shadow-md": "0 0 0 1px #3d444d, 0 8px 24px rgb(1 4 9 / 0.8)",
    "--mantine-color-overlay": "rgb(1 4 9 / 0.7)",
  },
});
