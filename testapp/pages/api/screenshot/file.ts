import type { NextApiRequest, NextApiResponse } from 'next'
import { createReadStream, promises as fs } from 'fs'
import path from 'path'
import { isValidSubjectId } from '../../../util/subjectId'

// 解答終了時に保存した問題画面のスクリーンショットを配信する。
export default async function handler(req: NextApiRequest, res: NextApiResponse) {
    if (req.method !== 'GET' && req.method !== 'HEAD') {
        res.setHeader('Allow', 'GET, HEAD')
        return res.status(405).json({ message: 'GETを使用してください。' })
    }
    const userNumber = String(req.query.userNumber || '')
    const qNumber = Number(req.query.qNumber)
    if (!isValidSubjectId(userNumber) || !Number.isInteger(qNumber) || qNumber < 0 || qNumber > 10) {
        return res.status(400).json({ message: '被験者ID・問題番号を確認してください。' })
    }
    const root = process.env.YAMANA_WEB_DATA_DIR || path.join(process.cwd(), '..', 'data')
    const file = path.join(root, userNumber, 'screenshot', `Q${qNumber}.jpg`)
    try {
        const stat = await fs.stat(file)
        if (!stat.isFile()) throw new Error('not a file')
    } catch (_) {
        return res.status(404).json({ message: '問題画面の画像が見つかりません。' })
    }
    res.setHeader('Content-Type', 'image/jpeg')
    res.setHeader('Cache-Control', 'no-cache')
    if (req.method === 'HEAD') return res.end()
    createReadStream(file).on('error', () => res.destroy()).pipe(res)
}
