import type { Rule } from "eslint";

import { definesTest } from "./test-definition.ts";

/** 区切りのコメント（後ろに補足を続けてよい） */
const SECTION = /^(準備|実行・検証|実行|検証)(?=$|[\s（(：:])/;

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
  create: (context) => ({
    ExpressionStatement: (node) => {
      if (!definesTest(node.expression)) return;
      const sections = context.sourceCode
        .getCommentsInside(node)
        .flatMap((comment) => SECTION.exec(comment.value.trim())?.[1] ?? []);
      /** 区切りが最初に出る位置。無ければ -1 */
      const firstOf = (name: string): number => sections.findIndex((section) => section.includes(name));
      const [arrange, act, assert] = [firstOf("準備"), firstOf("実行"), firstOf("検証")];
      if (act === -1 || assert === -1) context.report({ node, messageId: "missingSections" });
      else if (arrange > act || act > assert) context.report({ node, messageId: "wrongOrder" });
    },
  }),
};
