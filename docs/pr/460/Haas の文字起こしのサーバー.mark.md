# Haas の文字起こしのサーバー

## 現状

<!-- table: {"kind": "data"} -->

| 分類 | ページ / ファイル | 概要 | 補足 |
| --- | --- | --- | --- |
| ドキュメント | [main.py](https://docs.shuhdev.com/voice-input/docs/module/MOD-101.py.yaml?rev=fix%2Ftranscription%2Fhaas-graph-capture-gc) | `load_engine` が作る `transcribe_chunks`・`time_chunks` の処理 | 更新対象 |
| ドキュメント | [haas_asr](https://docs.shuhdev.com/voice-input/docs/library/LIB-30.yaml?rev=fix%2Ftranscription%2Fhaas-graph-capture-gc) | 既知の問題と回避策の一覧。今回の異常終了の記載は無い | 更新対象 |
| ドキュメント | [録音を文字に起こす](https://docs.shuhdev.com/voice-input/docs/scenario/SC-9.yaml?rev=fix%2Ftranscription%2Fhaas-graph-capture-gc) | サーバーの異常終了からの復旧を含むシナリオ | 参照のみ。復旧の動作は変えない |
| 実装 | [haas_server/src/haas_server/main.py](https://github.com/shuhei1101/voice-paste/blob/develop/haas_server/src/haas_server/main.py) | `haas_asr.transcribe`・`model.transcribe` を呼ぶ。ガベージコレクションは制御していない | 更新対象 |
| 実装 | [haas_server/src/haas_server/app.py](https://github.com/shuhei1101/voice-paste/blob/develop/haas_server/src/haas_server/app.py) | 要求ごとに `model_lock` を取り、文字起こしを 1 件ずつ実行する | 参照のみ |
| テスト | [tests/unit/haas_server/test_main.py](https://github.com/shuhei1101/voice-paste/blob/develop/tests/unit/haas_server/test_main.py) | `load_engine` の単体テスト | 更新対象 |

<!-- /table -->

環境に入っている外部ライブラリのコードで、次を確認した。

| 箇所 | 内容 |
| --- | --- |
| NeMo の `tdt_label_looping.py` の `_full_graph_compile` | グラフの記録中に、復号のループの Python のコードを実行する。その間のガベージコレクションを止める処理は無い |
| `haas_asr/_nemo.py` の `compile_in_own_pool` | `_full_graph_compile` をグラフ専用のメモリプールで囲み、プールをグラフに保持させる。グラフが不要になるとプールも破棄される。ガベージコレクションは制御しない |
| PyTorch の `torch.cuda.graph` | `torch.compiler.config.force_cudagraph_gc` が真の場合のみ、記録の開始前に `gc.collect()` を呼ぶ。記録中のガベージコレクションは止めない |

## 変更方針

| 対象 | 方針 | 補足 |
| --- | --- | --- |
| 原因の検証 | 不要になった復号のオブジェクトを残した状態で、グラフの記録中に自動のガベージコレクションを発生させ、`c10::Error` での異常終了を再現する。同じ条件で、ガベージコレクションを止めた場合に異常終了しないことを確認する | PoC 検証で実施する。`gc.collect()` の明示の呼び出しは自動のガベージコレクションを止めても動作するため、再現には使用せず、しきい値の変更で発生させる |
| 異常終了の回避 | グラフの記録中に自動のガベージコレクションが動作しないようにする | `未確定`（決める段: PoC 検証） |
| `change_decoding_strategy` の影響 | `time_chunks` の呼び出しごとのグラフの再構築の回数と、解放待ちの GPU メモリの量を測定する | PoC 検証で測定する |
| GPU メモリ | ガベージコレクションを止める範囲を広げた場合に、長い音声の文字起こし中の GPU メモリの使用量が増え続けないことを確認する | PoC 検証で測定する |
| `embed_speaker` | 話者の特徴量の計算のみで復号を呼ばず、グラフを記録しないことを確認する | PoC 検証で確認する。記録する場合は回避の対象に含める |
| haas-asr のバージョン | 変えない | 固定先 `e8764a8` は 2026-12-29 時点で `main` の先頭と同じで、修正を含む commit が無い |

異常終了の回避の案:

| 案 | 内容 | メリット | デメリット |
| --- | --- | --- | --- |
| A | `transcribe_chunks`・`time_chunks` の実行中、自動のガベージコレクションを止め、終了後（例外の場合も）に戻す | Python の標準機能のみで完結し、外部ライブラリの内部の構造に依存しない | 1 回の呼び出しの間、循環参照に残ったメモリを解放しない |
| B | NeMo の `_full_graph_compile` を差し替え、グラフの記録中のみガベージコレクションを止める | 止める時間が短い | NeMo と haas_asr の非公開の関数に依存し、バージョンの変更で動作しなくなる |
| C | `torch.compiler.config.force_cudagraph_gc` を真にし、記録の開始前に回収する | 設定の変更のみで済む | 記録中のガベージコレクションは止まらず、異常終了が残る可能性がある |

推奨: A

外部ライブラリの更新の影響を受けず、記録中のガベージコレクションを確実に止められるため。メモリの使用量は PoC 検証で確認する。

## テスト結果

未実施。
