# voice-paste

話した声を文字に起こし、用語集で補正して、入力中のアプリやほかのシステムへ届ける音声入力の常駐アプリ。

[使い方](./docs/guide/index.yaml) ・ [導入](./docs/guide/導入/guide-setup-windows.yaml) ・ [変更履歴](./docs/guide/変更履歴.md)

![録音中の状態・経過時間・波形と、出力先のボタンが並ぶ録音の画面](./docs/images/record-window.png)

## 主な機能

- [録音して貼り付ける](./docs/guide/録音/guide-record-paste.yaml): ホットキーを押して話すと、起こした文字を入力中のアプリへ貼り付ける
- [カスタムプリセットを追加する](./docs/guide/録音/guide-record-preset.yaml): Web サービスの画面か HTTP のエンドポイントへ、起こした文字を届ける
- [用語集を編集する](./docs/guide/文字の補正/guide-correction-glossary.yaml): 固有名詞の誤変換を登録し、次の録音から正しい表記に置き換える
- [文字起こしのエンジンを選ぶ](./docs/guide/常駐アプリ/guide-app-settings.yaml): ローカルの Whisper・OpenAI API・Haas を、必要なものと料金で比べて選ぶ
- [外の端末で録音する](./docs/guide/外の端末/guide-remote-record.yaml): スマホやほかの PC のブラウザで録音し、起こした文字をコピーする
- [ほかのシステムと連携する](./docs/guide/ほかのシステムとの連携/guide-integration-record.yaml): API で録音を操作し、起こした文字を受け取る

## 仕組み

```mermaid
flowchart LR
  user([利用者])

  subgraph remote[外の端末]
    browser[ブラウザ]
  end

  subgraph pc[利用者の PC]
    app[voice-paste<br>常駐アプリ]
    glossary[(用語集)]
    target[入力中のアプリ]
    system[ほかのシステム]
  end

  engine[文字起こしのエンジン<br>Whisper・OpenAI API・Haas]
  admin([エンジンの提供者])

  user -->|ホットキーを押して話す| app
  user -->|録音する| browser
  browser -->|音声を送信する| app
  system -->|録音を操作する| app
  app -->|音声を送信する| engine
  app -->|補正に使用する| glossary
  app -->|貼り付ける| target
  app -->|起こした文字を送信する| system
  engine ---|モデルを公開する| admin
```

## 導入

```powershell
git clone https://github.com/shuhei1101/voice-paste.git
cd voice-paste
.\voice-paste.bat
```

uv が必要です。
前提と確認方法を含む詳しい手順は [Windows に voice-paste を導入する](./docs/guide/導入/guide-setup-windows.yaml) と [Linux に voice-paste を導入する](./docs/guide/導入/guide-setup-linux.yaml) を参照してください。

## ドキュメント

| タブ | 内容 |
| --- | --- |
| [使い方](./docs/guide/index.yaml) | 機能ごとの手順書 |
| [設計書](./docs/architecture/ARCH-1.yaml) | アーキテクチャ図・シナリオ・インターフェース定義などの設計書 |
| [リファレンス](./docs/config/CFG-1.yaml) | 設定・API・MCP の設計書 |

## ライセンス

[MIT](./LICENSE)
