import type { Rule } from "eslint";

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
  create: () => {
    throw new Error("未実装");
  },
};
