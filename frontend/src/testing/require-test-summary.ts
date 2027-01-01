import type { Rule } from "eslint";

type ExpressionStatement = Parameters<NonNullable<Rule.RuleListener["ExpressionStatement"]>>[0];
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

/** コメントの末尾の区分 */
const KIND_AT_END = /（(?:正常系|異常系)）$/;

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

const definesTest = (expression: Expression): boolean => {
  if (expression.type !== "CallExpression") return false;
  const [root, ...properties] = calleeNames(expression);
  return root !== undefined && TEST_FUNCTIONS.has(root) && !properties.some((name) => NON_TEST_PROPERTIES.has(name));
};

/** 直前の行に単独で記載したコメントの本文。無ければ null */
const summaryOf = (sourceCode: Rule.RuleContext["sourceCode"], node: ExpressionStatement): string | null => {
  const comment = sourceCode.getCommentsBefore(node).at(-1);
  if (!comment?.loc || comment.loc.end.line + 1 !== node.loc?.start.line) return null;
  // 前の文の行末のコメントは、テストの概要ではない
  const previous = sourceCode.getTokenBefore(comment);
  return previous?.loc.end.line === comment.loc.start.line ? null : comment.value.trim();
};

/** テスト（`test`・`it`）の直前の行に、末尾が（正常系）か（異常系）のコメントがあることを検査する ESLint の規則 */
export const requireTestSummary: Rule.RuleModule = {
  meta: {
    type: "problem",
    schema: [],
    messages: {
      missingSummary: "テストの直前の行に、条件と期待する結果の概要をコメントで記載する",
      missingKind: "テストの直前のコメントの末尾に（正常系）か（異常系）を付ける",
    },
  },
  create: (context) => ({
    ExpressionStatement: (node) => {
      if (!definesTest(node.expression)) return;
      const summary = summaryOf(context.sourceCode, node);
      if (summary === null) context.report({ node, messageId: "missingSummary" });
      else if (!KIND_AT_END.test(summary)) context.report({ node, messageId: "missingKind" });
    },
  }),
};
