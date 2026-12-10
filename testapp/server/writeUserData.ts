import type { NextApiRequest, NextApiResponse } from 'next'
import { promises as fs } from 'fs'
import path from 'path'
import { randomUUID } from 'crypto'
import { isValidSubjectId } from '../util/subjectId'
import { updateQuestionnaireWorkbook, refreshDistributionCharts, refreshTableCharts } from './questionnaireWorkbookCore'

// data/とは別の場所に置く、全被験者のアンケート回答をまとめた1つのExcelファイル(Q1〜Q10の10シート)。
function questionnaireWorkbookPath(): string {
    return process.env.YAMANA_QUESTIONNAIRE_WORKBOOK || path.join(process.cwd(), '..', 'questionnaire_summary.xlsx')
}

export function writeUserData(kind: 'stroke' | 'questionnaire') {
    return async (req: NextApiRequest, res: NextApiResponse) => {
        if (req.method !== 'POST') {
            res.setHeader('Allow', 'POST')
            return res.status(405).json({ message: 'POSTを使用してください。' })
        }
        const { userNumber, qNumber, data } = req.body || {}
        if (!isValidSubjectId(userNumber) ||
            !Number.isInteger(qNumber) || qNumber < 0 || qNumber > 10 || !Array.isArray(data)) {
            return res.status(400).json({ message: '被験者ID・問題番号・保存データを確認してください。' })
        }
        // 既定の保存先はプロジェクト直下の data/(backend/main.pyのDATA_DIR/WEB_DATA_DIRと揃えてある)。
        const root = process.env.YAMANA_WEB_DATA_DIR || path.join(process.cwd(), '..', 'data')
        const folder = path.join(root, userNumber, kind)
        const file = path.join(folder, `Q${qNumber}.json`)
        const temporary = file + '.' + randomUUID() + '.tmp'
        try {
            await fs.mkdir(folder, { recursive: true })
            await fs.writeFile(temporary, JSON.stringify(data), 'utf8')
            await fs.rename(temporary, file)
            // アンケートは、data/とは別の1つのExcelファイルにも、問題ごとのシートへ被験者の行として
            // まとめておく(研究者がすぐ見比べられるように。JSON保存の成否には影響させないため、
            // 失敗してもエラーにはしない)。
            if (kind === 'questionnaire') {
                try {
                    const workbookPath = questionnaireWorkbookPath()
                    await updateQuestionnaireWorkbook(workbookPath, qNumber, userNumber, data)
                    await refreshDistributionCharts(workbookPath)
                    await refreshTableCharts(workbookPath)
                } catch (workbookError) {
                    console.error('Questionnaire workbook update failed:', workbookError)
                }
            }
            return res.status(200).json({ status: 'saved' })
        } catch (error) {
            await fs.unlink(temporary).catch(() => {})
            console.error('Data save failed:', error)
            return res.status(500).json({ message: 'データを保存できませんでした。フォルダの書き込み権限を確認してください。' })
        }
    }
}
