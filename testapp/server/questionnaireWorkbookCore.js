// アンケート回答(questionnaire/Q{n}.json)を、問題ごとに1シート(Q1〜Q10、計10シート)にまとめた
// 1つのExcelファイルに追記していく。各シートは「被験者ID + 設問ごとの回答」の表で、
// 被験者ごとに1行(無ければ追加、あれば上書き)。
// server/writeUserData.ts(ライブ更新)と scripts/build-questionnaire-workbook.js
// (既存データからの一括作成)の両方から、このコアを共通で使う。
const fs = require('fs')
const path = require('path')
const { execFile } = require('child_process')
const ExcelJS = require('exceljs')
const AsyncLock = require('async-lock')

// 点数分布(ICL/ECL/GCL/ME)のグラフシートはExcelJSでは作れないため、Python(openpyxl)の
// 別スクリプトに任せている(refreshDistributionCharts参照)。
// 重要: グラフは必ずこの.xlsx本体とは別のファイル(DISTRIBUTION_CHARTS_FILENAME)に書き出す。
// 一度でもopenpyxlでネイティブなグラフを書き込んだファイルは、ExcelJSが読み込もうとすると
// 例外("Cannot read properties of undefined (reading 'anchors')")を投げ、以降このファイルへの
// 全ての更新(アンケートのライブ保存を含む)が失敗するようになることを実際に確認している。
const PROJECT_ROOT = path.join(__dirname, '..', '..')
const CHART_PYTHON = path.join(PROJECT_ROOT, '.venv-ml', 'bin', 'python')
const CHART_SCRIPT = path.join(PROJECT_ROOT, 'main', 'app', 'add_questionnaire_score_charts.py')
const DISTRIBUTION_CHARTS_FILENAME = 'questionnaire_score_distribution.xlsx'
// 同じ理由(ExcelJSがネイティブなグラフを読めず、以降の更新が壊れる)で、全シートの表をグラフ付きで
// コピーしたもの(main/app/add_table_charts.py)も別ファイルに書き出す(refreshTableCharts参照)。
const TABLE_CHARTS_SCRIPT = path.join(PROJECT_ROOT, 'main', 'app', 'add_table_charts.py')
const TABLE_CHARTS_FILENAME = 'questionnaire_summary_charts.xlsx'

const SHEET_COUNT = 10 // Q1〜Q10。Q0は練習問題でアンケートが無いので対象外。
const ID_HEADER = '被験者ID'
const DATE_HEADER = '記録日時'
const ITEM_ROW_HEADER = '設問'
const AVERAGE_SHEET = 'LOQO 問題内平均点'
const STDDEV_SHEET = 'LOQO 問題内標準偏差'
const COUNT_ROW_HEADER = '被験者データ数'
const LOUO_MEAN_SHEET = 'LOUO 被験者内平均点'
const LOUO_STDDEV_SHEET = 'LOUO 被験者内標準偏差'
const LOUO_ZSCORE_SHEET = '被験者内z-score'
const LOUO_DIFF_SHEET = '被験者の得点-平均点'
// 過去に作っていたが廃止したシート名。残っていたら自動更新のたびに削除する(updateSummarySheets参照)。
const LEGACY_SHEET_NAMES = ['点数範囲(問題ごと)', '高低割合(問題ごと)', '高得点割合(問題ごと)', 'LOQO 問題内z-score']
const LOUO_CATEGORIES = ['ICL', 'ECL', 'GCL']
// 被験者内z-score・被験者の得点-平均点のシートは、ICL/ECL/GCLに加えてME(Mental Effort)も算出する。
const ZSCORE_CATEGORIES = [...LOUO_CATEGORIES, 'ME']
const LOUO_COUNT_HEADER = '使用した問題数'
const CATEGORY_HEADER_PATTERN = /\(([^)]+)\)$/
const DECIMAL_NUM_FMT = '0.000' // 平均点・標準偏差・z-score・得点-平均点は、小数第3位まで桁を揃えて表示する。
const lock = new AsyncLock()
const WRITE_RETRIES = 3
const WRITE_RETRY_DELAY_MS = 300

function sheetName(qNumber) {
    return `Q${qNumber}`
}

function sortedItems(items) {
    return [...items].sort((a, b) => (a.itemNumber ?? 0) - (b.itemNumber ?? 0))
}

