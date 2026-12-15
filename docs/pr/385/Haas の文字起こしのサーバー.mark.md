# Haas の文字起こしのサーバー

## 現状

| 分類 | ページ / ファイル | 概要 | 補足 |
| --- | --- | --- | --- |
| ドキュメント | [IF-12 音声を文字に起こす](https://github.com/shuhei1101/voice-paste/blob/55923b0/docs/interface/IF-12.py.yaml) | `POST /transcriptions` | 応答は `text` だけ |
| ドキュメント | [MOD-99 サーバー / app.py](https://github.com/shuhei1101/voice-paste/blob/55923b0/docs/module/MOD-99.py.yaml) | 文字起こしの API | `{"text": ...}` を返却する |
| 実装 | [haas_server/src/haas_server/app.py](https://github.com/shuhei1101/voice-paste/blob/55923b0/haas_server/src/haas_server/app.py) | 文字起こしの API | `chunk_sec` で区切って変換し、文字だけを返却する |

## 変更方針

| 対象 | 方針 | 補足 |
| --- | --- | --- |
| 応答 | `text` を残して、文ごとの文字と始まりの時刻（秒）を追加する | `transcribe`・`transcribe_longform` は文字だけを返却し、Vocabulary を当てた復号は時刻を作れない（`compute_timestamps` を有効にすると NeMo の `_compute_offsets_tdt` が `TypeError` を送出する）。そのため、`text` は今と同じく `split_at_quiet_points` の区切りを `haas_asr.transcribe`（Vocabulary・`guard`）で起こして `separator` でつなぎ、時刻は同じ区切りを Vocabulary 無しの NeMo の `transcribe(..., timestamps=True)` で起こした文字の時刻から求める。文の最初の文字を Vocabulary 無しの文字へ `difflib` で対応付け、その文字の時刻に区切りの始まりを加算する。`timestamps=True` は復号の設定に残るため、呼んだ後に `compute_timestamps` を偽へ戻す。実測は [haas_vocabulary_timestamps.py](./poc/haas_vocabulary_timestamps.py)・[結果](./poc/haas_vocabulary_timestamps_result.json) |

## 実測（Vocabulary・guard と時刻の両立）

PoC #386 の音声（`audio1`・`long`）と、`audio1` の先頭 25 秒を、本番と同じ `alpha` 2.0・`guard` 有効・`batch_size` 64 で測った。
Vocabulary は文字を書き換える語（入口・二番目・四つ）を含む 9 語。

| 音声 | 長さ | 区切り | Vocabulary で変わった区切り | 文をつないだ文字と今の文字の一致 | 正解の発話の始まりと 1.0 秒以内 | 最大の差 | 今の呼び出し | 時刻の追加の呼び出し |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 先頭 25 秒（`transcribe`） | 25.0 秒 | 1 | 1 | 一致 | 4 / 4 | 0.50 秒 | 3.22 秒（初回の読み込みを含む） | 0.13 秒 |
| audio1（`transcribe_longform`） | 223.0 秒 | 8 | 1 | 一致 | 38 / 38 | 0.50 秒 | 0.33 秒 | 0.32 秒 |
| long（`transcribe_longform`） | 670.1 秒 | 23 | 3 | 一致 | 113 / 114 | 1.03 秒 | 0.81 秒 | 0.56 秒 |

1.0 秒を超えた 1 件は、常駐アプリが行の始まりを話し声の始まりへ合わせる前の値。

## テスト結果

### 単体

| ファイル | メソッド | 変更種別 | 結果 | 補足 |
| --- | --- | --- | --- | --- |
| `tests/unit/haas_server/test_app.py` | 全実行 | 変更 | ✅ | 11 テスト pass |
| `tests/unit/haas_server/test_main.py` | 全実行 | 変更 | ✅ | 8 テスト pass |
| `tests/unit/haas_server/test_sentences.py` | 全実行 | 新規 | ✅ | 5 テスト pass |
| `tests/unit/` | 全実行 | 実行のみ | ✅ | ランナー（run 49548732008）で 1084 passed・57 skipped<br>[テスト結果/20261215222710_269aa5c_単体テスト.log](テスト結果/20261215222710_269aa5c_単体テスト.log) |

### 結合テストの実行範囲

[常駐アプリ.mark.md](常駐アプリ.mark.md) の `### 結合テストの実行範囲` の表にまとめた。

### 結合

| ファイル | 結果 | 補足 |
| --- | --- | --- |
| `tests/integration/haas_server/test_health.py` | ✅ | 2 テスト pass |
| `tests/integration/haas_server/test_shutdown.py` | ✅ | 3 テスト pass |
| `tests/integration/haas_server/test_transcribe.py` | ✅ | 15 テスト pass |
| ランナー（run 49546683322） | ✅ | 72 passed<br>[テスト結果/20261215220651_9e81e71_結合テスト.log](テスト結果/20261215220651_9e81e71_結合テスト.log) |
