import type { Rule } from "eslint";

/** テスト（`test`・`it`）の関数内が、準備・実行・検証の順のコメントで区切られていることを検査する ESLint の規則 */
export const requireTestSections: Rule.RuleModule = {
  meta: {
    type: "problem",
    schema: [],
    messages: {
      missingSections: "テストの関数内を「// 実行」と「// 検証」（一体の場合は「// 実行・検証」）のコメントで区切る",
      wrongOrder: "テストの関数内の区切りのコメントを、準備・実行・検証の順に並べる",
    },
  },
  create: () => {
    throw new Error("未実装");
  },
};
