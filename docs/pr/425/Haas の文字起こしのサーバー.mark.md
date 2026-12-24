# Haas の文字起こしのサーバー

## 現状

<!-- table: {"kind": "data"} -->

| 分類 | ページ / ファイル | 概要 | 補足 |
| --- | --- | --- | --- |
| ドキュメント | [音声を文字に起こす](https://docs.shuhdev.com/voice-input/docs/interface/IF-12.py.yaml?rev=fix%2Ftranscription%2Fhaas-server-recovery) | POST /transcriptions の入出力とフロー。異常終了のフローは無い | 更新対象 |
| ドキュメント | [準備できたかを返す](https://docs.shuhdev.com/voice-input/docs/interface/IF-13.py.yaml?rev=fix%2Ftranscription%2Fhaas-server-recovery) | GET /health。常駐アプリが起動時に使用すると記載 | 更新対象（復旧時の使用の追記） |
| ドキュメント | [サーバー](https://docs.shuhdev.com/voice-input/docs/module/MOD-98.yaml?rev=fix%2Ftranscription%2Fhaas-server-recovery)・[main.py](https://docs.shuhdev.com/voice-input/docs/module/MOD-101.py.yaml?rev=fix%2Ftranscription%2Fhaas-server-recovery) | ログの置き場所と、サーバーの入口 | 更新対象 |
| ドキュメント | [サーバーのログ](https://docs.shuhdev.com/voice-input/docs/data/DATA-16.yaml?rev=fix%2Ftranscription%2Fhaas-server-recovery)・[ER 図](https://docs.shuhdev.com/voice-input/docs/er/ER-2.yaml?rev=fix%2Ftranscription%2Fhaas-server-recovery) | `~/.local/state/voice-paste/haas_server.log` の構造 | 更新対象 |
| 実装 | [haas_server/src/haas_server/main.py](https://github.com/shuhei1101/voice-paste/blob/develop/haas_server/src/haas_server/main.py) | ログは Python の logging のみをファイルへ書き込み、標準エラー出力は残らない | 更新対象 |
| 実装 | [haas_server/start.sh](https://github.com/shuhei1101/voice-paste/blob/develop/haas_server/start.sh) | `systemd-run --scope` か直接の `exec` で Python を起動する | 参照のみ。記録は `main.py` で行う |

<!-- /table -->

## 変更方針

| 対象 | 方針 | 補足 |
| --- | --- | --- |
| 標準エラー出力の記録 | プロセスの標準エラー出力を、WSL の中の `~/.local/state/voice-paste/haas_server_stderr.log` へ追記する | C++ の `terminate` と CUDA のエラーは Python の logging を通らないため、ファイルディスクリプタの単位で受ける。常駐アプリが起動していないサーバーでも残る |
| ファイルの分割 | `haas_server.log` とは別のファイルにする | `haas_server.log` は大きさで切り替わり、開いたままの標準エラー出力の書き込み先とずれるため。大きさはサーバーの起動時に確認し、1 MB を超えていれば 1 つ前の世代（`haas_server_stderr.log.1`）へ切り替える |
| スタックトレース | `faulthandler` で、SIGABRT・SIGSEGV などの異常終了時に Python のスタックトレースを同じファイルへ書き込む | 標準ライブラリのため依存は増えない。文字起こしワーカーの `worker_crash.log` と同じ方法 |
| 起動の区切り | 起動ごとに日時とプロセスの番号を 1 行書き込む | 標準エラー出力の行は日時を持たないため、どの起動の異常終了かを特定できるようにする |
| 標準エラー出力の量の確認 | 実装の工程で、GPU の環境でサーバーを起動して録音を起こし、起動 1 回と要求 1 件ごとに記録が増える量を実測する。NeMo の WARNING 以上のログも対象に含める | 動いている間は切り替えないため、1 MB は大きさの上限にならない。要求ごとに増える場合は、切り替えの方法を見直す |
| 記録の失敗 | 記録のファイルを開けない場合は、警告を `haas_server.log` に残し、記録なしで起動を続ける | 文字起こしに要らない補助の記録のため |
| 結合テストの書き込み先 | 結合テスト作成の工程で、`tests/integration/haas_server/fake_server.py` の `STDERR_FILE` も一時フォルダへ差し替える | `LOG_FILE` のみの差し替えでは、既存の結合テストが実際のホームの記録へ書き込むため |
| API | 変えない | 異常終了した要求は応答を返却できず、接続が切れる |

## 設計書の確定コミット

| 工程 | 範囲 | 補足 |
| --- | --- | --- |
| データ設計 | `2e60bc98..51e64b0b` | SC-9 の補足「異常終了の理由」の記録先の名前を含む |
| インターフェース定義設計 | `51e64b0b..43e25eb0` | データ設計のレビューの提案の反映（DATA-19・ER-2）を含む |
| モジュール構成設計 | `43e25eb0..2dba3c44` | インターフェース定義設計のレビューの提案の反映（IF-12）を含む |
| モジュール構成設計 | `2dba3c44..bde132fb` | レビューの指摘の修正 |

## 実装

| 項目 | 内容 |
| --- | --- |
| 標準エラー出力の量の実測 | 2026-12-24 に、GPU（RTX 5070）で Haas-ja-v1.5 のサーバーを別のポートと一時フォルダの記録で起動し、合成した音声を 10 件（5 秒 8 件・40 秒 2 件、単語あり 8 件・なし 2 件）送信した。起動 1 回で 490 バイト（起動の行と NeMo の WARNING 2 件）増え、要求では 1 件も増えなかった。1 MB に達するのは約 2,000 回の起動の後のため、切り替えの方法は変えない |
| 異常終了の記録の確認 | `_record_stderr` を呼んだ後に C のライブラリから標準エラー出力へ書き込み、`os.abort` で終わらせた（モデルは読み込まない）。起動の行・C の出力・Python の出力・スタックトレースがこの順に残った |

## テスト結果

### 単体

| ファイル | メソッド | 変更種別 | 結果 | 補足 |
| --- | --- | --- | --- | --- |
| [tests/unit/haas_server/test_main.py](https://github.com/shuhei1101/voice-paste/blob/develop/tests/unit/haas_server/test_main.py) | 全実行 | 変更 | ✓ | 1234 件 pass・61 件 skip（`tests/unit` の全件）<br>`テスト結果/20261224124014_764e47e_単体テスト.log` |

lint は違反なし（`テスト結果/20261224123127_590a080_lint.log`）。結合テストのコードを追加した後も違反なし（`テスト結果/20261224125506_86add27_lint.log`）。
`develop` を取り込んだ後の全件も、単体テストは 1234 件 pass・61 件 skip（`テスト結果/20261224131245_cb03946_単体テスト.log`）、lint は違反なし（`テスト結果/20261224131245_cb03946_lint.log`）。
続けて [#428](https://github.com/shuhei1101/voice-paste/pull/428) を取り込んだ後も、lint は違反なし（`テスト結果/20261224131817_e717c04_lint.log`）。Python のコードは変わらないため、単体・結合テストは再実行していない。

### 結合テストの実行範囲

常駐アプリの変更も含む。`pyproject.toml` の変更は lint の対象外の指定のみ。
設計書・PR ドキュメント・単体テストを参照する結合テストは無い。

<!-- table: {"kind": "data"} -->

| 変更したファイル | 結果 | 実行する結合テスト | 結合テストが無いエントリーポイント |
| --- | --- | --- | --- |
| `docs/architecture/ARCH-1.yaml` | R7 | - | - |
| `docs/data/DATA-19.yaml` | R7 | - | - |
| `docs/data/index.yaml` | R7 | - | - |
| `docs/er/ER-2.yaml` | R7 | - | - |
| `docs/guide/文字起こしのエンジン/guide-engine-haas.yaml` | R7 | - | - |
| `docs/interface/IF-12.py.yaml` | R7 | - | - |
| `docs/interface/IF-13.py.yaml` | R7 | - | - |
| `docs/module/MOD-101.py.yaml` | R7 | - | - |
| `docs/module/MOD-110.py.yaml` | R7 | - | - |
| `docs/module/MOD-96.py.yaml` | R7 | - | - |
| `docs/module/MOD-97.py.yaml` | R7 | - | - |
| `docs/module/MOD-98.yaml` | R7 | - | - |
| `docs/nonfunctional/NFR-1.yaml` | R7 | - | - |
| `docs/pr/425/Haas の文字起こしのサーバー.mark.md` | R7 | - | - |
| `docs/pr/425/README.md` | R7 | - | - |
| `docs/pr/425/requirements.yaml` | R7 | - | - |
| `docs/pr/425/tasks.yaml` | R7 | - | - |
| `docs/pr/425/テスト結果/20261224123116_1c889ac_単体テスト.log` | R7 | - | - |
| `docs/pr/425/テスト結果/20261224123127_590a080_lint.log` | R7 | - | - |
| `docs/pr/425/テスト結果/20261224124014_764e47e_単体テスト.log` | R7 | - | - |
| `docs/pr/425/テスト結果/20261224125506_86add27_lint.log` | R7 | - | - |
| `docs/pr/425/テスト結果/20261224131245_cb03946_lint.log` | R7 | - | - |
| `docs/pr/425/テスト結果/20261224131245_cb03946_単体テスト.log` | R7 | - | - |
| `docs/pr/425/テスト結果/20261224131245_cb03946_結合テスト.log` | R7 | - | - |
| `docs/pr/425/テスト結果/20261224131817_e717c04_lint.log` | R7 | - | - |
| `docs/pr/425/常駐アプリ.mark.md` | R7 | - | - |
| `docs/pr/425/要件.mark.md` | R7 | - | - |
| `docs/pr/files.yml` | R7 | - | - |
| `docs/scenario/SC-5.yaml` | R7 | - | - |
| `docs/scenario/SC-9.yaml` | R7 | - | - |
| `haas_server/src/haas_server/main.py` | R7 | `tests/integration/haas_server/test_shutdown.py`・`tests/integration/haas_server/test_transcribe.py` | - |
| `src/voice_paste/features/transcription/engines/haas.py` | R7 | - | エンジンの準備（`start_haas`）。単体テスト `test_haas.py` で確認する |
| `src/voice_paste/integrations/haas/server.py` | R7 | - | サーバーの起動と停止（`HaasServer`）。単体テスト `test_server.py` で確認する |
| `src/voice_paste/integrations/haas/transcriber.py` | R7 | - | 録音の送信（`HaasTranscriber`）。単体テスト `test_transcriber.py` で確認する |
| `tests/unit/haas_server/test_main.py` | R7 | - | - |
| `tests/unit/voice_paste/features/transcription/engines/test_haas.py` | R7 | - | - |
| `tests/unit/voice_paste/integrations/haas/test_server.py` | R7 | - | - |
| `tests/unit/voice_paste/integrations/haas/test_transcriber.py` | R7 | - | - |
| `pyproject.toml` | R7 | - | - |
| `tests/files.yml` | R7 | - | - |
| `tests/integration/haas_server/fake_server.py` | R7 | `tests/integration/haas_server/test_shutdown.py`・`tests/integration/haas_server/test_transcribe.py` | - |
| `tests/integration/haas_server/helpers.py` | R7 | `tests/integration/haas_server/test_shutdown.py`・`tests/integration/haas_server/test_transcribe.py`・`tests/integration/haas_server/test_health.py` | - |
| `tests/integration/haas_server/server_process.py` | R7 | `tests/integration/haas_server/test_shutdown.py`・`tests/integration/haas_server/test_transcribe.py` | - |
| `tests/integration/haas_server/test_shutdown.py` | R2 | `tests/integration/haas_server/test_shutdown.py` | - |
| `tests/integration/haas_server/test_transcribe.py` | R2 | `tests/integration/haas_server/test_transcribe.py` | - |

<!-- /table -->

### 結合

| ファイル | メソッド | 変更種別 | 結果 | 補足 |
| --- | --- | --- | --- | --- |
| [tests/integration/haas_server/test_transcribe.py](https://github.com/shuhei1101/voice-paste/blob/develop/tests/integration/haas_server/test_transcribe.py) | 全実行 | 変更 | ✓ | 22 件 pass。`test_error_when_server_crashed` を新規に追加<br>`テスト結果/20261224131245_cb03946_結合テスト.log` |
| [tests/integration/haas_server/test_shutdown.py](https://github.com/shuhei1101/voice-paste/blob/develop/tests/integration/haas_server/test_shutdown.py) | 全実行 | 変更 | ✓ | 3 件 pass。同上のログ |
| [tests/integration/haas_server/test_health.py](https://github.com/shuhei1101/voice-paste/blob/develop/tests/integration/haas_server/test_health.py) | 全実行 | 実行のみ | ✓ | 2 件 pass。同上のログ |
