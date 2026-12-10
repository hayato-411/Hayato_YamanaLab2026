import type { NextApiRequest, NextApiResponse } from 'next'
import path from 'path'
import { isValidSubjectId } from '../../../util/subjectId'
import { syncSubjectFromData } from '../../../server/questionnaireWorkbookCore'

// server/writeUserData.tsのライブ更新と同じ1つのExcelファイル(questionnaire_summary.xlsx)を指す。
function questionnaireWorkbookPath(): string {
    return process.env.YAMANA_QUESTIONNAIRE_WORKBOOK || path.join(process.cwd(), '..', 'questionnaire_summary.xlsx')
}

// 被験者userNumberのQ1〜Q10のアンケート(questionnaire/Q{n}.json、無い回は読み飛ばす)を、
// 問題ごとにquestionnaireWorkbookCore.jsへ反映し直す。
// 問題ごとのライブ更新(writeUserData.ts)が何らかの理由で漏れていた場合の取りこぼし防止として、
// 全問のアンケートとモニタリング動画の保存が終わった後(tutorial/7.tsx)にまとめて呼ぶ。
export default async function handler(req: NextApiRequest, res: NextApiResponse) {
    if (req.method !== 'POST') {
        res.setHeader('Allow', 'POST')
        return res.status(405).json({ message: 'POSTを使用してください。' })
    }
    const { userNumber } = req.body || {}
    if (!isValidSubjectId(userNumber)) {
        return res.status(400).json({ message: '被験者IDを確認してください。' })
    }
    const root = process.env.YAMANA_WEB_DATA_DIR || path.join(process.cwd(), '..', 'data')
    const { synced, errors } = await syncSubjectFromData(root, questionnaireWorkbookPath(), userNumber)
    if (errors.length > 0) console.error('Questionnaire workbook sync had errors:', errors)
    return res.status(200).json({ status: 'synced', synced, errors })
}
