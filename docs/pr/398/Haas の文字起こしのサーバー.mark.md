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
| haas-asr | `rev` を v1.5 の推論コードを追加した [376be1f](https://github.com/third-intelligence/Haas-ASR/commit/376be1f86660af3e084a96d11d693c23f6227b74) 以降に上げ、`uv.lock` を更新する | PoC で確認した [e8764a8](https://github.com/third-intelligence/Haas-ASR/commit/e8764a8b01a3db66b1260eb43b424c3a3536828a) に固定する |
| 既定モデル | `DEFAULT_MODEL_NAME` を `third-intelligence/Haas-ja-v1.5` にする | 起動の引数でモデルを指定する仕組みは変えない |
| 表記 | POST /transcriptions に表記の項目を追加し、`transcribe` の `mode` に指定する。項目が無い要求は `verbatim` で起こす | `verbatim` は `mode` を指定せずに起こし、v1.0 でも動くようにする |
| フォーカスモード | POST /transcriptions に登録音声の項目を追加し、声の特徴量を求めて `transcribe` の `speaker` に指定する。項目が無い要求はフォーカスモードを使用しない | 最後に受けた登録音声の特徴量を 1 件だけ持って使い回す。復号できない音声と 0.5〜60 秒の範囲外は 400 |
| 文の始まりの時刻 | 時刻を求める 2 回目の文字起こしも、1 回目と同じ表記・同じ話者で起こす | NeMo の `transcribe` を haas-asr の `use_mode`・`use_speaker` で囲む。条件が違うと 2 つの文字の対応が崩れ、文の始まりがずれる |
| `alpha` が 0 の要求 | Vocabulary を作らずに起こす | 要求の範囲（0.0〜10.0）は変えない |
| 新機能を持たないモデル | `intended` と登録音声を使用せずに起こして 200 を返却し、警告をログに残す | 機能を持つかは、モデルの `modes`・`has_speaker_condition` で読み込みの後に 1 回だけ確認する。v1.0 のモデルにはどちらの属性も無いため、属性が無い場合は機能を持たないものとして扱う |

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

## PoC 結果

結論は **成立**。
ただし、文の始まりは常駐アプリの補正の修正が必要（検証 3）。補正の修正を[常駐アプリの計画書](./常駐アプリ.mark.md)の変更方針に追加する。

<!-- table: {"kind": "data"} -->

| 検証構成 | 成功条件 | 結果 | PoC PR | 補足 |
| --- | --- | --- | --- | --- |
| 1. v1.5 の文字起こし | 全件を起こせる | ✅ 全件 | [#399](https://github.com/shuhei1101/voice-paste/pull/399) | 今のサーバーのコードも、モデルの引数を v1.5 にするのみで動いた |
| 1. GPU のメモリ | 5 GB 以下 | ✅ 4793 MiB | [#399](https://github.com/shuhei1101/voice-paste/pull/399) | `nvidia-smi` の増分のピーク（5 GB = 5120 MiB で判定）。同じ計り方の v1.0 は 4710 MiB のため、非機能要件の「約 4 GB」は見直す。[スクリプト](./poc/measure_server.sh)と[出力](./poc/measure_server.log) |
| 1. 起動 | 60 秒以内 | ✅ 18.3 秒 | [#399](https://github.com/shuhei1101/voice-paste/pull/399) | サーバーのプロセスの起動から `/health` の応答まで（`wsl.exe` の起動から計った 1 回は 20.5 秒）。モデルは取得済み |
| 2. v1.0 との比較（会話 218 秒） | v1.0 の CER + 1 ポイント以内 | ✅ 1.86% | [#399](https://github.com/shuhei1101/voice-paste/pull/399) | v1.0 は 2.15%。句読点の数は正解 81・v1.5 77・v1.0 78 |
| 3. Vocabulary つきと時刻つきを交互に呼ぶ | 失敗しない | ✅ | [#399](https://github.com/shuhei1101/voice-paste/pull/399) | `compute_timestamps` を戻す今の方法のまま動く |
| 3. 文の始まり（今の補正） | 全ての文で 1.0 秒以内 | ❌ 34/38（最大 1.79 秒） | [#399](https://github.com/shuhei1101/voice-paste/pull/399) | v1.0 は 38/38。補正の前は v1.5 も 38/38（最大 0.40 秒） |
| 3. 文の始まり（補正の修正案） | 同上 | ✅ 38/38（最大 0.09 秒） | [#399](https://github.com/shuhei1101/voice-paste/pull/399) | v1.0 でも 38/38（最大 0.56 秒） |
| 4. `intended` のフィラー | 8 割以上が除かれる | ✅ 19/21 | [#399](https://github.com/shuhei1101/voice-paste/pull/399) | 時刻側の文字も同じ。`verbatim` は 21/21 が残る |
| 4. `intended` のフィラー以外の文字 | `verbatim` の CER + 2 ポイント以内 | ✅ 0.72% | [#399](https://github.com/shuhei1101/voice-paste/pull/399) | `verbatim` と同じ値。言い直し（「火曜日、いや、水曜日」など）は 2 件とも除かれなかった |
| 4. `intended` の文の始まり（補正の修正案） | 全ての文で 1.0 秒以内 | ✅ 20/20（最大 0.90 秒） | [#399](https://github.com/shuhei1101/voice-paste/pull/399) | 今の補正では 14/20 |
| 5. フォーカスモード（B が 5 dB 小さい） | 指定なしの CER の半分以下 | ✅ 1.63% | [#399](https://github.com/shuhei1101/voice-paste/pull/399) | 指定なしは 72.56%。B が同じ音量で 2.03%、B が 5 dB 大きくて 2.64% |
| 5. フォーカスモード（A のみ） | 指定なしの CER との差が 1 ポイント以内 | ✅ 差なし（1.63%） | [#399](https://github.com/shuhei1101/voice-paste/pull/399) | - |
| 5. フォーカスモードの文の始まり（補正の修正案） | 全ての文で 1.0 秒以内 | ✅ 全ての文（最大 0.10 秒） | [#399](https://github.com/shuhei1101/voice-paste/pull/399) | A のみの音声は、今の補正では 16/18 |
| 4・5. 指定が次の呼び出しに残らない | 直後の指定なしの結果が一致する | ✅ 5 件とも一致 | [#399](https://github.com/shuhei1101/voice-paste/pull/399) | `intended` 1 件・フォーカスモード 4 件 |
| v1.0 への指定 | 記録のみ | `ValueError` | [#399](https://github.com/shuhei1101/voice-paste/pull/399) | `mode` と `embed_speaker` の両方 |
| 初回の時間 | 記録のみ | 24.7 秒・6.9 秒 | [#399](https://github.com/shuhei1101/voice-paste/pull/399) | 計算のキャッシュが無い状態での 218 秒の音声の文字起こしと、声の特徴量の初回の計算。キャッシュがある状態の文字起こしは約 3 秒 |
| 費用 | OpenAI API の実行を記録する | 📝 約 4 円 | [#399](https://github.com/shuhei1101/voice-paste/pull/399) | 見積もりは約 5 円。音声の合成 20 回 |

<!-- /table -->

v1.5 が返却する文字の時刻は、実際の話し始めより平均 0.26 秒遅い（v1.0 は平均 0.13 秒早い）。
「はい。」「分かりました。」のような短い冒頭では、時刻が話し声の末尾 0.5 秒の中か直後の無音に入り、今の補正が次の話し声へ合わせてしまう。

合成音声の小さい標本のため、公表値の精度は再現していない。

### ほかのエンジンへの影響

直前の話し声を優先する最初の修正案は、前の発話が短い話し声で終わる音声でローカルの Whisper を悪化させた。
条件を足した改良案は、どの音声・エンジンでも今の補正を下回らず、Haas-ja-v1.5 のずれを修正できるため、改良案を採用する。

- 最初の修正案: 直前 0.5 秒以内に始まった話し声へ合わせる
- 改良案: 最初の修正案に、0.1 秒以内の途切れを 1 つの話し声として扱うことと、前の行が始まりにした話し声を対象から除くことを足す

成功条件は、[#385](https://github.com/shuhei1101/voice-paste/pull/385) と同じ 1.0 秒以内に入る行の数が、全てのエンジンで今の補正を下回らないこと。

<!-- table: {"kind": "data"} -->

| 音声 | エンジン | 今の補正 | 最初の修正案 | 改良案 |
| --- | --- | --- | --- | --- |
| 会話 218 秒 | ローカルの Whisper | 38/38（最大 0.13 秒） | 38/38（最大 0.55 秒） | ✅ 38/38（最大 0.09 秒） |
| 会話 218 秒 | OpenAI `whisper-1` | 35/38 | 35/38 | ✅ 35/38 |
| 会話 218 秒 | Haas-ja-v1.0 | 38/38 | 38/38 | ✅ 38/38 |
| 会話 218 秒 | Haas-ja-v1.5 | 34/38 | 38/38 | ✅ 38/38 |
| 会話を 3 回つないだ 656 秒 | ローカルの Whisper | 113/114 | 113/114 | ✅ 113/114 |
| 発話が短い「はい。」で終わる 215 秒 | ローカルの Whisper | 22/26 | ❌ 11/26 | ✅ 22/26 |
| 発話が短い「はい。」で終わる 215 秒 | OpenAI `whisper-1` | 18/20 | 18/20 | ✅ 19/20 |
| 発話が短い「はい。」で終わる 215 秒 | Haas-ja-v1.0 | 22/23 | 22/23 | ✅ 22/23 |
| 発話が短い「はい。」で終わる 215 秒 | Haas-ja-v1.5 | 21/22 | 22/22 | ✅ 22/22 |
| フィラーを含む 90 秒（逐語表記） | Haas-ja-v1.5 | 17/20 | 20/20 | ✅ 20/20 |
| フィラーを含む 90 秒（意図表記） | Haas-ja-v1.5 | 14/20 | 19/20 | ✅ 19/20 |

<!-- /table -->

- 分母は、発話の先頭から始まる行の数。エンジンが行を分ける位置で変わる
- 意図表記の 1 件は、除かれずに残った「うん、」の始まりへ合わせた行で、正解をフィラーの後の話し声にしたため外れに数えた
- 今の補正でも残る外れは、エンジンの時刻そのもののずれで、この変更の対象にしない
- `whisper-1` は、アプリの既定の経路では使用しない（`gpt-transcribe` は時刻を返却しない）。656 秒の音声は、文字の突き合わせが崩れて比べられないため表から除いた
- フィラーの音声は合成し直したもので、上の表の検証 4 とは別の音声
- 前の発話の最後の短い話し声が、前の行の途中に含まれる場合は、改良案でもその話し声へ合わせることがある（測定した音声では、今の補正より悪化した行は無い）

[スクリプト](./poc/line_start_engines.py)と[結果](./poc/line_start_engines_result.json)。費用は約 21 円（`whisper-1` と音声の合成）。

最小再現コードの要点（[run_haas.py](https://github.com/shuhei1101/voice-paste/blob/0cc723e90d71d12014974f5322c1e2d844a525bc/poc/haas_v15/run_haas.py)・[score.py](https://github.com/shuhei1101/voice-paste/blob/0cc723e90d71d12014974f5322c1e2d844a525bc/poc/haas_v15/score.py)）:

```python
voice = haas_asr.embed_speaker(model, enrollment)  # 登録音声 0.5〜60 秒・16 kHz
texts = haas_asr.transcribe(
    model, chunks, batch_size=64, vocabulary=vocabulary, guard=True, mode="intended", speaker=voice
)
# 時刻つきの呼び出しは mode・speaker を受け取らないため、同じ条件を with で適用する
with use_mode(model, "intended"), use_speaker(model, voice):
    hypotheses = model.transcribe(chunks, batch_size=64, verbose=False, timestamps=True)

# 補正の改良案: joined は 0.1 秒以内の途切れをつないだ話し声、previous は前の行の合わせた後の始まり
recent = next((begin for begin, _ in reversed(joined) if 0 <= start - begin <= 0.5), None)
use_recent = recent is not None and recent > previous
```

## テスト結果

サーバーの単体テスト（`tests/unit/haas_server/`）と結合テスト（`tests/integration/haas_server/`）は、常駐アプリと同じ層で実行するため、結果・実行範囲・ログは[常駐アプリの計画書](./常駐アプリ.mark.md)の `## テスト結果` に記載した。
実モデルでの確認は、同じ計画書の `## 実装` に記載した。
