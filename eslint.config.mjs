import js from "@eslint/js";
import boundaries from "eslint-plugin-boundaries";
import { defineConfig } from "eslint/config";
import tseslint from "typescript-eslint";

/** 値を直書きさせない style props（余白・大きさ・位置・色・文字） */
const STYLE_PROPS =
  "/^(m|mt|mb|ml|mr|mx|my|ms|me|p|pt|pb|pl|pr|px|py|ps|pe|w|h|miw|maw|mih|mah|top|left|right|bottom|inset|c|bg|fz|lh|lts|bd|bdrs)$/";

/** 16 進・rgb()・px の直書き */
const RAW_VALUE = "/(#[0-9a-fA-F]{3,8}\\b|rgba?\\(|\\d+px)/";

/** enum の禁止（no-restricted-syntax は後の設定が上書きするため、指定する設定オブジェクトごとに含める） */
const ENUM_BAN = { selector: "TSEnumDeclaration", message: "enum ではなく union のリテラルか as const を使用する" };

export default defineConfig(
  { ignores: ["node_modules/", "src/", "frontend/theme.gen.css"] },
  js.configs.recommended,
  tseslint.configs.strictTypeChecked,
  {
    files: ["frontend/**/*.{ts,tsx}", "*.config.{ts,mjs}"],
    languageOptions: {
      parserOptions: {
        projectService: { allowDefaultProject: ["*.config.mjs"] },
        tsconfigRootDir: import.meta.dirname,
      },
    },
    rules: {
      "@typescript-eslint/no-deprecated": "error",
      // union・enum の値で分ける switch の網羅
      "@typescript-eslint/switch-exhaustiveness-check": "error",
      // オブジェクトのリテラルを as で型にしない（satisfies か型注釈にする）
      "@typescript-eslint/consistent-type-assertions": [
        "error",
        { assertionStyle: "as", objectLiteralTypeAssertions: "never" },
      ],
    },
  },
  {
    files: ["frontend/**/*.{ts,tsx}"],
    plugins: { boundaries },
    settings: {
      "import/resolver": { typescript: { project: "tsconfig.json" } },
      "boundaries/elements": [
        { type: "app", pattern: "frontend/src/app" },
        { type: "features", pattern: "frontend/src/features" },
        { type: "shared", pattern: "frontend/src/shared" },
        { type: "testing", pattern: "frontend/src/testing" },
      ],
      // main.tsx は要素のフォルダに属さないため、ファイルとして分類する
      "boundaries/files": [
        { pattern: "frontend/src/main.tsx", category: "entry" },
        { pattern: "**/*.test.{ts,tsx}", category: "test" },
      ],
    },
    rules: {
      "boundaries/dependencies": [
        "error",
        {
          default: "disallow",
          policies: [
            { from: { file: { categories: "entry" } }, allow: { to: { element: { type: "app" } } } },
            { from: { element: { type: "app" } }, allow: { to: { element: { types: ["app", "features", "shared"] } } } },
            { from: { element: { type: "features" } }, allow: { to: { element: { types: ["features", "shared"] } } } },
            { from: { element: { type: "shared" } }, allow: { to: { element: { type: "shared" } } } },
            { from: { element: { type: "testing" } }, allow: { to: { element: { types: ["testing", "shared"] } } } },
            { from: { file: { categories: "test" } }, allow: { to: { element: { type: "testing" } } } },
          ],
        },
      ],
      // enum の禁止と、style props・style への値の直書きの禁止
      "no-restricted-syntax": [
        "error",
        ENUM_BAN,
        {
          selector: `JSXAttribute[name.name=${STYLE_PROPS}] Literal[value=${RAW_VALUE}]`,
          message: "style props に色・px を直書きせず、テーマの値を使用する",
        },
        {
          selector: `JSXAttribute[name.name=${STYLE_PROPS}] > JSXExpressionContainer > Literal[raw=/^[1-9]/]`,
          message: "style props に数値（px）を直書きせず、テーマの段階を使用する",
        },
        {
          selector: "JSXAttribute[name.name='style'] Property > Literal",
          message: "style に値を直書きせず、CSS Modules かテーマの値を使用する",
        },
      ],
    },
  },
  {
    files: ["frontend/src/shared/styles/theme.ts"],
    rules: {
      // enum の禁止と、押せる要素のカーソルの指定漏れの禁止
      "no-restricted-syntax": [
        "error",
        ENUM_BAN,
        {
          selector:
            "CallExpression[callee.name='createTheme'] > ObjectExpression:not(:has(> Property[key.name='cursorType'][value.value='pointer']))",
          message: 'テーマの cursorType に "pointer" を指定する',
        },
      ],
    },
  },
);
