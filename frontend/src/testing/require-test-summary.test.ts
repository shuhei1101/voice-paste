import { RuleTester } from "eslint";

import { requireTestSummary } from "./require-test-summary";

new RuleTester().run("requireTestSummary", requireTestSummary, {
  valid: [
    // 直前のコメントの末尾が（正常系）なら違反にしない（正常系）
    { name: "test_require_test_summary", code: "// 空なら 0 を返却する（正常系）\ntest('a', () => {});" },
    // 直前のコメントの末尾が（異常系）なら違反にしない（正常系）
    { name: "test_require_test_summary_when_error_kind", code: "// 負数なら例外を送出する（異常系）\nit('a', () => {});" },
    // ブロックコメントも概要として扱う（正常系）
    { name: "test_require_test_summary_when_block_comment", code: "/** 空なら 0 を返却する（正常系） */\ntest('a', () => {});" },
    // コメントが連続する場合は、最後のコメントのみを判定する（正常系）
    {
      name: "test_require_test_summary_when_consecutive_comments",
      code: "// retry を指定した理由\n// 空なら 0 を返却する（正常系）\ntest('a', { retry: 2 }, () => {});",
    },
    // describe の中のテストも、直前のコメントで判定する（正常系）
    {
      name: "test_require_test_summary_when_nested",
      code: "describe('a', () => {\n  // 空なら 0 を返却する（正常系）\n  test('b', () => {});\n});",
    },
    // 準備処理・グループ化・fixture の定義は、コメントが無くても違反にしない（正常系）
    ...["beforeAll", "beforeEach", "afterAll", "afterEach", "aroundAll", "aroundEach", "describe", "suite"].map((name) => ({
      name: `test_require_test_summary_when_${name}`,
      code: `test.${name}(() => {});`,
    })),
    ...["extend", "override", "scoped"].map((name) => ({
      name: `test_require_test_summary_when_${name}`,
      code: `test.${name}({ a: 1 });`,
    })),
    // テスト以外の呼び出しは、コメントが無くても違反にしない（正常系）
    { name: "test_require_test_summary_when_other_call", code: "setup();\nclient.test('a');" },
  ],
  invalid: [
    // コメントが無いテストを違反にする（異常系）
    {
      name: "test_require_test_summary_when_no_comment",
      code: "test('a', () => {});",
      errors: [{ messageId: "missingSummary" }],
    },
    // コメントとテストの間に空行がある場合は、コメントが無いものとして扱う（異常系）
    {
      name: "test_require_test_summary_when_blank_line",
      code: "// 空なら 0 を返却する（正常系）\n\ntest('a', () => {});",
      errors: [{ messageId: "missingSummary" }],
    },
    // 前の文の行末のコメントは、テストのコメントとして扱わない（異常系）
    {
      name: "test_require_test_summary_when_trailing_comment",
      code: "setup(); // 初期化する（正常系）\ntest('a', () => {});",
      errors: [{ messageId: "missingSummary" }],
    },
    // 末尾に（正常系）も（異常系）も無いコメントを違反にする（異常系）
    {
      name: "test_require_test_summary_when_no_kind",
      code: "// 空なら 0 を返却する\ntest('a', () => {});",
      errors: [{ messageId: "missingKind" }],
    },
    // 区分がコメントの途中にある場合も違反にする（異常系）
    {
      name: "test_require_test_summary_when_kind_not_at_end",
      code: "// （正常系）空なら 0 を返却する\ntest('a', () => {});",
      errors: [{ messageId: "missingKind" }],
    },
    // it と、only・each などを付けたテストも検査する（異常系）
    ...["it", "test.only", "it.skip", "test.each([1])", "test.each`a`", "test.skipIf(true)", "test.concurrent.each([1])"].map(
      (callee) => ({
        name: `test_require_test_summary_when_${callee}`,
        code: `${callee}('a', () => {});`,
        errors: [{ messageId: "missingSummary" }],
      }),
    ),
  ],
});
