import { RuleTester } from "eslint";

import { requireTestSections } from "./require-test-sections";

/** コメントを順に並べた関数を持つテストのコード */
const testWith = (...comments: string[]): string =>
  ["test('a', () => {", ...comments.map((comment) => `  ${comment}\n  run();`), "});"].join("\n");

new RuleTester().run("requireTestSections", requireTestSections, {
  valid: [
    // 準備・実行・検証の順に区切れば違反にしない（正常系）
    { name: "test_require_test_sections", code: testWith("// 準備", "// 実行", "// 検証") },
    // 準備の処理が無いテストは、準備の区切りを省略できる（正常系）
    { name: "test_require_test_sections_when_no_arrange", code: testWith("// 実行", "// 検証") },
    // 実行と検証が一体の場合は、1 つの区切りにまとめられる（正常系）
    { name: "test_require_test_sections_when_act_and_assert", code: testWith("// 準備", "// 実行・検証") },
    // 区切りの後ろに補足を続けられる（正常系）
    {
      name: "test_require_test_sections_when_supplement",
      code: testWith("// 準備（空の一覧）", "// 実行: 1 回目", "// 検証 件数"),
    },
    // 操作と検証を繰り返すテストは、最初の区切りの順のみを検査する（正常系）
    {
      name: "test_require_test_sections_when_repeated",
      code: testWith("// 準備", "// 実行", "// 検証", "// 準備", "// 実行", "// 検証"),
    },
    // 入れ子の関数の中の区切りと、ブロックコメントも数える（正常系）
    {
      name: "test_require_test_sections_when_nested",
      code: "test('a', () => {\n  act(() => {\n    /* 実行 */\n    run();\n  });\n  // 検証\n  check();\n});",
    },
    // テスト以外の呼び出しは、区切りが無くても違反にしない（正常系）
    { name: "test_require_test_sections_when_other_call", code: "test.beforeEach(() => { run(); });\nsetup();" },
  ],
  invalid: [
    // 区切りが無いテストを違反にする（異常系）
    {
      name: "test_require_test_sections_when_no_comment",
      code: testWith(),
      errors: [{ messageId: "missingSections" }],
    },
    // 検証の区切りが無いテストを違反にする（異常系）
    {
      name: "test_require_test_sections_when_no_assert",
      code: testWith("// 準備", "// 実行"),
      errors: [{ messageId: "missingSections" }],
    },
    // 実行の区切りが無いテストを違反にする（異常系）
    {
      name: "test_require_test_sections_when_no_act",
      code: testWith("// 準備", "// 検証"),
      errors: [{ messageId: "missingSections" }],
    },
    // 区切りの単語で始まる通常のコメントは、区切りとして扱わない（異常系）
    {
      name: "test_require_test_sections_when_ordinary_comment",
      code: testWith("// 実行する値", "// 検証する値"),
      errors: [{ messageId: "missingSections" }],
    },
    // テストの外のコメントは、区切りとして扱わない（異常系）
    {
      name: "test_require_test_sections_when_outside",
      code: `// 実行\n${testWith()}\n// 検証`,
      errors: [{ messageId: "missingSections" }],
    },
    // 検証が実行より前にあるテストを違反にする（異常系）
    {
      name: "test_require_test_sections_when_assert_first",
      code: testWith("// 検証", "// 実行"),
      errors: [{ messageId: "wrongOrder" }],
    },
    // 準備が実行より後にあるテストを違反にする（異常系）
    {
      name: "test_require_test_sections_when_arrange_last",
      code: testWith("// 実行", "// 検証", "// 準備"),
      errors: [{ messageId: "wrongOrder" }],
    },
    // describe の中のテストも、テストごとに検査する（異常系）
    {
      name: "test_require_test_sections_when_in_describe",
      code: `describe('a', () => {\n${testWith("// 実行", "// 検証")}\n${testWith()}\n});`,
      errors: [{ messageId: "missingSections" }],
    },
  ],
});
