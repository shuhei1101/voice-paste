# CI

## 現状

| 分類 | ページ / ファイル | 概要 | 補足 |
| --- | --- | --- | --- |
| ドキュメント | [テストの全件実行（IF-15）](https://docs.shuhdev.com/voice-input/docs/interface/IF-15.yaml?rev=develop) | テストの全件実行の workflow の入力・制約・フロー | 8 件のフローと 9 件の step を記載済み。更新しない |
| ドキュメント | [テスト実行方法（TP-1）](https://docs.shuhdev.com/voice-input/docs/test-procedure/TP-1.yaml?rev=develop) | テストの層ごとの実行コマンド | E2E テストは `TL-6`。更新しない |
| 実装 | [.github/workflows/test.yml](https://github.com/shuhei1101/voice-paste/blob/develop/.github/workflows/test.yml) | 層のテストを回す workflow | 層ごとに `if` で step を分けている。変更しない |
| テスト | [tests/e2e/workflow/test_test_yml.py](https://github.com/shuhei1101/voice-paste/blob/develop/tests/e2e/workflow/test_test_yml.py) | `IF-15` の対応テスト | テスト関数 7 件・`STEPS` 5 件。更新対象 |
| テスト | [vite.config.ts](https://github.com/shuhei1101/voice-paste/blob/develop/vite.config.ts) | Vitest の `jsdom` と `browser` のプロジェクトの定義 | 検証用のブランチのテストのファイル名を決める際に参照する。変更しない |

## 変更方針

| 対象 | 方針 | 補足 |
| --- | --- | --- |
| 確認する step | `STEPS` の固定の一覧をやめ、`test.yml` の `jobs.test.steps[].name` から取得する | step を追加して期待値を直さなかった場合に、テストが失敗する。GitHub が追加する step は今までどおり除く |
| step ごとの期待値 | 層ごとに、実行する step を `success`、実行しない step を `skipped` にした期待値を持つ | 値は下の表のとおり |
| 失敗の期待値 | 「テストを回す」の失敗は、層の期待値の「テストを回す」を `failure` にする。道具の導入の失敗は、`unit` の期待値の「Python の依存を入れる」を `failure`、「テストを回す」を `skipped` にする | 層の外のパスのフローは `integration`、ほかの失敗のフローは `unit` を元にする |
| 既存の 7 件のテスト関数 | フローの層の期待値と突き合わせる | 結論・ログの確認は変更しない |
| `test_normal_when_frontend_unit` | `frontend/src/` の既存のテストのファイルを全て削除し、jsdom で pass する `*.test.ts` 1 件とブラウザーで pass する `*.browser.test.ts` 1 件を配置したブランチで、`layer: frontend-unit` を起動する | `frontend/src/testing/` の準備用のファイルは Vitest の設定が参照するため残す |
| `test_normal_when_frontend_unit` の確認 | 実行の結論が `success`、step の結論が `frontend-unit` の期待値、`test-log` に両方のプロジェクトのテストの行と、2 件 pass の集計の行がある | ログの色のエスケープシーケンスを除いてから突き合わせる |
| 動作確認 | `TP-1` の `TL-5`（lint）と `TL-6`（E2E テスト）を全件実行し、全件の pass を確認する | `TL-6` は検証用のブランチを push して GitHub Actions を 8 回起動する。費用は無い |

成功で終わるフローの、層ごとの step の期待値は次のとおり。

| step | `unit` | `integration` | `frontend-unit` |
| --- | --- | --- | --- |
| ブランチを取得する | `success` | `success` | `success` |
| uv を入れる | `success` | `success` | `skipped` |
| Python の依存を入れる | `success` | `success` | `skipped` |
| ブラウザを入れる | `skipped` | `success` | `skipped` |
| Node.js を入れる | `skipped` | `skipped` | `success` |
| Node.js の依存を入れる | `skipped` | `skipped` | `success` |
| 画面のテストのブラウザを入れる | `skipped` | `skipped` | `success` |
| テストを回す | `success` | `success` | `success` |
| ログを成果物に上げる | `success` | `success` | `success` |

## テスト結果

### 単体

なし。
変更したファイルは E2E テストと PR ドキュメントのみで、規約『V字モデル』の対応表で対応する単体テストが無い。

### lint

| コマンド | 結果 | 補足 |
| --- | --- | --- |
| `TP-1` の `TL-5` の全件実行 | ✓ | 違反 0 件<br>`テスト結果/20261223023241_bca7739_lint.log` |

### 結合

なし。
E2E テストのみの変更で、結合テストの対象のコードを変更していない。

### E2E

| ファイル | メソッド | 変更種別 | 結果 | 補足 |
| --- | --- | --- | --- | --- |
| [tests/e2e/workflow/test_test_yml.py](https://github.com/shuhei1101/voice-paste/blob/develop/tests/e2e/workflow/test_test_yml.py) | 全実行 | 変更 | ✓ | 8 テスト pass（919 秒）。`test_normal_when_frontend_unit` は新規<br>`テスト結果/20261223022812_276f2ac_E2Eテスト.log` |

E2E テストの実行後、8 件のテスト関数を `# 準備`・`# 実行`・`# 検証` で区切り、docstring を規約『テスト方針』の書式に修正した。
理由はレビューの指摘で、入力と期待値は変更していないため、E2E テストは再実行していない（reviewer が再実行は不要と判断した）。
