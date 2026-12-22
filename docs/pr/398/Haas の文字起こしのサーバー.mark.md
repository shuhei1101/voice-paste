# Haas の文字起こしのサーバー

## 現状

| 分類 | ページ / ファイル | 概要 | 補足 |
| --- | --- | --- | --- |
| ドキュメント | [音声を文字に起こす](https://docs.shuhdev.com/voice-input/docs/interface/IF-12.py.yaml?rev=feat%2Ftranscription%2Fhaas-ja-v1-5) | POST /transcriptions の入出力とフロー | 更新対象 |
| ドキュメント | [準備できたかを返す](https://docs.shuhdev.com/voice-input/docs/interface/IF-13.py.yaml?rev=feat%2Ftranscription%2Fhaas-ja-v1-5) | GET /health。モデルの名前を返却する | 更新対象（既定モデルの名前） |
| ドキュメント | [サーバー](https://docs.shuhdev.com/voice-input/docs/module/MOD-98.yaml?rev=feat%2Ftranscription%2Fhaas-ja-v1-5)・[app.py](https://docs.shuhdev.com/voice-input/docs/module/MOD-99.py.yaml?rev=feat%2Ftranscription%2Fhaas-ja-v1-5)・[main.py](https://docs.shuhdev.com/voice-input/docs/module/MOD-101.py.yaml?rev=feat%2Ftranscription%2Fhaas-ja-v1-5) | サーバーのモジュール構成 | 更新対象 |
| ドキュメント | [sentences.py](https://docs.shuhdev.com/voice-input/docs/module/MOD-123.py.yaml?rev=feat%2Ftranscription%2Fhaas-ja-v1-5) | 文の区切りと始まりの時刻 | 参照のみ。Vocabulary 無しで起こした文字と照合する |
| ドキュメント | [haas_asr](https://docs.shuhdev.com/voice-input/docs/library/LIB-30.yaml?rev=feat%2Ftranscription%2Fhaas-ja-v1-5) | 使用する関数と確認の記録 | 更新対象 |
| 実装 | [haas_server/pyproject.toml](https://github.com/shuhei1101/voice-paste/blob/develop/haas_server/pyproject.toml) | 依存。haas-asr を `acc614f`（0.1.0）に固定 | 更新対象。`uv.lock` も更新する |
| 実装 | [haas_server/src/haas_server/main.py](https://github.com/shuhei1101/voice-paste/blob/develop/haas_server/src/haas_server/main.py) | 既定モデルと、haas_asr の呼び出し | 更新対象 |
| 実装 | [haas_server/src/haas_server/app.py](https://github.com/shuhei1101/voice-paste/blob/develop/haas_server/src/haas_server/app.py) | 要求の項目の検証と、起こす流れ | 更新対象 |

haas-asr の `acc614f` と `e8764a8`（2026-12-21 の先頭。1.5.0）の差分から確認したこと:

| 項目 | 内容 |
| --- | --- |
| 依存 | nemo-toolkit 2.7.3・flash-linear-attention 0.5.2・torch 2.14.0・triton 3.8.0 は、サーバーの `uv.lock` と同じバージョン |
| 表記 | `transcribe(..., mode=)` で呼び出しごとに指定する。モデルの `modes` に無い値と、v1.0 への指定は `ValueError` |
| フォーカスモード | `embed_speaker(model, audio)` で登録音声（0.5〜60 秒）から声の特徴量を求め、`transcribe(..., speaker=)` に指定する。v1.0 への指定は `ValueError` |
| Vocabulary | `alpha` が 0 以下だと `ValueError`。カタカナの読みは単語の境界でのみ一致する |

## 変更方針

| 対象 | 方針 | 補足 |
| --- | --- | --- |
| haas-asr | `rev` を v1.5 の推論コードを追加した [376be1f](https://github.com/third-intelligence/Haas-ASR/commit/376be1f86660af3e084a96d11d693c23f6227b74) 以降に上げ、`uv.lock` を更新する | 採用する commit は PoC で確認したものに固定する |
| 既定モデル | `DEFAULT_MODEL_NAME` を `third-intelligence/Haas-ja-v1.5` にする | 起動の引数でモデルを指定する仕組みは変えない |
| 表記 | POST /transcriptions に表記の項目を追加し、`transcribe` の `mode` に指定する。項目が無い要求は `verbatim` で起こす | `verbatim` は `mode` を指定せずに起こし、v1.0 でも動くようにする |
| フォーカスモード | POST /transcriptions に登録音声の項目を追加し、声の特徴量を求めて `transcribe` の `speaker` に指定する。項目が無い要求はフォーカスモードを使用しない | 同じ登録音声の特徴量は使い回し、要求ごとに計算しない。復号できない音声と 0.5〜60 秒の範囲外は 400 |
| 文の始まりの時刻 | 時刻を求める 2 回目の文字起こしも、1 回目と同じ表記・同じ話者で起こす | 条件が違うと 2 つの文字の対応が崩れ、文の始まりがずれる |
| `alpha` が 0 の要求 | Vocabulary を作らずに起こす | 要求の範囲（0.0〜10.0）は変えない |
| 新機能を持たないモデル | `未確定`（[要件](./要件.mark.md) の `## 要望`。決める工程: インターフェース定義設計） | - |

### PoC の成功条件

WSL の RTX 5070 で、サーバーと同じ依存の環境を別のフォルダに作って確認する。

| # | 検証 | 成功条件 |
| --- | --- | --- |
| 1 | 更新した haas-asr で v1.5 を読み込んで起こす | 全件を起こせる。GPU のメモリが非機能要件『Haasの動作環境』の約 4 GB に収まる |
| 2 | 同じ環境で v1.0 を読み込んで起こす | 全件を起こせる |
| 3 | Vocabulary つきの文字起こしと時刻つきの文字起こしを、v1.5 で交互に呼ぶ | 失敗せず、文の始まりが正解の発話の始まりから 1.0 秒以内（[#385](https://github.com/shuhei1101/voice-paste/pull/385) と同じ基準） |
| 4 | `intended` を Vocabulary・時刻と組み合わせる | フィラーを含む音声でフィラーが除かれ、3 と同じ基準を満たす。直後の `verbatim` の結果が変わらない |
| 5 | フォーカスモードを Vocabulary・時刻と組み合わせる | 2 人の声を重ねた音声で、登録した話者の CER が指定なしより下がる。1 人の声の音声では指定なしとの CER の差が 1 ポイント以内 |

5 が不成立ならフォーカスモードの採否を見直す。

## テスト結果

（テスト作成・実装で記入する）
