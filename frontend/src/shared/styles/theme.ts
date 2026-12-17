import { Checkbox, type CSSVariablesResolver, type MantineColorsTuple, createTheme } from "@mantine/core";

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

/** 外の端末の画面の Mantine のテーマ */
export const theme = createTheme({
  primaryColor: "voice",
  primaryShade: 6,
  colors: { voice },
  // フォーカスの枠線をデザイン方針のリンク・選択の青にする（既定は主の色）
  focusClassName: classes.focus,
  components: {
    Checkbox: Checkbox.extend({ defaultProps: { color: "blue" } }),
  },
});

/** リンクの文字の色をデザイン方針のリンク・選択の青にする（既定は主の色） */
export const cssVariablesResolver: CSSVariablesResolver = () => ({
  variables: {},
  light: { "--mantine-color-anchor": "var(--mantine-color-blue-6)" },
  dark: { "--mantine-color-anchor": "var(--mantine-color-blue-4)" },
});
