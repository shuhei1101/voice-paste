import { Linter } from "eslint";

import { definesTest, type ExpressionStatement } from "./test-definition";

/** コードの最初の文の式を取得する */
const expressionOf = (code: string): ExpressionStatement["expression"] => {
  const linter = new Linter();
  linter.verify(code, {});
  const statement = linter.getSourceCode().ast.body[0];
  if (statement?.type !== "ExpressionStatement") throw new Error(`式の文ではない: ${code}`);
  return statement.expression;
};

// test・it と、only・each などの派生の呼び出しは、テストの定義と判定する（正常系）
test.each([
  "test",
  "it",
  "test.only",
  "it.skip",
  "test.each([1])",
  "test.each`a`",
  "test.skipIf(true)",
  "test.concurrent.each([1])",
])("test_defines_test_when_%s", (callee) => {
  // 準備
  const expression = expressionOf(`${callee}('a', () => {});`);
  // 実行
  const result = definesTest(expression);
  // 検証
  expect(result).toBe(true);
});

// 準備処理・グループ化・fixture の定義は、テストの定義と判定しない（正常系）
test.each([
  "test.beforeAll",
  "test.beforeEach",
  "test.afterAll",
  "test.afterEach",
  "test.aroundAll",
  "test.aroundEach",
  "test.describe",
  "test.suite",
  "test.extend",
  "test.override",
  "test.scoped",
  "test.describe.each([1])",
])("test_defines_test_when_%s", (callee) => {
  // 準備
  const expression = expressionOf(`${callee}(() => {});`);
  // 実行
  const result = definesTest(expression);
  // 検証
  expect(result).toBe(false);
});

// 名前が異なる呼び出しと、先頭の名前が test・it でない呼び出しは、テストの定義と判定しない（正常系）
test.each(["setup()", "client.test('a')", "describe('a', () => {})"])("test_defines_test_when_other_call_%s", (code) => {
  // 準備
  const expression = expressionOf(code);
  // 実行
  const result = definesTest(expression);
  // 検証
  expect(result).toBe(false);
});

// 呼び出しでない式と、名前をたどれない呼び出しは、テストの定義と判定しない（異常系）
test.each(["test", "test.only", "test['only']('a')", "(() => {})('a')", "(0, test)('a')"])(
  "test_defines_test_when_unsupported_%s",
  (code) => {
    // 準備
    const expression = expressionOf(code);
    // 実行
    const result = definesTest(expression);
    // 検証
    expect(result).toBe(false);
  },
);
