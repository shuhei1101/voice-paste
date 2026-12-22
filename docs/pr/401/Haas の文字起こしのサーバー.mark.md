# Haas の文字起こしのサーバー

## 現状

| 分類 | ページ / ファイル | 概要 | 補足 |
| --- | --- | --- | --- |
| 設定 | [haas_server/uv.lock](https://github.com/shuhei1101/voice-paste/blob/develop/haas_server/uv.lock) | サーバーの依存の lock | 更新対象。`av` は 18.1.0 |
| 設定 | [haas_server/pyproject.toml](https://github.com/shuhei1101/voice-paste/blob/develop/haas_server/pyproject.toml) | `av>=11,<19` の宣言 | 変更なし |
| 実装 | [haas_server/src/haas_server/audio.py](https://github.com/shuhei1101/voice-paste/blob/develop/haas_server/src/haas_server/audio.py) | 受けた音声と登録音声を 16 kHz モノラルの配列に復号する | 変更なし |

## 変更方針

| 対象 | 方針 | 補足 |
| --- | --- | --- |
| `haas_server/uv.lock` | `haas_server/` で `uv lock --upgrade-package av` を実行し、`uv.lock` と同じバージョンにする。差分が `av` の箇所のみであることを確認する | haas-asr・torch などの固定は変えない |
| 端末の環境 | WSL にあるサーバー環境は常駐アプリの起動で更新されないため、反映作業で `uv sync --frozen` を実行する | [反映作業](./反映作業/index.yaml) |

## テスト結果

未実行。テスト結果は [常駐アプリの計画書](./常駐アプリ.mark.md#テスト結果) にまとめて記載する。