function headerFor(items) {
    return [ID_HEADER, DATE_HEADER, ...sortedItems(items).map(item => `設問${item.itemNumber}(${item.category})`)]
}

// itemsが空、または点数(score)が数値でない設問が混ざっている場合は、ID・日時だけ入って
// 点数が空欄の行を書いてしまうことになるので、その前に弾く。
function assertCompleteItems(items) {
    if (!Array.isArray(items) || items.length === 0) {
        throw new Error('アンケート回答が空です(items.length === 0)。')
    }
    const invalid = items.find(item => typeof item.score !== 'number' || Number.isNaN(item.score))
    if (invalid) {
        throw new Error(`設問${invalid.itemNumber}の点数(score)が数値ではありません。`)
    }
}

// 記録日時は、ExcelやNumbersなど開くアプリ・ロケールによって12時制で表示されることが
// あるため、Dateオブジェクト+numFmtではなく整形済みの文字列(24時制)として保存する。
function formatRecordedAt(date) {
    const pad = (n) => String(n).padStart(2, '0')
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ` +
        `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

// 既存行の記録日時セル(文字列 "yyyy-mm-dd HH:mm:ss"、または旧バージョンで書かれたDate)を
// 並べ替え用の数値に戻す。
function parseRecordedAt(value) {
    if (value instanceof Date) return value.getTime()
    if (typeof value === 'string') {
        const t = Date.parse(value.replace(' ', 'T'))
        if (!Number.isNaN(t)) return t
    }
    return 0
}

function sleep(ms) {
    return new Promise(resolve => setTimeout(resolve, ms))
}

// 平均点・標準偏差・z-score・得点-平均点の表示桁数(小数第3位)に合わせて丸める。
function round(value) {
    return Math.round(value * 1000) / 1000
}

// 書き込みに失敗したとき、サーバーのコンソールログだけでは気づかれない恐れがあるので、
// ファイルと同じ場所にログを残す。
function appendErrorLog(filePath, message) {
    try {
        fs.appendFileSync(`${filePath}.errors.log`, `[${new Date().toISOString()}] ${message}\n`)
    } catch {
        // ログ自体の書き込み失敗は無視する(元のエラーはcaller側で既にログされている)。
    }
}

async function loadOrCreateWorkbook(filePath) {
    const workbook = new ExcelJS.Workbook()
    if (fs.existsSync(filePath)) {
        await workbook.xlsx.readFile(filePath)
    }
    for (let q = 1; q <= SHEET_COUNT; q++) {
        if (!workbook.getWorksheet(sheetName(q))) workbook.addWorksheet(sheetName(q))
    }
    return workbook
}

// Q{n}シートの本来の点数表(被験者ID・記録日時・設問の列)のヘッダー行を探す。
// 2列目が必ずDATE_HEADERになることで、上に置くカテゴリ別平均点表(2列目はカテゴリ名)と区別する。
// 見つからなければ(シートが空、または作成直後)null。
function findItemHeaderRowNumber(sheet) {
    if (!sheet) return null
    let found = null
    sheet.eachRow((row, rowNumber) => {
        if (found !== null) return
        if (row.getCell(1).value === ID_HEADER && row.getCell(2).value === DATE_HEADER) found = rowNumber
    })
    return found
}

// 設問ごとの点数(scores、itemHeaders=設問の列見出しと同じ順)から、categories(例ZSCORE_CATEGORIES)
// それぞれに属する設問の平均点を計算する。該当する設問が無いカテゴリはnull。
function categoryAveragesForRow(scores, itemHeaders, categories) {
    const columns = categoryColumnsFromHeaders(itemHeaders)
    return categories.map(category => {
        const indices = columns[category] || []
        const values = indices.map(i => scores[i]).filter(value => typeof value === 'number' && !Number.isNaN(value))
        if (values.length === 0) return null
        return round(values.reduce((a, b) => a + b, 0) / values.length)
    })
}

// Q{n}シートの中身を書き直す。シートの先頭には、被験者ごとの負荷カテゴリ(ICL/ECL/GCL/ME)別
// 平均点の小さな表を置き、1行空けてから本来の設問ごとの点数表(被験者ID・記録日時・設問の列)を
// 続ける(readSheetTable・findItemHeaderRowNumberは、2列目がDATE_HEADERの行で後者を見分ける)。
// 既存の全データ行を読み出し(更新対象の被験者の行は除く)、新しい行を加えたうえで
// 記録日時の昇順に並べ替えてから、シート全体を書き直す(ExcelJSには行の並べ替えAPIが無いため)。
function upsertRow(sheet, userNumber, items, recordedAt) {
    const header = headerFor(items)
    const itemHeaders = header.slice(2)

    const existingHeaderRow = findItemHeaderRowNumber(sheet)
    const rows = []
    if (existingHeaderRow) {
        sheet.eachRow((row, rowNumber) => {
            if (rowNumber <= existingHeaderRow) return
            if (row.getCell(1).value === userNumber) return
            rows.push({ sortKey: parseRecordedAt(row.getCell(2).value), values: row.values.slice(1) })
        })
    }
    const scores = sortedItems(items).map(item => item.score)
    rows.push({ sortKey: recordedAt.getTime(), values: [userNumber, formatRecordedAt(recordedAt), ...scores] })
    rows.sort((a, b) => a.sortKey - b.sortKey)

    // 上のカテゴリ別平均点表と下の設問ごとの点数表の間の空白行の位置は、被験者数(行数)が
    // 増えるたびに下へずれるため、spliceRowsで一括削除すると古い行の内容が一部残ってしまう
    // (被験者数が増える更新で実際に確認した)。そのため、既存の行は全セルをnullにして
    // 明示的に消してから、新しい内容を書き直す。
    const oldRowCount = sheet.rowCount
    const oldColCount = Math.max(sheet.columnCount, header.length, ZSCORE_CATEGORIES.length + 1)
    for (let r = 1; r <= oldRowCount; r++) {
        const row = sheet.getRow(r)
        for (let c = 1; c <= oldColCount; c++) row.getCell(c).value = null
        row.commit()
    }

    let currentRow = 1
    const categoryHeaderRow = sheet.getRow(currentRow)
    ;[ID_HEADER, ...ZSCORE_CATEGORIES].forEach((text, i) => {
        const cell = categoryHeaderRow.getCell(i + 1)
        cell.value = text
        cell.font = { bold: true }
    })
    categoryHeaderRow.commit()
    currentRow++

    rows.forEach(({ values }) => {
        const [subjectId, , ...rowScores] = values
        const averages = categoryAveragesForRow(rowScores, itemHeaders, ZSCORE_CATEGORIES)
        const row = sheet.getRow(currentRow)
        row.getCell(1).value = subjectId
        averages.forEach((value, i) => {
            const cell = row.getCell(2 + i)
            cell.value = value
            if (typeof value === 'number') cell.numFmt = DECIMAL_NUM_FMT
        })
        row.commit()
        currentRow++
    })
    currentRow++ // カテゴリ別平均点表と設問ごとの点数表の間を1行空ける

    header.forEach((text, i) => { sheet.getCell(currentRow, i + 1).value = text })
    currentRow++

    rows.forEach(({ values }) => {
        const row = sheet.getRow(currentRow)
        values.forEach((value, j) => { row.getCell(j + 1).value = value })
        row.commit()
        currentRow++
    })
}

// Q{n}シートの、本来の点数表(カテゴリ別平均点表より下)のヘッダー行とデータ行を読み出す。
// シートが無い・空ならnull。
function readSheetTable(sheet) {
    const headerRowNumber = findItemHeaderRowNumber(sheet)
    if (!headerRowNumber) return null
    const header = (sheet.getRow(headerRowNumber).values || []).slice(1)
    if (header.length === 0) return null
    const rows = []
    sheet.eachRow((row, rowNumber) => {
        if (rowNumber <= headerRowNumber) return
        rows.push(row.values.slice(1))
    })
    return { header, rows }
}

// 集計シート(平均点・標準偏差)を名前で取得・作成し、中身を全部書き直す。
// 行見出しは設問(先頭セル'設問')、列見出しは大問1〜10。numFmtを渡すとデータセル(数値)に適用する。
// footerRowsは、設問ごとの集計行の下に追加する行(例:大問ごとに使われている被験者データ数)。
// 件数は%ではないので、numFmtは適用せず太字にするだけにする。
// このシートはLOQO 問題内平均点・標準偏差専用で、常にワークブックの一番後ろに来るようにしたいため、
// 既存のシートがあっても再利用せず、一度削除してから最後に追加し直す。
function writeSummarySheet(workbook, name, columnHeaders, dataRows, numFmt, footerRows = []) {
    const existing = workbook.getWorksheet(name)
    if (existing) workbook.removeWorksheet(existing.id)
    const sheet = workbook.addWorksheet(name)

    const header = [ITEM_ROW_HEADER, ...columnHeaders]
    header.forEach((text, i) => { sheet.getCell(1, i + 1).value = text })
    dataRows.forEach((values, i) => {
        const row = sheet.getRow(i + 2)
        values.forEach((value, j) => {
            const cell = row.getCell(j + 1)
            cell.value = value
            if (numFmt && j > 0 && typeof value === 'number') cell.numFmt = numFmt
        })
        row.commit()
    })
    footerRows.forEach(({ label, values }, i) => {
        const row = sheet.getRow(dataRows.length + 2 + i)
        ;[label, ...values].forEach((value, j) => {
            const cell = row.getCell(j + 1)
            cell.value = value
            cell.font = { bold: true }
        })
        row.commit()
    })
}

// 行見出しが被験者IDの表(LOUO系シート)を名前で取得・作成し、中身を全部書き直す。
// footerRowsの意味・書式はwriteSummarySheetと同じ(例:カテゴリごとに使われた被験者データ数)。
// numFmtは、値の列(先頭の被験者IDと、末尾の件数列を除く)にだけ適用する
// (末尾は常に「使用した問題数」のような整数の件数のため)。
// 既存のシートがあっても再利用せず、一度削除してから追加し直す(spliceRowsでまとめて消すと、
// 被験者数が増えて行数が増える更新のときに、古い行の内容が一部残ってしまうことを確認したため)。
function writeSubjectTable(workbook, name, columnHeaders, dataRows, footerRows = [], numFmt = null) {
    const existing = workbook.getWorksheet(name)
    if (existing) workbook.removeWorksheet(existing.id)
    const sheet = workbook.addWorksheet(name)

    const header = [ID_HEADER, ...columnHeaders]
    header.forEach((text, i) => { sheet.getCell(1, i + 1).value = text })
    dataRows.forEach((values, i) => {
        const row = sheet.getRow(i + 2)
        values.forEach((value, j) => {
            const cell = row.getCell(j + 1)
            cell.value = value
            if (numFmt && j > 0 && j < values.length - 1 && typeof value === 'number') cell.numFmt = numFmt
        })
        row.commit()
    })
    footerRows.forEach(({ label, values }, i) => {
        const row = sheet.getRow(dataRows.length + 2 + i)
        ;[label, ...values].forEach((value, j) => {
            const cell = row.getCell(j + 1)
            cell.value = value
            cell.font = { bold: true }
        })
        row.commit()
    })
}

// 被験者×大問の値を、カテゴリごとにブロックを分けて1シートに書く共通処理
// (被験者内z-score・被験者の得点-平均点のいずれもこれを使う)。
// categoriesは、このシートで並べるカテゴリの一覧(ICL/ECL/GCLに加えてMEも含められる)。
// getStats(category, subjectId, qNumber)が、そのセルの計算に使う{mean, stddev}を返す
// (LOUOなら被験者ごとの統計、LOQOなら大問ごとの統計を渡す)。
// computeValue(rawValue, stats)が、実際にセルへ書く値(z-scoreや得点-平均点など)を返す。nullなら空欄にする。
// numFmtは値のセルにだけ適用する(下部の件数行には適用しない)。
// 各カテゴリブロックの下には、大問ごとに値が求まった被験者データ数の行を追加する。
// 既存のシートがあっても再利用せず、一度削除してから追加し直す(spliceRowsでまとめて消すと、
// 被験者数が増えて行数が増える更新のときに、古い行の内容が一部残ってしまうことを確認したため)。
function writeCategoryGrid(workbook, name, subjectIds, bySubject, getStats, computeValue, categories, numFmt = null) {
    const existing = workbook.getWorksheet(name)
    if (existing) workbook.removeWorksheet(existing.id)
    const sheet = workbook.addWorksheet(name)

    const problemLabels = Array.from({ length: SHEET_COUNT }, (_, i) => `大問${i + 1}`)
    let currentRow = 1
    for (const category of categories) {
        const titleCell = sheet.getCell(currentRow, 1)
        titleCell.value = category
        titleCell.font = { bold: true }
        currentRow++

        const header = [ID_HEADER, ...problemLabels]
        header.forEach((text, i) => { sheet.getCell(currentRow, i + 1).value = text })
        currentRow++

        const validCounts = problemLabels.map(() => 0)
        subjectIds.forEach(subjectId => {
            const perProblem = bySubject.get(subjectId)
            const row = sheet.getRow(currentRow)
            row.getCell(1).value = subjectId
            for (let q = 1; q <= SHEET_COUNT; q++) {
                const rawValue = perProblem.get(q)?.[category]
                const stats = getStats(category, subjectId, q)
                const value = typeof rawValue === 'number' ? computeValue(rawValue, stats) : null
                if (typeof value === 'number') validCounts[q - 1]++
                const cell = row.getCell(1 + q)
                cell.value = value
                if (numFmt && typeof value === 'number') cell.numFmt = numFmt
            }
            row.commit()
            currentRow++
        })

        const footerRow = sheet.getRow(currentRow)
        ;[COUNT_ROW_HEADER, ...validCounts].forEach((value, i) => {
            const cell = footerRow.getCell(i + 1)
            cell.value = value
            cell.font = { bold: true }
        })
        footerRow.commit()
        currentRow += 2 // カテゴリ間を1行空ける
    }
}

// computeValue関数本体。z-scoreは標準偏差が0より大きい場合のみ求まる。得点-平均点は平均さえ求まれば計算できる。
function zScoreValue(rawValue, stats) {
    if (!stats || typeof stats.stddev !== 'number' || stats.stddev <= 0) return null
    return round((rawValue - stats.mean) / stats.stddev)
}

function diffFromMeanValue(rawValue, stats) {
    if (!stats || typeof stats.mean !== 'number') return null
    return round(rawValue - stats.mean)
}

// 設問ヘッダー(例 '設問1(ICL)')から、カテゴリ名 -> そのカテゴリに属する設問の列インデックス(0始まり)
// のマップを作る。
function categoryColumnsFromHeaders(itemHeaders) {
    const map = {}
    itemHeaders.forEach((text, index) => {
        const match = CATEGORY_HEADER_PATTERN.exec(text || '')
        if (!match) return
        const category = match[1]
        if (!map[category]) map[category] = []
        map[category].push(index)
    })
    return map
}

// LOUO(Leave-One-User-Out)系の4シートを書き直す。
// 被験者ごとに、ICL/ECL/GCLそれぞれの「大問ごとのカテゴリ平均点」を集め、
// (1) その被験者自身の10問を通じた平均点、(2) 標準偏差、(3) それらを使って
// 大問ごとに標準化したz-score、(4) 標準偏差で割らない得点-平均点の差、を算出する。
// 個人内の評定基準の違い(評定の甘辛)を除去した「個人内標準化」の値で、
// 問題ごとの集計シートとは別の軸(被験者ごと)の表になる。
function updateLouoSheets(workbook, tables, itemHeaders) {
    const categoryColumns = categoryColumnsFromHeaders(itemHeaders)

    // subjectId -> (qNumber(1〜10) -> category -> その大問でのカテゴリ平均点)
    // firstRecordedAtBySubject: 被験者ごとの最も古い記録日時(行の並び順に使う)。
    const bySubject = new Map()
    const firstRecordedAtBySubject = new Map()
    tables.forEach((table, qIndex) => {
        if (!table) return
        const qNumber = qIndex + 1
        table.rows.forEach(row => {
            const subjectId = row[0]
            if (!subjectId) return
            if (!bySubject.has(subjectId)) bySubject.set(subjectId, new Map())
            const categoryScores = {}
            for (const category of ZSCORE_CATEGORIES) {
                const columns = categoryColumns[category] || []
                const values = columns
                    .map(index => row[2 + index])
                    .filter(value => typeof value === 'number' && !Number.isNaN(value))
                if (values.length > 0) categoryScores[category] = values.reduce((a, b) => a + b, 0) / values.length
            }
            bySubject.get(subjectId).set(qNumber, categoryScores)

            const recordedAt = parseRecordedAt(row[1])
            const earliest = firstRecordedAtBySubject.get(subjectId)
            if (earliest === undefined || recordedAt < earliest) firstRecordedAtBySubject.set(subjectId, recordedAt)
        })
    })

    // 被験者IDの並び順は、記録日時順(昇順。最初に記録された問題の日時を使う)にする。
    const subjectIds = Array.from(bySubject.keys())
        .sort((a, b) => firstRecordedAtBySubject.get(a) - firstRecordedAtBySubject.get(b))

    const meanRows = []
    const stddevRows = []
    // subjectId -> category -> {mean, stddev} | null。ICL/ECL/GCLに加えてME(Mental Effort)も
    // 含めて計算し、平均点・標準偏差・z-score・得点-平均点のすべてのシートに反映する。
    const subjectStats = new Map()
    subjectIds.forEach(subjectId => {
        const perProblem = bySubject.get(subjectId)
        const stats = {}
        let problemCount = 0
        for (const category of ZSCORE_CATEGORIES) {
            const values = Array.from(perProblem.values())
                .map(scores => scores[category])
                .filter(value => typeof value === 'number')
            problemCount = Math.max(problemCount, values.length)
            if (values.length === 0) {
                stats[category] = null
                continue
            }
            const mean = values.reduce((a, b) => a + b, 0) / values.length
            let stddev = null
            if (values.length >= 2) {
                const variance = values.reduce((sum, v) => sum + (v - mean) ** 2, 0) / (values.length - 1)
                stddev = Math.sqrt(variance)
            }
            stats[category] = { mean, stddev }
        }
        subjectStats.set(subjectId, stats)
        const means = ZSCORE_CATEGORIES.map(category => (stats[category] ? round(stats[category].mean) : null))
        const stddevs = ZSCORE_CATEGORIES.map(category =>
            (stats[category] && stats[category].stddev != null) ? round(stats[category].stddev) : null)
        meanRows.push([subjectId, ...means, problemCount])
        stddevRows.push([subjectId, ...stddevs, problemCount])
    })

    // カテゴリごとに、平均・標準偏差が求まった被験者データ数(表の下部に記載)。
    const meanCounts = ZSCORE_CATEGORIES.map(category => subjectIds.filter(id => subjectStats.get(id)[category] !== null).length)
    const stddevCounts = ZSCORE_CATEGORIES.map(category => subjectIds.filter(id => subjectStats.get(id)[category]?.stddev != null).length)
    writeSubjectTable(workbook, LOUO_MEAN_SHEET, [...ZSCORE_CATEGORIES, LOUO_COUNT_HEADER], meanRows,
        [{ label: COUNT_ROW_HEADER, values: [...meanCounts, subjectIds.length] }], DECIMAL_NUM_FMT)
    writeSubjectTable(workbook, LOUO_STDDEV_SHEET, [...ZSCORE_CATEGORIES, LOUO_COUNT_HEADER], stddevRows,
        [{ label: COUNT_ROW_HEADER, values: [...stddevCounts, subjectIds.length] }], DECIMAL_NUM_FMT)

    // 被験者内z-score: 被験者自身の平均・標準偏差で、大問ごとのカテゴリ平均点を標準化する。
    // 個人内の評定基準の違い(評定の甘辛)を除去した値になる。ICL/ECL/GCLに加えてMEも算出する。
    const louoStatsOf = (category, subjectId) => subjectStats.get(subjectId)[category]
    writeCategoryGrid(workbook, LOUO_ZSCORE_SHEET, subjectIds, bySubject, louoStatsOf, zScoreValue,
        ZSCORE_CATEGORIES, DECIMAL_NUM_FMT)

    // 被験者の得点-平均点: 標準偏差で割らず、被験者自身の平均点との差だけを見る値。
    // 同じ被験者の中で、その大問が平均より高かった/低かったかを点数の単位のまま表す。
    writeCategoryGrid(workbook, LOUO_DIFF_SHEET, subjectIds, bySubject, louoStatsOf, diffFromMeanValue,
        ZSCORE_CATEGORIES, DECIMAL_NUM_FMT)
}

// Q1〜Q10シートの現在の内容から、設問ごとの平均点・標準偏差を数学問題ごとに計算し、
// 2つの集計シートに書き直す(行=設問、列=大問1〜10)。それぞれの表の下には、
// 大問ごとに集計に使われた被験者データ数の行を追加する。
// また、被験者ごとのLOUO系4シート(updateLouoSheets)も合わせて更新する。
// アンケートを1件更新するたびに呼び、常に最新の状態にする。
function updateSummarySheets(workbook) {
    // 設問の列見出しはどのQ{n}シートも同じ(アンケートの設問構成は共通)なので、
    // 最初に見つかった非空のヘッダーを使う。1件も回答が無ければ集計しない。
    let itemHeaders = null
    for (let q = 1; q <= SHEET_COUNT && !itemHeaders; q++) {
        const table = readSheetTable(workbook.getWorksheet(sheetName(q)))
        if (table && table.header.length > 2) itemHeaders = table.header.slice(2)
    }
    if (!itemHeaders) return

    // 過去に作っていたが廃止したシートは、残っていたら削除する(LEGACY_SHEET_NAMES参照)。
    for (const legacyName of LEGACY_SHEET_NAMES) {
        const legacySheet = workbook.getWorksheet(legacyName)
        if (legacySheet) workbook.removeWorksheet(legacySheet.id)
    }

    const problemLabels = Array.from({ length: SHEET_COUNT }, (_, i) => `大問${i + 1}`)
    const tables = Array.from({ length: SHEET_COUNT }, (_, i) => readSheetTable(workbook.getWorksheet(sheetName(i + 1))))

    const averageRows = []
    const stddevRows = []
    itemHeaders.forEach((itemHeader, col) => {
        const averages = []
        const stddevs = []
        tables.forEach(table => {
            const values = (table ? table.rows : [])
                .map(row => row[2 + col])
                .filter(value => typeof value === 'number' && !Number.isNaN(value))
            if (values.length === 0) {
                averages.push(null)
                stddevs.push(null)
            } else {
                const mean = values.reduce((a, b) => a + b, 0) / values.length
                averages.push(round(mean))
                // 標本標準偏差(不偏分散の平方根)。データが1件だけの場合は求められないのでnull。
                if (values.length >= 2) {
                    const variance = values.reduce((sum, v) => sum + (v - mean) ** 2, 0) / (values.length - 1)
                    stddevs.push(round(Math.sqrt(variance)))
                } else {
                    stddevs.push(null)
                }
            }
        })
        averageRows.push([itemHeader, ...averages])
        stddevRows.push([itemHeader, ...stddevs])
    })

    // 大問ごとに、集計に使われた被験者データ数(その大問のQ{n}シートの行数)。
    const counts = tables.map(table => (table ? table.rows.length : 0))
    const footerRows = [{ label: COUNT_ROW_HEADER, values: counts }]

    // LOUO系シートを先に書いてから、LOQO 問題内平均点・標準偏差を書く。writeSummarySheetは
    // 常にシートを末尾に付け直すため、この順番にすることで両シートがワークブックの一番後ろに来る。
    updateLouoSheets(workbook, tables, itemHeaders)

    writeSummarySheet(workbook, AVERAGE_SHEET, problemLabels, averageRows, DECIMAL_NUM_FMT, footerRows)
    writeSummarySheet(workbook, STDDEV_SHEET, problemLabels, stddevRows, DECIMAL_NUM_FMT, footerRows)
}

// 被験者userNumberの問題qNumberの回答items(questionnaire/Q{n}.jsonの中身)を、
// filePathのExcelファイルのQ{n}シートに反映する(同じ被験者の行が既にあれば上書き)。
// recordedAtはそのデータが生成された日時(省略時は現在時刻)。シート内は記録日時の昇順に並ぶ。
// 同じファイルへの同時書き込みで壊れないよう、ファイルパスごとに直列化する。
// 一時的な書き込み失敗(クラウド同期・ウイルススキャンなどによる一瞬のロック)に備えて数回
// リトライし、それでも失敗した場合は filePath + '.errors.log' に記録して無言で消えないようにする。
async function updateQuestionnaireWorkbook(filePath, qNumber, userNumber, items, recordedAt = new Date()) {
    assertCompleteItems(items)
    await lock.acquire(filePath, async () => {
        let lastError
        for (let attempt = 1; attempt <= WRITE_RETRIES; attempt++) {
            try {
                const workbook = await loadOrCreateWorkbook(filePath)
                upsertRow(workbook.getWorksheet(sheetName(qNumber)), userNumber, items, recordedAt)
                updateSummarySheets(workbook)

                await fs.promises.mkdir(path.dirname(filePath), { recursive: true })
                const temporary = `${filePath}.${process.pid}.${Date.now()}.tmp`
                await workbook.xlsx.writeFile(temporary)
                await fs.promises.rename(temporary, filePath)
                return
            } catch (error) {
                lastError = error
                if (attempt < WRITE_RETRIES) await sleep(WRITE_RETRY_DELAY_MS * attempt)
            }
        }
        appendErrorLog(filePath, `Q${qNumber} ${userNumber}: ${lastError.message}`)
        throw lastError
    })
}

// 点数分布(ICL/ECL/GCL/ME)のグラフシートを、filePathと同じフォルダの別ファイル
// (DISTRIBUTION_CHARTS_FILENAME)に最新のデータで作り直す。ExcelJSはネイティブなExcelグラフを
// 扱えないため、ここだけPython(openpyxl)の別スクリプト(main/app/add_questionnaire_score_charts.py)
// に任せている。グラフは主要なデータではなく見た目の補助なので、失敗してもエラーにはせずログにだけ残す。
// 1件ずつ呼ぶと(一括作成時など)そのたびに集計元のファイル全体を読み直すので重い。呼び出し側で、
// 一通りの更新が終わったタイミングで1回だけ呼ぶこと。
function refreshDistributionCharts(filePath) {
    const outputPath = path.join(path.dirname(filePath), DISTRIBUTION_CHARTS_FILENAME)
    return new Promise(resolve => {
        execFile(CHART_PYTHON, [CHART_SCRIPT, filePath, outputPath], (error, stdout, stderr) => {
            if (error) appendErrorLog(filePath, `点数分布グラフの更新に失敗しました: ${stderr || error.message}`)
            resolve()
        })
    })
}

// 全シートの表を、グラフ付きでfilePathと同じフォルダの別ファイル(TABLE_CHARTS_FILENAME)に
// コピーし直す。理由・制約はrefreshDistributionChartsと同じ(main/app/add_table_charts.py参照)。
function refreshTableCharts(filePath) {
    const outputPath = path.join(path.dirname(filePath), TABLE_CHARTS_FILENAME)
    return new Promise(resolve => {
        execFile(CHART_PYTHON, [TABLE_CHARTS_SCRIPT, filePath, outputPath], (error, stdout, stderr) => {
            if (error) appendErrorLog(filePath, `表のグラフの更新に失敗しました: ${stderr || error.message}`)
            resolve()
        })
    })
}

// 被験者userNumberのQ1〜Q10のアンケート(dataDir/userNumber/questionnaire/Q{n}.json、
// 無い回は読み飛ばす)を、問題ごとにworkbookPathへ反映し直し、最後にグラフ(点数分布・各表)も最新化する。
// data/以下のファイルが(ライブ保存以外の経路、例えば手動でのデータ復元で)更新された場合に
// 追従するための共通処理。pages/api/questionnaire/sync.ts(手動/post-実験の同期)と
// scripts/watch-questionnaire-data.js(data/の監視)の両方で使う。
async function syncSubjectFromData(dataDir, workbookPath, userNumber) {
    const questionnaireDir = path.join(dataDir, userNumber, 'questionnaire')
    let synced = 0
    const errors = []
    for (let qNumber = 1; qNumber <= SHEET_COUNT; qNumber++) {
        const filePath = path.join(questionnaireDir, `Q${qNumber}.json`)
        try {
            const stat = await fs.promises.stat(filePath)
            const items = JSON.parse(await fs.promises.readFile(filePath, 'utf8'))
            await updateQuestionnaireWorkbook(workbookPath, qNumber, userNumber, items, stat.mtime)
            synced++
        } catch (error) {
            if (error.code !== 'ENOENT') errors.push(`Q${qNumber}: ${error.message}`)
        }
    }
    if (synced > 0) {
        await refreshDistributionCharts(workbookPath)
        await refreshTableCharts(workbookPath)
    }
    return { synced, errors }
}

module.exports = {
    updateQuestionnaireWorkbook, refreshDistributionCharts, refreshTableCharts, syncSubjectFromData,
    sheetName, headerFor, SHEET_COUNT,
}
