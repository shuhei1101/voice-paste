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
| 原因の検証 | 不要になった復号のオブジェクトを残した状態で、グラフの記録中に自動のガベージコレクションを発生させ、`c10::Error` での異常終了を再現する。同じ条件で、ガベージコレクションを止めた場合に異常終了しないことを確認する | PoC 検証で実施済み。`gc.collect()` の明示の呼び出しは自動のガベージコレクションを止めても動作するため、再現には使用せず、しきい値の変更で発生させる |
| 異常終了の回避 | 案 D。モデルの読み込み後に `gc.collect()` と `gc.freeze()` を 1 回呼ぶ。`transcribe_chunks`・`time_chunks` の実行中は自動のガベージコレクションを止め、終了後（例外の場合も）に元の状態へ戻す。`time_chunks` の終了後は `gc.collect()` を呼び、不要になったグラフとメモリプールを解放する | [PoC 結果](#poc-結果) で決定 |
| `change_decoding_strategy` の影響 | 変えない。復号のオブジェクトの置き換えにより、グラフは `transcribe_chunks`・`time_chunks` の呼び出しごとに 1 回ずつ再構築される | 再構築を減らす変更は、異常終了の回避に不要 |
| GPU メモリ | 要求の終了ごとの `gc.collect()` で、不要になったメモリプールを次の要求へ残さない | 748 要求の間、確保量は一定（最大 2,382 MiB） |
| `embed_speaker` | 対象に含めない | グラフの記録は 0 回 |
| テストへの影響 | `load_engine` を呼ぶテストは `gc.freeze` を差し替える。単体テストは `fake_haas_asr` の fixture、結合テストは `tests/integration/haas_server/helpers.py` の `engine()` で行う | 差し替えない場合、pytest のプロセス全体のオブジェクトが回収対象から除外され、以後のテストに残る |
| haas-asr のバージョン | 変えない | 固定先 `e8764a8` は 2026-12-29 時点で `main` の先頭と同じで、修正を含む commit が無い |

異常終了の回避の案:

| 案 | 内容 | メリット | デメリット |
| --- | --- | --- | --- |
| A | `transcribe_chunks`・`time_chunks` の実行中、自動のガベージコレクションを止め、終了後（例外の場合も）に戻す | Python の標準機能のみで完結し、外部ライブラリの内部の構造に依存しない | 1 回の呼び出しの間、循環参照に残ったメモリを解放しない |
| B | NeMo の `_full_graph_compile` を差し替え、グラフの記録中のみガベージコレクションを止める | 止める時間が短い | NeMo と haas_asr の非公開の関数に依存し、バージョンの変更で動作しなくなる |
| C | `torch.compiler.config.force_cudagraph_gc` を真にし、記録の開始前に回収する | 設定の変更のみで済む | 記録中のガベージコレクションは止まらず、異常終了が残る可能性がある |
| D | 案 A に、モデルの読み込み後の `gc.freeze()` と、`time_chunks` の終了後の `gc.collect()` を加える | 案 A の利点に加え、GPU メモリが増えない。`gc.freeze()` で読み込み済みのオブジェクトを走査の対象から外すため、1 回の回収が約 6 ms で済む | 読み込み時に残っていたオブジェクトは、サーバーの終了まで回収の対象にならない |

採用: D

案 A のみでは、処理時間が基準を超え、Vocabulary ありの GPU メモリの確保量が最大 10,660 MiB に達したため（[PoC 結果](#poc-結果)）。

## 設計書の確定コミット

| 工程 | 範囲 | 補足 |
| --- | --- | --- |
| モジュール構成設計 | `b93e140b..1e58fb2f` | 外部ライブラリ（LIB-30）の既知の問題の追加を含む |
| モジュール構成設計 | `1e58fb2f..19db79a5` | レビューの提案の反映 |
| モジュール構成設計 | `19db79a5..c0d16d91` | 実装の工程での `_pause_gc` の戻り値の型の修正 |

## PoC 結果

検証コードは [verify.py](https://github.com/shuhei1101/voice-paste/blob/2adfbd6f/docs/pr/461/poc/verify.py)、測定ごとの値は [results.txt](https://github.com/shuhei1101/voice-paste/blob/2adfbd6f/docs/pr/461/poc/results.txt) にある。

<!-- table: {"kind": "data"} -->

| 検証構成 | 成功条件 | 結果 | PoC PR | 補足 |
| --- | --- | --- | --- | --- |
| 回避なし + 再現用の処理 | 確認 1: 3 経路で各 3 回、`!is_capture_context()` の `c10::Error` で異常終了し、スタックに `~MemPool()` がある | ✓ 9/9 回 | [#461](https://github.com/shuhei1101/voice-paste/pull/461)（closed） | 原因の仮説が成立 |
| 案 A | 確認 2: 3 経路で各 20 回、異常終了せず、記録中の回収が 0 回で、対象のプールが残る | ✓ 60/60 回 | 同上 | - |
| 案 A | 確認 3: 748 要求を完了する（Vocabulary なし・あり） | ✓ 2/2 回 | 同上 | - |
| 案 A | 確認 4: 後半の GPU メモリの確保量の最大が、前半の 1.05 倍以下 | ✓ 0.95 倍・0.82 倍 | 同上 | Vocabulary なしは 2,894 → 2,738 MiB。ありは 10,660 → 8,748 MiB で、12 GB の GPU の上限に近い |
| 案 A | 確認 5: 文字と時刻が回避なしと一致する | ✓ 全て一致 | 同上 | 回避なしどうしも一致 |
| 案 A | 確認 6: 処理時間の中央値が回避なしの 1.05 倍以下 | ✗ 1.07 倍 | 同上 | 17.14 秒と 16.05 秒。稼働中のサーバーの処理と重なった 1 回を除いた 2 回の値。除いた分の再測定は、不採用のため実施していない |
| 案 B | 確認 5・6（1 回のみ） | ✗ 1.15 倍 | 同上 | 18.45 秒。プールは 54 個まで残った。不採用 |
| 案 A + 要求ごとの `gc.collect()`（`gc.freeze()` なし） | 確認 5・6（1 回のみ） | ✗ 2.81 倍 | 同上 | 45.12 秒。回収 1 回が 486 ms。不採用 |
| 案 D | 確認 2 | ✓ 60/60 回 | 同上 | 採用 |
| 案 D | 確認 3 | ✓ 2/2 回 | 同上 | - |
| 案 D | 確認 4 | ✓ 1.00 倍 | 同上 | 748 要求の間一定で、Vocabulary なしは 2,338 MiB、ありは 2,382 MiB |
| 案 D | 確認 5 | ✓ 全て一致 | 同上 | 748 要求の結果も案 A と一致 |
| 案 D | 確認 6 | ✓ 1.01 倍 | 同上 | 14.90 秒と 14.69 秒（各 3 回の中央値） |

<!-- /table -->

結論: 成立。案 D を採用する。
原因は、グラフの記録中に動作した自動のガベージコレクションが、不要になった復号のオブジェクトのメモリプールを破棄することである。回避なしでは、既定のしきい値の 50 要求でも、記録中の回収が 13 回（Vocabulary ありは 6 回）動作した。

基準を設けずに記録した値:

- グラフの再構築は、`transcribe_chunks`・`time_chunks` の呼び出しごとに 1 回
- `embed_speaker` のグラフの記録は 0 回

測定の制約:

- Vocabulary ありの処理時間は、確認 6 の対象外の参考値とする。端末の負荷が高く（load average 22〜34）、同じ条件でも 50 要求の時間が、回避なしで 19.3〜44.8 秒、案 D で 21.0〜52.3 秒の範囲でばらついた。案 D による遅延の有無は判定できていない
- 測定中の 2026-12-29 01:27 に、稼働中のサーバーが同じ `c10::Error` で異常終了し、01:29 に自動の再起動で復旧した。スタックに `~MemPool()` とガベージコレクションがあり、この Issue の不具合の 6 回目の発生である

最小再現コードの要点:

```python
# 再現: 不要になった復号のオブジェクトを若い世代に残し、記録の開始時に自動の回収を発生させる
gc.set_threshold(10**9)
engine.time_chunks(chunk, None, options)  # 終了時に復号のオブジェクトを置き換え、プールが不要になる
# _before_outer_loop を差し替え、CUDA の記録中の最初の呼び出しで実行する
gc.set_threshold(1, 1, 1)

# 回避（案 D）
gc.collect()
gc.freeze()  # モデルの読み込み後に 1 回

gc.disable()
try:
    engine.time_chunks(chunk, None, options)
finally:
    gc.enable()
gc.collect()  # 不要になったグラフとプールを、記録中でない時点で解放する
```

## 実装

| 項目 | 内容 |
| --- | --- |
| 実装したコードでの異常終了の確認 | 2026-12-29 に、GPU（RTX 5070）で確認した。不要になった復号のオブジェクトを残し、グラフの記録中に自動のガベージコレクションを発生させる条件で、修正前の `main.py`（`develop`）は 3 経路の各 1 回とも `c10::Error` で異常終了し、修正後の `main.py` は 3 経路の各 20 回とも異常終了しなかった |
| 長い音声の確認 | 修正後の `main.py` で、1 要求ごとに `transcribe_chunks` → `time_chunks` を呼ぶ 748 要求を、Vocabulary なし・ありとも最後まで完了した。記録中の回収は 0 回で、GPU メモリの確保量は一定（最大 2,338 MiB・2,382 MiB） |
| 結果の一致 | 50 要求の文字と時刻は、Vocabulary なし・ありとも、PoC の回避なしの結果と一致した |
| 確認の方法 | PoC の [verify.py](https://github.com/shuhei1101/voice-paste/blob/2adfbd6f/docs/pr/461/poc/verify.py) を、実装した `load_engine` の関数をそのまま呼ぶように変更して実行した（変更点は `実装の確認/verify.diff`）。HTTP の要求は経由していない |
| 実行ごとの出力 | `実装の確認/results.txt`。初回の出力は残していないため、同じ条件で再実行した出力を配置した。上の表の値は、初回と再実行で一致した |
| 748 要求の結果の比較 | PoC の結果とは比べていない。録音の履歴が PoC の後に増え、末尾から先頭へ戻って切り出す音声の内容が異なるため |

## テスト結果

### 単体

| ファイル | メソッド | 変更種別 | 結果 | 補足 |
| --- | --- | --- | --- | --- |
| [tests/unit/haas_server/test_main.py](https://github.com/shuhei1101/voice-paste/blob/develop/tests/unit/haas_server/test_main.py) | 全実行 | 変更 | ✓ | 1292 件 pass・69 件 skip（`tests/unit` の全件。このファイルは 22 件で、7 件を新規に追加）<br>`テスト結果/20261229033814_013f0e3_単体テスト.log`<br>実装の前の Red は `テスト結果/20261229030149_09d0856_単体テスト.log` |

lint は違反なし（`テスト結果/20261229032949_013f0e3_lint.log`）。
フロントエンドの単体テスト（TL-7）は、`frontend/` を変更していないため実行していない。

### 結合テストの実行範囲

`main.py` は、`helpers.py` の `engine()` が呼ぶ `load_engine` を通じて、3 つの結合テストのファイル全てが使用する。
設計書・PR ドキュメント・単体テストを参照する結合テストは無い。

<!-- table: {"kind": "data"} -->

| 変更したファイル | 結果 | 実行する結合テスト | 結合テストが無いエントリーポイント |
| --- | --- | --- | --- |
| `docs/library/LIB-30.yaml` | R7 | - | - |
| `docs/module/MOD-101.py.yaml` | R7 | - | - |
| `docs/pr/460/Haas の文字起こしのサーバー.mark.md` | R7 | - | - |
| `docs/pr/460/README.md` | R7 | - | - |
| `docs/pr/460/requirements.yaml` | R7 | - | - |
| `docs/pr/460/tasks.yaml` | R7 | - | - |
| `docs/pr/460/テスト結果/20261229030149_09d0856_単体テスト.log` | R7 | - | - |
| `docs/pr/460/テスト結果/20261229032949_013f0e3_lint.log` | R7 | - | - |
| `docs/pr/460/テスト結果/20261229033814_013f0e3_単体テスト.log` | R7 | - | - |
| `docs/pr/460/テスト結果/20261229040325_8afa931_結合テスト.log` | R7 | - | - |
| `docs/pr/460/実装の確認/results.txt` | R7 | - | - |
| `docs/pr/460/実装の確認/verify.diff` | R7 | - | - |
| `docs/pr/460/要件.mark.md` | R7 | - | - |
| `docs/pr/files.yml` | R7 | - | - |
| `haas_server/src/haas_server/main.py` | R7 | `tests/integration/haas_server/test_health.py`・`tests/integration/haas_server/test_shutdown.py`・`tests/integration/haas_server/test_transcribe.py` | - |
| `tests/integration/haas_server/helpers.py` | R7 | `tests/integration/haas_server/test_health.py`・`tests/integration/haas_server/test_shutdown.py`・`tests/integration/haas_server/test_transcribe.py` | - |
| `tests/unit/haas_server/test_main.py` | R7 | - | - |

<!-- /table -->

### 結合

| ファイル | メソッド | 変更種別 | 結果 | 補足 |
| --- | --- | --- | --- | --- |
| [tests/integration/haas_server/test_health.py](https://github.com/shuhei1101/voice-paste/blob/develop/tests/integration/haas_server/test_health.py) | 全実行 | 実行のみ | ✓ | 2 件 pass<br>`テスト結果/20261229040325_8afa931_結合テスト.log` |
| [tests/integration/haas_server/test_shutdown.py](https://github.com/shuhei1101/voice-paste/blob/develop/tests/integration/haas_server/test_shutdown.py) | 全実行 | 実行のみ | ✓ | 3 件 pass。同上のログ |
| [tests/integration/haas_server/test_transcribe.py](https://github.com/shuhei1101/voice-paste/blob/develop/tests/integration/haas_server/test_transcribe.py) | 全実行 | 実行のみ | ✓ | 22 件 pass。同上のログ |

lint のログ（013f0e3）の後に、`docs/pr/460/` の外の変更は無い。
