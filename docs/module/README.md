# module

クラス / 関数 / 関数型 インデックス（単体テストの元）

## 目次

<!-- table: {"kind": "data"} -->

| ページ | 概要 |
| --- | --- |
| [常駐アプリ / 補正 / service.py](./MOD-11.py.yaml) | 用語集の CSV を読み書きし、補正に使用する用語集の誤変換を正しい表記へ置き換える。決まった入力に決まった出力を返却し、特性テストの基準になる。 |
| [常駐アプリ / 補正 / types.py](./MOD-159.py.yaml) | 用語集を Claude Code から参照・編集するときに渡す型と上限の定数を受け持ち、ツールの返却する項目か上限を変えるときに参照する。 |
| [常駐アプリ / 補正 / schemas.py](./MOD-160.py.yaml) | check_glossary_changes の引数 changes の入力の型を受け持ち、変更の種類か項目を変えるときに参照する。 |
| [常駐アプリ / 補正 / query.py](./MOD-161.py.yaml) | 用語集の一覧と、変換の検索を受け持ち、Claude Code へ返却する用語集の参照の内容を変えるときに参照する。 |
| [常駐アプリ / 補正 / editing.py](./MOD-162.py.yaml) | 用語集の変更の検査・影響の確認・書き込みと、設定画面との排他・確認の控えを受け持ち、Claude Code からの書き込みの決まりを変えるときに参照する。 |
| [常駐アプリ / 補正 / markdown.py](./MOD-163.py.yaml) | 用語集のツールの結果の Markdown を受け持ち、Claude Code へ返却する文の並びを変えるときに参照する。 |
| [常駐アプリ / 補正 / tools.py](./MOD-164.py.yaml) | 用語集の 4 つの MCP のツールの登録を受け持ち、ツールの引数か返却の方法を変えるときに参照する。 |
| [常駐アプリ / 履歴 / service.py](./MOD-9.py.yaml) | 確定した録音と起こした文字を `%LOCALAPPDATA%\voice-paste\history\`（Linux は `~/.local/share/voice-paste/history/`）に残し、保持期間を過ぎたものを削除する。文字起こしの成否より先に録音を残す。 |
| [常駐アプリ / 出力先 / service.py](./MOD-64.py.yaml) | 常駐アプリ / 出力先 / service.py |
| [常駐アプリ / 出力先 / service.py](./MOD-59.py.yaml) | 常駐アプリ / 出力先 / service.py |
| [常駐アプリ / 出力先 / service.py](./MOD-63.py.yaml) | 常駐アプリ / 出力先 / service.py |
| [常駐アプリ / 出力先 / settings.py](./MOD-57.py.yaml) | 常駐アプリ / 出力先 / settings.py |
| [常駐アプリ / 出力先 / service.py](./MOD-65.py.yaml) | 常駐アプリ / 出力先 / service.py |
| [常駐アプリ / 出力先 / service.py](./MOD-61.py.yaml) | 常駐アプリ / 出力先 / service.py |
| [常駐アプリ / 出力先 / settings.py](./MOD-55.py.yaml) | 常駐アプリ / 出力先 / settings.py |
| [常駐アプリ / 出力先 / service.py](./MOD-62.py.yaml) | 常駐アプリ / 出力先 / service.py |
| [常駐アプリ / 出力先 / settings.py](./MOD-56.py.yaml) | 常駐アプリ / 出力先 / settings.py |
| [常駐アプリ / 出力先 / registry.py](./MOD-58.py.yaml) | 常駐アプリ / 出力先 / registry.py |
| [常駐アプリ / 出力先 / service.py](./MOD-60.py.yaml) | 常駐アプリ / 出力先 / service.py |
| [常駐アプリ / 出力先 / types.py](./MOD-54.py.yaml) | 常駐アプリ / 出力先 / types.py |
| [常駐アプリ / 録音 / client.py](./MOD-92.py.yaml) | 常駐アプリ / 録音 / client.py |
| [常駐アプリ / 録音 / segmenter.py](./MOD-91.py.yaml) | 常駐アプリ / 録音 / segmenter.py |
| [常駐アプリ / 録音 / service.py](./MOD-90.py.yaml) | 常駐アプリ / 録音 / service.py |
| [常駐アプリ / 録音 / types.py](./MOD-93.py.yaml) | 常駐アプリ / 録音 / types.py |
| [常駐アプリ / 録音セッション / route.py](./MOD-25.py.yaml) | 常駐アプリ / 録音セッション / route.py |
| [常駐アプリ / 録音セッション / schemas.py](./MOD-23.py.yaml) | 常駐アプリ / 録音セッション / schemas.py |
| [常駐アプリ / 録音セッション / service.py](./MOD-24.py.yaml) | 常駐アプリ / 録音セッション / service.py |
| [常駐アプリ / 録音セッション / types.py](./MOD-22.py.yaml) | 常駐アプリ / 録音セッション / types.py |
| [常駐アプリ / 文字起こし / service.py](./MOD-83.py.yaml) | 常駐アプリ / 文字起こし / service.py |
| [常駐アプリ / 文字起こし / types.py](./MOD-82.py.yaml) | 常駐アプリ / 文字起こし / types.py |
| [常駐アプリ / 文字起こし / splitter.py](./MOD-121.py.yaml) | 常駐アプリ / 文字起こし / splitter.py |
| [常駐アプリ / ブラウザの文字起こし / route.py](./MOD-29.py.yaml) | 常駐アプリ / ブラウザの文字起こし / route.py |
| [常駐アプリ / ブラウザの文字起こし / schemas.py](./MOD-27.py.yaml) | 常駐アプリ / ブラウザの文字起こし / schemas.py |
| [常駐アプリ / ブラウザの文字起こし / service.py](./MOD-28.py.yaml) | 常駐アプリ / ブラウザの文字起こし / service.py |
| [常駐アプリ / ブラウザの文字起こし / types.py](./MOD-26.py.yaml) | 常駐アプリ / ブラウザの文字起こし / types.py |
| [Haas の文字起こしのサーバー / サーバー / app.py](./MOD-99.py.yaml) | Haas の文字起こしのサーバー / サーバー / app.py |
| [Haas の文字起こしのサーバー / サーバー / audio.py](./MOD-100.py.yaml) | Haas の文字起こしのサーバー / サーバー / audio.py |
| [Haas の文字起こしのサーバー / サーバー / main.py](./MOD-101.py.yaml) | Haas の文字起こしのサーバー / サーバー / main.py |
| [常駐アプリ / 外部連携 / probe.py](./MOD-79.py.yaml) | 常駐アプリ / 外部連携 / probe.py |
| [常駐アプリ / 外部連携 / opener.py](./MOD-73.py.yaml) | 常駐アプリ / 外部連携 / opener.py |
| [常駐アプリ / 外部連携 / opener_linux.py](./MOD-74.py.yaml) | 常駐アプリ / 外部連携 / opener_linux.py |
| [常駐アプリ / 外部連携 / client.py](./MOD-78.py.yaml) | 常駐アプリ / 外部連携 / client.py |
| [常駐アプリ / 外部連携 / types.py](./MOD-66.py.yaml) | 常駐アプリ / 外部連携 / types.py |
| [常駐アプリ / 外部連携 / active_window_linux.py](./MOD-81.py.yaml) | 常駐アプリ / 外部連携 / active_window_linux.py |
| [常駐アプリ / 外部連携 / active_window_wayland.py](./MOD-77.py.yaml) | 常駐アプリ / 外部連携 / active_window_wayland.py |
| [常駐アプリ / 外部連携 / sender.py](./MOD-72.py.yaml) | 常駐アプリ / 外部連携 / sender.py |
| [常駐アプリ / 外部連携 / sender_linux.py](./MOD-80.py.yaml) | 常駐アプリ / 外部連携 / sender_linux.py |
| [常駐アプリ / 外部連携 / sender_wayland.py](./MOD-70.py.yaml) | 常駐アプリ / 外部連携 / sender_wayland.py |
| [常駐アプリ / 外部連携 / credentials.py](./MOD-76.py.yaml) | 常駐アプリ / 外部連携 / credentials.py |
| [常駐アプリ / 外部連携 / transcriber.py](./MOD-69.py.yaml) | 常駐アプリ / 外部連携 / transcriber.py |
| [常駐アプリ / 外部連携 / server.py](./MOD-96.py.yaml) | 常駐アプリ / 外部連携 / server.py |
| [常駐アプリ / 外部連携 / transcriber.py](./MOD-97.py.yaml) | 常駐アプリ / 外部連携 / transcriber.py |
| [常駐アプリ / 外部連携 / adapter.py](./MOD-68.py.yaml) | 常駐アプリ / 外部連携 / adapter.py |
| [常駐アプリ / 外部連携 / adapter.py](./MOD-71.py.yaml) | 常駐アプリ / 外部連携 / adapter.py |
| [常駐アプリ / 外部連携 / noop.py](./MOD-75.py.yaml) | 常駐アプリ / 外部連携 / noop.py |
| [常駐アプリ / 外部連携 / display/adapter.py](./MOD-102.py.yaml) | 常駐アプリ / 外部連携 / display/adapter.py |
| [常駐アプリ / 外部連携 / display/adapter_linux.py](./MOD-103.py.yaml) | 常駐アプリ / 外部連携 / display/adapter_linux.py |
| [常駐アプリ / 外部連携 / client.py](./MOD-67.py.yaml) | 常駐アプリ / 外部連携 / client.py |
| [常駐アプリ / 外部連携 / diarization/client.py](./MOD-119.py.yaml) | 常駐アプリ / 外部連携 / diarization/client.py |
| [常駐アプリ / 外部連携 / focus_audio.py](./MOD-158.py.yaml) | 常駐アプリ / 外部連携 / focus_audio.py |
| [常駐アプリ / 外部連携 / audio/decode.py](./MOD-120.py.yaml) | 常駐アプリ / 外部連携 / audio/decode.py |
| [話者分離ワーカー / ワーカー / protocol.py](./MOD-117.py.yaml) | 話者分離ワーカー / ワーカー / protocol.py |
| [話者分離ワーカー / ワーカー / worker.py](./MOD-118.py.yaml) | 話者分離ワーカー / ワーカー / worker.py |
| [文字起こしワーカー / ワーカー / protocol.py](./MOD-94.py.yaml) | 文字起こしワーカー / ワーカー / protocol.py |
| [文字起こしワーカー / ワーカー / worker.py](./MOD-95.py.yaml) | 文字起こしワーカー / ワーカー / worker.py |
| [常駐アプリ / 起動と配線 / main.py](./MOD-84.py.yaml) | 常駐アプリ / 起動と配線 / main.py |
| [常駐アプリ / ホットキーと画面 / hotkey.py](./MOD-33.py.yaml) | 常駐アプリ / ホットキーと画面 / hotkey.py |
| [常駐アプリ / ホットキーと画面 / hotkey_gnome.py](./MOD-42.py.yaml) | 常駐アプリ / ホットキーと画面 / hotkey_gnome.py |
| [常駐アプリ / 起動と配線 / process.py](./MOD-89.py.yaml) | 常駐アプリ / 起動と配線 / process.py |
| [常駐アプリ / ホットキーと画面 / send_hotkey.py](./MOD-47.py.yaml) | 常駐アプリ / ホットキーと画面 / send_hotkey.py |
| [常駐アプリ / 起動と配線 / settings_store.py](./MOD-86.py.yaml) | 常駐アプリ / 起動と配線 / settings_store.py |
| [常駐アプリ / 起動と配線 / single_instance.py](./MOD-87.py.yaml) | 常駐アプリ / 起動と配線 / single_instance.py |
| [常駐アプリ / 起動と配線 / single_instance_linux.py](./MOD-88.py.yaml) | 常駐アプリ / 起動と配線 / single_instance_linux.py |
| [常駐アプリ / 起動と配線 / timer.py](./MOD-85.py.yaml) | 常駐アプリ / 起動と配線 / timer.py |
| [常駐アプリ / APIサーバー / app.py](./MOD-19.py.yaml) | 常駐アプリ / APIサーバー / app.py |
| [常駐アプリ / APIサーバー / body_limit.py](./MOD-17.py.yaml) | 常駐アプリ / APIサーバー / body_limit.py |
| [常駐アプリ / APIサーバー / error_handlers.py](./MOD-20.py.yaml) | 常駐アプリ / APIサーバー / error_handlers.py |
| [常駐アプリ / APIサーバー / mcp_server.py](./MOD-165.py.yaml) | 用語集のツールを持つ MCP サーバーの組み立てを受け持ち、MCP サーバーの名前・ツールの集約・接続の提供範囲を変えるときに参照する。 |
| [常駐アプリ / APIサーバー / middleware.py](./MOD-15.py.yaml) | 常駐アプリ / APIサーバー / middleware.py |
| [常駐アプリ / APIサーバー / runner.py](./MOD-16.py.yaml) | 常駐アプリ / APIサーバー / runner.py |
| [常駐アプリ / APIサーバー / token.py](./MOD-18.py.yaml) | 常駐アプリ / APIサーバー / token.py |
| [常駐アプリ / APIサーバー / web_page.py](./MOD-21.py.yaml) | 常駐アプリ / APIサーバー / web_page.py |
| [常駐アプリ / 共通 / constants.py](./MOD-49.py.yaml) | 常駐アプリ / 共通 / constants.py |
| [常駐アプリ / 共通 / errors.py](./MOD-52.py.yaml) | 常駐アプリ / 共通 / errors.py |
| [常駐アプリ / 共通 / logger.py](./MOD-53.py.yaml) | 常駐アプリ / 共通 / logger.py |
| [常駐アプリ / 共通 / os_kind.py](./MOD-51.py.yaml) | 常駐アプリ / 共通 / os_kind.py |
| [常駐アプリ / 共通 / settings.py](./MOD-50.py.yaml) | 常駐アプリ / 共通 / settings.py |
| [常駐アプリ / 共通 / types.py](./MOD-48.py.yaml) | 常駐アプリ / 共通 / types.py |
| [常駐アプリ / YAML の文書 / yaml_document.py](./MOD-2.py.yaml) | コメントを保った YAML の読み書き（ruamel.yaml）と、キーの追加・削除でのコメントの付け替え・レイヤーの重ね合わせを持つ。設定の読み書き（共通 の shared/settings.py）が使用する。 |
| [常駐アプリ / ホットキーと画面 / bridge.py](./MOD-32.py.yaml) | 常駐アプリ / ホットキーと画面 / bridge.py |
| [常駐アプリ / ホットキーと画面 / controller.py](./MOD-30.py.yaml) | 常駐アプリ / ホットキーと画面 / controller.py |
| [常駐アプリ / ホットキーと画面 / indicator_style.py](./MOD-40.py.yaml) | 常駐アプリ / ホットキーと画面 / indicator_style.py |
| [常駐アプリ / ホットキーと画面 / placement.py](./MOD-43.py.yaml) | 常駐アプリ / ホットキーと画面 / placement.py |
| [常駐アプリ / ホットキーと画面 / style.py](./MOD-44.py.yaml) | 常駐アプリ / ホットキーと画面 / style.py |
| [常駐アプリ / ホットキーと画面 / tray.py](./MOD-31.py.yaml) | 常駐アプリ / ホットキーと画面 / tray.py |
| [常駐アプリ / ホットキーと画面 / busy_dialog.py](./MOD-45.py.yaml) | 常駐アプリ / ホットキーと画面 / busy_dialog.py |
| [常駐アプリ / ホットキーと画面 / recording_window.py](./MOD-34.py.yaml) | 常駐アプリ / ホットキーと画面 / recording_window.py |
| [常駐アプリ / ホットキーと画面 / settings_edge_phrases.py](./MOD-41.py.yaml) | 常駐アプリ / ホットキーと画面 / settings_edge_phrases.py |
| [常駐アプリ / ホットキーと画面 / settings_fields.py](./MOD-46.py.yaml) | 常駐アプリ / ホットキーと画面 / settings_fields.py |
| [常駐アプリ / ホットキーと画面 / settings_shortcuts.py](./MOD-104.py.yaml) | 常駐アプリ / ホットキーと画面 / settings_shortcuts.py |
| [常駐アプリ / ホットキーと画面 / settings_glossaries.py](./MOD-38.py.yaml) | 常駐アプリ / ホットキーと画面 / settings_glossaries.py |
| [常駐アプリ / ホットキーと画面 / settings_hints.py](./MOD-39.py.yaml) | 常駐アプリ / ホットキーと画面 / settings_hints.py |
| [常駐アプリ / ホットキーと画面 / settings_presets.py](./MOD-37.py.yaml) | 常駐アプリ / ホットキーと画面 / settings_presets.py |
| [常駐アプリ / ホットキーと画面 / settings_window.py](./MOD-36.py.yaml) | 常駐アプリ / ホットキーと画面 / settings_window.py |
| [常駐アプリ / ホットキーと画面 / transcribing_indicator.py](./MOD-35.py.yaml) | 常駐アプリ / ホットキーと画面 / transcribing_indicator.py |
| [常駐アプリ / APIサーバー](./MOD-1.yaml) | FastAPI の app を組み立て、127.0.0.1 での待ち受け・Host・Origin・トークンの守りと、例外の HTTP への変換を持つ。uvicorn を専用のスレッドで動かす。 |
| [常駐アプリ / 録音セッション](./MOD-3.yaml) | 録音から出力までの 1 回分の流れ（録音セッション）の状態と、入口をまたいで同時に 1 つだけ動かす排他を持つ。録音・文字起こし・補正・出力先・履歴は関数型越しに受け取り、API の route もここに配置する。API の連続録音では、区切った区間を区切った順に起こして返却し、最後に終わりを返却する。 |
| [常駐アプリ / ブラウザの文字起こし](./MOD-4.yaml) | 外の端末のブラウザから受けた音声のジョブを追加し、1 件ずつ起こして補正し、状態と結果を返却する feature（`features/web_transcription/`）。 |
| [常駐アプリ / ホットキーと画面](./MOD-5.yaml) | グローバルのホットキーの受付（runtime/hotkey）と、PySide6 の画面とトレイ（ui）の入口としての境界。画面の構成・見た目・部品は [#21 画面・トレイ・ホットキーを新しい構成で作り直す](https://github.com/shuhei1101/voice-paste/issues/21) のデザインの工程で起こす。 |
| [常駐アプリ / 共通](./MOD-6.yaml) | どの層からも使用する設定のモデル・ログ・例外・配置先のパスと、feature の間を渡る型を持つ。ほかの層に依存しない。 |
| [常駐アプリ / 出力先](./MOD-7.yaml) | 起こした文字の届け方を出力先ごと・カスタムプリセットの種類ごとのサブフォルダに分け、一覧への登録で追加できる構造にする。出力先どうしは import しない。 |
| [常駐アプリ / 外部連携](./MOD-8.yaml) | 文字起こしワーカーと話者分離ワーカーの子プロセス・音声の復号・OpenAI API の文字起こし・システム音量・画面の消灯の抑止・キーボードとクリップボード・ブラウザ添付の画面を開くブラウザ・HTTP の POST・話し声の判定（Silero VAD）を包むアダプタ。feature の関数型を満たし、外の例外をアプリの例外に変える。 |
| [常駐アプリ / 文字起こし](./MOD-10.yaml) | 設定で選んだエンジンで録音を文字に起こす。エンジンは関数型で受け取り、エンジンごとの設定を引き渡す。 |
| [常駐アプリ / 起動と配線](./MOD-12.yaml) | 常駐サービスの入口。単一インスタンスを確認し、各 feature と外部連携を関数で配線し（composition root）、API・ホットキー・トレイを作成して画面のイベントループを回す。 |
| [常駐アプリ / 録音](./MOD-13.yaml) | マイクで録音し、録音中はシステム音量を下げて戻す。入口を問わず同じ録音を使用し、画面には触れない。連続録音では録音を止めずに無音で区切り、区間を区切った順に引き渡す。 |
| [文字起こしワーカー / ワーカー](./MOD-14.yaml) | 常駐サービスの子プロセスとして faster-whisper のモデルを持ち、標準入出力の JSON Lines で受けた録音を文字に起こす。CUDA のクラッシュから常駐サービスを守るためにプロセスを分ける。 |
| [話者分離ワーカー / ワーカー](./MOD-116.yaml) | 常駐サービスの子プロセスとして transformers で話者分離のモデルを持ち、標準入出力の JSON Lines で受けた音声を話者ごとの時間の範囲に分ける。torch を常駐サービスに読み込まず、使用されない間はプロセスごと止めて GPU のメモリを空けるためにプロセスを分ける。 |
| [Haas の文字起こしのサーバー / サーバー](./MOD-98.yaml) | WSL の中で Haas-ja-v1.5 のモデルを持ち、常駐アプリから HTTP で受けた音声を文字に起こす。依存が重く Linux でしか動かないため、voice_paste のパッケージとは別の Python の環境で動かす。 |
| [Claude Code のプラグイン / auth-headers.sh](./MOD-166.sh.yaml) | 常駐アプリの起動ごとのトークンを Authorization のヘッダーとして出力するスクリプトを受け持ち、トークンのファイルの探し方を変えるときに参照する。 |

<!-- /table -->
