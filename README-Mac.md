# Macでの起動

## このMacですぐに画面と保存を確認する

依存ライブラリは導入済みです。ターミナルで実行してください。

```bash
cd "/Users/hayat/work/Hayato_LabData/YamanaLab_SampleData_Backup"
./start-mac.command --demo
```

http://localhost:3000 を開き、「被験者番号を入力して開始」から進みます。終了はターミナルで Ctrl+C。

動作確認モードでは視線を生成・取得しません。画面にその旨を表示し、開始終了時刻に `demo: true` を保存します。筆跡・アンケート・確認テストは保存できます。視線CSVはヘッダーのみです。

この起動コマンドでは動作確認データを `.demo-data/backend` と `.demo-data/web` に分離します。既存の研究データには上書きしません。同じモード・被験者番号・問題番号の再実行は、その組み合わせの記録を上書きします。

## 新しいMacでの初期設定（画面確認用）

Node.js/npmとPython 3を導入してから、アプリのルートで実行します。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
cd testapp
npm ci --cache ../.npm-cache
cd ..
./start-mac.command --demo
```

確認環境：Apple Silicon、Node.js 24.20.0、npm 11.19.0、Python 3.14.7。既存のNext.js 12.3.4 / React 17を維持しています。既存のWindows用 `node_modules` は流用せず `npm ci` で導入し直してください。

## Tobiiを接続して実験する

実機ではPython 3.10と対応するTobii SDKが必要です。別の仮想環境を使用すると画面確認用環境と混ざりません。

```bash
python3.10 -m venv .venv-tobii
.venv-tobii/bin/python -m pip install -r backend/requirements-tobii.txt
.venv-tobii/bin/python tobii_test.py
YAMANA_PYTHON="$PWD/.venv-tobii/bin/python" ./start-mac.command
```

Tobii Eye Tracker Managerと機器用ランタイムを導入し、キャリブレーションはEye Tracker Managerで行ってください。アプリ内でキャリブレーションを実行したことにはしません。ペンタブレットで筆圧を取得するにはWacomの対応ドライバーも必要です。

SDK 2.1.0のPyPI配布はPython 3.10向けで、Mac用wheelはmacOS 14以降向けです。公式対応情報：
- https://developer.tobiipro.com/tobiiprosdk/platform-and-language.html
- https://pypi.org/project/tobii-research/

通常モードでTobiiが見つからない場合は問題の計測を開始せずエラーを表示します。実機の視線精度、キャリブレーション、Wacom筆圧は実機で確認してください。1台・1被験者のローカル実験用です。計測中に別タブで問題を開始しないでください。計測中にページを閉じた場合はサーバーを再起動してからやり直してください。

## 保存先

通常モード：視線・筆跡・アンケート・動画・開始終了時刻・確認テストを、すべてプロジェクト直下の
`data/<被験者番号>/` にまとめて保存します(`main/app/` の特徴量抽出コードがそのまま読める場所です)。
- 筆跡：`data/<被験者番号>/stroke/Q<問題番号>.json`
- アンケート：`data/<被験者番号>/questionnaire/Q<問題番号>.json`
- 動画：`data/<被験者番号>/video/Q<問題番号>.mp4`
- 視線：`data/<被験者番号>/gaze/Q<問題番号>.csv`
- 開始終了時刻：`data/<被験者番号>/basic/Q<問題番号>.json`
- 確認テスト：`data/<被験者番号>/checktest/4-2.json`、`6-2.json`

環境変数 `YAMANA_DATA_DIR`・`YAMANA_WEB_DATA_DIR` で保存先を個別に上書きできます(動作確認モードは
これを使って `.demo-data/backend`・`.demo-data/web` に自動的に置き換えます)。

## 手動で別々に起動する場合

ターミナル1（アプリのルートから）：

```bash
.venv-tobii/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

ターミナル2：

```bash
cd testapp
WATCHPACK_POLLING=1000 npm run dev -- --hostname 127.0.0.1 --port 3000
```

ブラウザは `/backend/` を経由してPythonサーバーに接続します。`testapp/next.config.js` が接続先を定義しています。Pythonの保存先は実行ディレクトリによらず決まります。Web側は `testapp` を実行ディレクトリにしてください。

ビルドして起動する場合は、Web側で `npm run build` の後に `npm run start -- --hostname 127.0.0.1 --port 3000` を実行します。開発サーバーと同時にビルドしないでください。

## 主な修正

- Windows固定の保存パスを廃止し、保存完了後にAPI成功を返すよう変更。
- 画面・APIの接続を同一オリジンの `/backend/` に統一。
- 被験者フォルダ作成、確認テスト保存、視線状態の通知を実装。
- 未実装のキャリブレーション呼び出しを削除し、外部ソフトでの操作案内に変更。
- 練習問題の終了ボタンと保存後の遷移を修正。保存エラー時にはページに留まる。
- 古い問題 `old-8` によるビルド失敗を修正。問題番号で問題を取得するよう変更。
- KaTeXのCSS読み込み位置・既存のTypeScript型エラーを修正。
- Tobiiなしの明示的な動作確認モードと、Mac用の一括起動コマンドを追加。

## APIテスト

```bash
.venv/bin/python -m pip install -r backend/requirements-test.txt
.venv/bin/python -m unittest discover -s backend/tests -v
```

テストは一時フォルダを使用し、研究データを書き換えません。

## 確認済みの範囲

- このMacで `npm run build` 成功（全23ページ生成）。既存のreact-tex/KaTeXには非致命的な警告が残ります。
- API自動テスト4件成功。計測開始・終了、保存・読み戻し、確認テスト、未接続時の拒否を確認。
- ブラウザで被験者番号登録 → 練習問題で描画 → 終了・保存 → アンケートで読み戻し → 回答保存を確認。
- 視線状態通知のイベントがWeb側の中継を通して即時に受信できることを確認。
- 動作テストは一時保存先で行い、既存の研究データは使用・上書きしていません。
- Tobii・Wacomの実機での視線・筆圧取得は未検証です。
- 分析スクリプトの旧JSON形式への変換は今回の修正には含まれません。
