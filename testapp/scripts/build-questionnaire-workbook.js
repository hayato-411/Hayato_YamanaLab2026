// data/<被験者>/questionnaire/Q{n}.json を全員分読み込み、1つのExcelファイル
// (questionnaire_summary.xlsx、Q1〜Q10の10シート)にまとめて作り直す一回限りのスクリプト。
// server/writeUserData.ts が使うのと同じコア(questionnaireWorkbookCore.js)を使うので、
// 今後の自動保存と同じ形式になる。
//
// 実行方法(testappディレクトリから): node scripts/build-questionnaire-workbook.js
const fs = require('fs')
const path = require('path')
const { updateQuestionnaireWorkbook, refreshDistributionCharts, refreshTableCharts } = require('../server/questionnaireWorkbookCore')

const ROOT = path.join(__dirname, '..', '..')
const DATA_DIR = path.join(ROOT, 'data')
const OUTPUT = process.env.YAMANA_QUESTIONNAIRE_WORKBOOK || path.join(ROOT, 'questionnaire_summary.xlsx')

async function main() {
    fs.rmSync(OUTPUT, { force: true })
    let count = 0
    for (const userNumber of fs.readdirSync(DATA_DIR).sort()) {
        const questionnaireDir = path.join(DATA_DIR, userNumber, 'questionnaire')
        if (!fs.existsSync(questionnaireDir) || !fs.statSync(questionnaireDir).isDirectory()) continue

        const files = fs.readdirSync(questionnaireDir).filter(name => /^Q\d+\.json$/.test(name))
        files.sort((a, b) => Number(a.match(/\d+/)[0]) - Number(b.match(/\d+/)[0]))
        for (const file of files) {
            const qNumber = Number(file.match(/\d+/)[0])
            const filePath = path.join(questionnaireDir, file)
            const items = JSON.parse(fs.readFileSync(filePath, 'utf8'))
            // 記録日時は、送信時刻そのものはJSONに残っていないため、ファイルの更新日時で代用する。
            const recordedAt = fs.statSync(filePath).mtime
            await updateQuestionnaireWorkbook(OUTPUT, qNumber, userNumber, items, recordedAt)
            count++
        }
    }
    if (count > 0) {
        await refreshDistributionCharts(OUTPUT)
        await refreshTableCharts(OUTPUT)
    }
    console.log(`${count}件のアンケートを${OUTPUT}にまとめました。`)
}

main().catch(error => { console.error(error); process.exit(1) })
