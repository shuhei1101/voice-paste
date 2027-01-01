import js from "@eslint/js";
import { STYLE_PROPS_DATA } from "@mantine/core";
import boundaries from "eslint-plugin-boundaries";
import { defineConfig } from "eslint/config";
import tseslint from "typescript-eslint";

import { requireTestSections } from "./frontend/src/testing/require-test-sections.ts";
import { requireTestSummary } from "./frontend/src/testing/require-test-summary.ts";

/** 余白の style props の名前（`m`・`mt`・`px`・`pis` など） */
const SPACING_PROP = /^[mp]([trblsexy]|is|ie)?$/;

/** 余白以外の style props の名前（色・文字・大きさ・位置など） */
const NON_SPACING_PROP = `/^(${Object.keys(STYLE_PROPS_DATA)
  .filter((name) => !SPACING_PROP.test(name))
  .join("|")})$/`;

/** Mantine の部品を含む、小文字で始まらない要素（HTML・SVG の要素を除く） */
const MANTINE_ELEMENT = "JSXOpeningElement:not([name.name=/^[a-z]/])";

/** テーマのキー以外の値（条件式の比較と、オブジェクトのキーのリテラルを除く） */
const NOT_THEME_KEY =
  ":matches(Literal:not([value=/^(xs|sm|md|lg|xl)$/]):not(BinaryExpression > Literal):not(Property > .key), TemplateLiteral)";

const NON_SPACING_MESSAGE = "style props は余白のみに使用し、色・文字・大きさは部品の props か CSS Modules で指定する";
const SPACING_MESSAGE = "余白の style props には、テーマのキー（xs〜xl）のみを指定する";

/**
 * 展開（`{...{ c: "dimmed" }}`）の中で、名前が pattern に該当するプロパティ
 * @param {string} pattern
 */
const spreadProperty = (pattern) =>
  `${MANTINE_ELEMENT} > JSXSpreadAttribute :matches(Property[key.name=${pattern}], Property[key.value=${pattern}])`;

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
      // enum の禁止と、style props を余白のテーマのキーに限る検査・style への値の直書きの禁止
      "no-restricted-syntax": [
        "error",
        ENUM_BAN,
        { selector: `${MANTINE_ELEMENT} > JSXAttribute[name.name=${NON_SPACING_PROP}]`, message: NON_SPACING_MESSAGE },
        { selector: spreadProperty(NON_SPACING_PROP), message: NON_SPACING_MESSAGE },
        {
          selector: `${MANTINE_ELEMENT} > JSXAttribute[name.name=${String(SPACING_PROP)}] ${NOT_THEME_KEY}`,
          message: SPACING_MESSAGE,
        },
        { selector: `${spreadProperty(String(SPACING_PROP))} ${NOT_THEME_KEY}`, message: SPACING_MESSAGE },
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
  {
    // テストの直前の、概要と正常系・異常系の区分を持つコメントと、関数内の区切りのコメントを必須にする
    files: ["frontend/**/*.test.{ts,tsx}"],
    plugins: {
      local: { rules: { "require-test-sections": requireTestSections, "require-test-summary": requireTestSummary } },
    },
    rules: { "local/require-test-sections": "error", "local/require-test-summary": "error" },
  },
);
