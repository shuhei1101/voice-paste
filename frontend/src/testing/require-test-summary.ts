import type { Rule } from "eslint";

import { definesTest, type ExpressionStatement } from "./test-definition.ts";

/** コメントの末尾の区分 */
const KIND_AT_END = /（(?:正常系|異常系)）$/;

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
