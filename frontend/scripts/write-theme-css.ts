import { writeFileSync } from "node:fs";
import { registerHooks } from "node:module";

import { convertCssVariables, DEFAULT_THEME, defaultCssVariablesResolver, mergeMantineTheme } from "@mantine/core";

/** 書き出す先（Stylelint の `referenceFiles`） */
const OUTPUT = new URL("../theme.gen.css", import.meta.url);

// テーマが import する CSS Modules は Node.js で読めないため、CSS 変数の作成に使用しない空のオブジェクトにする
registerHooks({
  load: (url, context, nextLoad) =>
    url.endsWith(".css") ? { format: "module", source: "export default {};", shortCircuit: true } : nextLoad(url, context),
});

/** テーマから作った CSS 変数を `frontend/theme.gen.css` に書き出す */
export const writeThemeCss = async (): Promise<void> => {
  const { cssVariablesResolver, theme } = await import("../src/shared/styles/theme.ts");
  const merged = mergeMantineTheme(DEFAULT_THEME, theme);
  // MantineProvider と同じく、既定の CSS 変数にテーマの上書きを重ねる
  const base = defaultCssVariablesResolver(merged);
  const override = cssVariablesResolver(merged);
  const resolved = {
    variables: { ...base.variables, ...override.variables },
    light: { ...base.light, ...override.light },
    dark: { ...base.dark, ...override.dark },
  };
  const css = [
    "/* 生成物: npm run theme:css で frontend/src/shared/styles/theme.ts から作る */",
    convertCssVariables(resolved, ":root"),
    "",
  ].join("\n");
  writeFileSync(OUTPUT, css);
};

await writeThemeCss();
