#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export WATCHPACK_POLLING=1000
export NEXT_TELEMETRY_DISABLED=1
export YAMANA_DEMO=0
if [[ "${1:-}" == "--demo" ]]; then export YAMANA_DEMO=1; fi
if [[ "$YAMANA_DEMO" == 1 ]]; then
  export YAMANA_DATA_DIR="${YAMANA_DATA_DIR:-$PWD/.demo-data/backend}"
  export YAMANA_WEB_DATA_DIR="${YAMANA_WEB_DATA_DIR:-$PWD/.demo-data/web}"
fi
PYTHON_EXECUTABLE="${YAMANA_PYTHON:-$PWD/.venv/bin/python}"
if [[ ! -x "$PYTHON_EXECUTABLE" ]]; then
  echo "先に README-Mac.md の初期設定を実行してください。"
  exit 1
fi
if [[ "$YAMANA_DEMO" == 0 ]]; then
  "$PYTHON_EXECUTABLE" -c 'import tobii_research' || { echo "Tobii SDKが必要です。画面のみの確認には --demo を指定してください。"; exit 1; }
fi
for port in 3000 8000; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "ポート $port が使用中です。起動済みのアプリを終了してください。"
    exit 1
  fi
done
"$PYTHON_EXECUTABLE" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 &
backend_pid=$!
frontend_pid=''
cleanup() {
  trap - EXIT INT TERM
  if [[ -n "$frontend_pid" ]]; then kill "$frontend_pid" 2>/dev/null || true; fi
  kill "$backend_pid" 2>/dev/null || true
}
trap cleanup EXIT INT TERM
cd testapp
if [[ "$YAMANA_DEMO" == 1 ]]; then
  # --demo: 画面確認・開発向けにdevモード(コード変更が即反映される)で起動する。
  node node_modules/next/dist/bin/next dev --hostname 127.0.0.1 --port 3000 &
  frontend_pid=$!
else
  # 本番実験用: hydrationが速く安定する本番ビルドで起動する
  # (devモードはボタンのクリックへの反応が遅れたり効かなくなることがあるため)。
  # .nextを残したままビルドすると、前回がdevモードだった場合や、ビルドが
  # 途中で中断された場合などに、古い出力と混ざって起動直後に
  # 「ENOENT: ... _document.js」のようなエラーになることがあるため、
  # 毎回クリーンな状態からビルドする。
  rm -rf .next
  echo "本番ビルドを作成しています…(コードを変更した場合は毎回必要です)"
  node node_modules/next/dist/bin/next build
  node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 3000 &
  frontend_pid=$!
fi
cd ..

(
  for i in $(seq 1 60); do
    curl -s -o /dev/null http://127.0.0.1:3000 && break
    sleep 1
  done
  # 本番・アンケート・終了画面など、一連の流れで1回しか訪れないページを先に
  # 一度取得しておく(devモードのオンデマンドコンパイルを先に済ませ、
  # 被験者が実際にその画面へ遷移する瞬間に待たされないようにする)。
  for path in /tutorial/1 /tutorial/2 /tutorial/3 /tutorial/4 /tutorial/5 /tutorial/6 /tutorial/6-2 /tutorial/7 /question/0 "/questionnaire?step=1"; do
    curl -s -o /dev/null "http://127.0.0.1:3000$path" || true
  done
  open http://localhost:3000 || true
) &
echo "ブラウザが開いたら、手動で全画面表示にしてください。終了は Ctrl+C。"

while kill -0 "$backend_pid" 2>/dev/null && kill -0 "$frontend_pid" 2>/dev/null; do sleep 1; done
