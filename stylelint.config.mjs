/** 外の端末の画面の CSS Modules の検査（色と大きさの値の直書きを禁じ、テーマに無い CSS 変数を検出する） */
export default {
  extends: ["stylelint-config-standard"],
  // 設定ファイルのフォルダからの glob（パッケージの名前では解決しない）
  referenceFiles: ["frontend/theme.gen.css", "node_modules/@mantine/core/styles.css"],
  rules: {
    "color-no-hex": true,
    "declaration-property-unit-disallowed-list": {
      "/^(margin|padding|gap|width|height|min-|max-|top|right|bottom|left|inset|font-size|border-radius)/": ["px"],
    },
    "no-unknown-custom-properties": true,
    // CSS Modules のクラス名は TypeScript から `classes.camelCase` で参照する
    "selector-class-pattern": "^[a-z][a-zA-Z0-9]*$",
    // postcss-preset-mantine の関数
    "function-no-unknown": [true, { ignoreFunctions: ["rem", "em", "light-dark"] }],
  },
};
