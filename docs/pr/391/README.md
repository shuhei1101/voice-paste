# 型検査の設定を knowledge の規約（Any の禁止・ベースラインの lock・Literal の網羅）にそろえる

## 概要

Python・TypeScript の型検査を knowledge の規約の設定で動かし、Any の流入・理由の無い抑止・値の閉じた分岐の漏れで失敗させる。
既存の違反は件数が減る方向にだけ変わるように記録し、新規の違反だけで失敗させる。

## 背景

[Issue #390](https://github.com/shuhei1101/voice-paste/issues/390) の要望。
knowledge の規約（2026-12-16 の [a777d2a](https://github.com/shuhei1101/knowledge/commit/a777d2ac850c9031a552cefba6325c6bc4e1116b)）が型検査の設定を次のように決めた。

| 規約 | 決めたこと |
| --- | --- |
| スタイル（`python-core-style`） | basedpyright の `reportAny`・抑止のコメントの規則・`reportImplicitOverride`・`reportUnreachable`・`reportMissingTypeStubs`、ruff の `PGH003`・`FBT`。既存の違反はベースラインと `per-file-ignores` に記録し、ベースラインの変化で失敗させる |
| 型ヒント（`python-core-type-hint`） | 値の閉じた引数・フィールドを `Literal`・`StrEnum` にし、`match` と `assert_never` で網羅する |
| TypeScript のスタイル（`typescript-core-style`） | tsconfig の `exactOptionalPropertyTypes`・`noPropertyAccessFromIndexSignature` など、typescript-eslint の `strictTypeChecked` と `switch-exhaustiveness-check`・`consistent-type-assertions`。既存の違反は `eslint-suppressions.json` に記録する |

[#364](https://github.com/shuhei1101/voice-paste/issues/364)（作業 PR [#368](https://github.com/shuhei1101/voice-paste/pull/368)）で ruff・basedpyright を入れ、[#369](https://github.com/shuhei1101/voice-paste/issues/369)（作業 PR [#370](https://github.com/shuhei1101/voice-paste/pull/370)）で既存の違反の記録を空にした。
今回の規則の追加で増える違反を記録するため、ベースラインと一括の抑止を再作成する。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理と変更箇所の由来 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリ（外の端末の画面とテストを含む）の計画書 |
| [文字起こしワーカー](./文字起こしワーカー.mark.md) | 文字起こしワーカーの計画書 |
| [話者分離ワーカー](./話者分離ワーカー.mark.md) | 話者分離ワーカーの計画書 |
| [Haas の文字起こしのサーバー](./Haas%20の文字起こしのサーバー.mark.md) | Haas の文字起こしのサーバーの計画書 |
