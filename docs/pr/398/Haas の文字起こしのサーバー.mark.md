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
音声は、2 人の会話の合成音声（38 発話・218 秒。[#376](https://github.com/shuhei1101/voice-paste/issues/376) の PoC で作成）と、フィラーと言い直しを含む文の合成音声（約 20 文を新規作成）を使用する。
時刻つきの文字起こし（NeMo の `model.transcribe(timestamps=True)`）は `mode`・`speaker` を受け取らないため、haas-asr の `use_mode`・`use_speaker` で囲んで適用する。

| # | 検証 | 成功条件 |
| --- | --- | --- |
| 1 | 更新した haas-asr で v1.5 を読み込んで起こす | 全件を起こせる。GPU のメモリが 5 GB 以下（RTX 5070 の 12 GB のうち、ほかのアプリが約 6 GB を使用する状態で収まる値）。`wsl.exe` の起動から最初の応答までが、モデルの取得を除いて 60 秒（起動の待ち時間）以内。約 4 GB（非機能要件『Haasの動作環境』）を超えて 5 GB 以下の場合は成立とし、非機能要件の値を見直す |
| 2 | 同じ環境で v1.0 と v1.5 を順に読み込み、会話の音声を起こす | どちらも全件を起こせる。句読点を除いた CER が、v1.5 で v1.0 より 1 ポイント以上悪化しない。句読点の一致は記録のみ |
| 3 | Vocabulary つきの文字起こしと時刻つきの文字起こしを、v1.5 で交互に呼ぶ | 失敗しない。常駐アプリの補正を適用した文の始まりが、全ての文で正解の発話の始まりから 1.0 秒以内（[#385](https://github.com/shuhei1101/voice-paste/pull/385) と同じ基準） |
| 4 | フィラーを含む音声を `intended` で起こし、Vocabulary・時刻と組み合わせる | 台本のフィラーの 8 割以上が除かれ、フィラー以外の文字の CER が `verbatim` より 2 ポイント以上悪化しない。時刻側の文字でもフィラーが除かれ、3 と同じ基準を満たす。直後の `verbatim` の結果が、直前の `verbatim` と一致する |
| 5 | 話者 A の発話に話者 B の発話を 5 dB 小さく重ね、A の別の発話（約 10 秒）を登録音声にしたフォーカスモードで起こす。Vocabulary・時刻とも組み合わせる | A の台本に対する CER が、指定なしの半分以下になる。時刻側の文字でも同じ。指定なしの CER が A のみの音声より 5 ポイント以上高くならない場合は、B の音量を 5 dB ずつ上げて測り直す。A のみの音声では、指定なしとの CER の差が 1 ポイント以内。3 と同じ基準を満たす。直後の指定なしの結果が、直前の指定なしと一致する |

5 が不成立ならフォーカスモードの採否、4 が不成立なら表記の切り替えの採否を見直す。
1〜3 が不成立なら既定モデルを v1.5 にできないため、要件を見直す。

## テスト結果

（テスト作成・実装で記入する）
