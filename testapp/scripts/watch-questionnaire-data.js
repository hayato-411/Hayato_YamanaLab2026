// data/<被験者>/questionnaire/Q{n}.json の変更を監視し、変更されるたびに
// questionnaire_summary.xlsxへ自動的に反映し直す。
//
// アプリの通常のライブ保存(server/writeUserData.ts、アンケート画面から送信したとき)は
// 既にExcelへの反映も行うが、これはそれとは別に「data/以下のファイルがどんな経路で
// 変わっても追従する」ための監視プロセス。手動でのデータ復元・別マシンからのコピーなど、
// アプリを経由しない更新にも対応するために用意した。
//
// 実行方法(testappディレクトリから、動かしている間ずっとバックグラウンドで起動しておく):
//     node scripts/watch-questionnaire-data.js
// (Ctrl+Cで終了)
const fs = require('fs')
const path = require('path')
const { syncSubjectFromData } = require('../server/questionnaireWorkbookCore')

const ROOT = path.join(__dirname, '..', '..')
const DATA_DIR = process.env.YAMANA_WEB_DATA_DIR || path.join(ROOT, 'data')
const WORKBOOK_PATH = process.env.YAMANA_QUESTIONNAIRE_WORKBOOK || path.join(ROOT, 'questionnaire_summary.xlsx')
const DEBOUNCE_MS = 1000 // 短時間に複数回書き換わっても、落ち着いてから1回だけ反映する

// <被験者ID>/questionnaire/Q{n}.json というパスだけを対象にする。
const QUESTIONNAIRE_PATH_PATTERN = /^([^/\\]+)[/\\]questionnaire[/\\]Q\d+\.json$/

const pendingTimers = new Map() // userNumber -> setTimeout handle

function scheduleSync(userNumber) {
    const existing = pendingTimers.get(userNumber)
    if (existing) clearTimeout(existing)
    pendingTimers.set(userNumber, setTimeout(async () => {
        pendingTimers.delete(userNumber)
        try {
            const { synced, errors } = await syncSubjectFromData(DATA_DIR, WORKBOOK_PATH, userNumber)
            console.log(`[watch-questionnaire-data] ${userNumber}: ${synced}件反映しました。` +
                (errors.length ? ` (エラー: ${errors.join(', ')})` : ''))
        } catch (error) {
            console.error(`[watch-questionnaire-data] ${userNumber}の反映に失敗しました:`, error)
        }
    }, DEBOUNCE_MS))
}

function main() {
    if (!fs.existsSync(DATA_DIR)) {
        console.error(`監視対象のフォルダがありません: ${DATA_DIR}`)
        process.exit(1)
    }
    console.log(`questionnaire_summary.xlsx の自動更新を開始します。`)
    console.log(`監視対象: ${DATA_DIR}`)
    console.log(`反映先  : ${WORKBOOK_PATH}`)
    fs.watch(DATA_DIR, { recursive: true }, (eventType, filename) => {
        if (!filename) return
        const match = QUESTIONNAIRE_PATH_PATTERN.exec(filename.replace(/\\/g, '/'))
        if (!match) return
        scheduleSync(match[1])
    })
}

main()
