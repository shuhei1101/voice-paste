import type { Rule } from "eslint";

/** 式の文のノード */
export type ExpressionStatement = Parameters<NonNullable<Rule.RuleListener["ExpressionStatement"]>>[0];
type Expression = ExpressionStatement["expression"];

/** テストを定義する関数の名前 */
const TEST_FUNCTIONS: ReadonlySet<string> = new Set(["test", "it"]);

/** テストを定義しない `test` のプロパティ（準備処理・グループ化・fixture の定義） */
const NON_TEST_PROPERTIES: ReadonlySet<string> = new Set([
  "beforeAll",
  "beforeEach",
  "afterAll",
  "afterEach",
  "aroundAll",
  "aroundEach",
  "describe",
  "suite",
  "extend",
  "override",
  "scoped",
]);

/** 呼び出し元をたどった名前の並び（`test.each([1])("a")` は `test`・`each`）。名前でない式を含む場合は空 */
const calleeNames = (expression: Expression): string[] => {
  if (expression.type === "Identifier") return [expression.name];
  if (expression.type === "TaggedTemplateExpression") return calleeNames(expression.tag);
  if (expression.type === "CallExpression") {
    return expression.callee.type === "Super" ? [] : calleeNames(expression.callee);
  }
  if (expression.type !== "MemberExpression") return [];
  const { object, property } = expression;
  if (object.type === "Super" || property.type !== "Identifier") return [];
  const names = calleeNames(object);
  return names.length === 0 ? [] : [...names, property.name];
};

/** テスト（`test`・`it` と、`test.each` などの派生）を定義する式か */
export const definesTest = (expression: Expression): boolean => {
  if (expression.type !== "CallExpression") return false;
  const [root, ...properties] = calleeNames(expression);
  return root !== undefined && TEST_FUNCTIONS.has(root) && !properties.some((name) => NON_TEST_PROPERTIES.has(name));
};
