import type { NextApiRequest, NextApiResponse } from 'next'
import { promises as fs } from 'fs'
import path from 'path'
import { randomUUID } from 'crypto'
import { isValidSubjectId } from '../../../util/subjectId'

// 画像はJSONではなくバイナリで送られてくるため、Next標準のbodyParserは使わず生のストリームを読む。
export const config = { api: { bodyParser: false } }

function readRawBody(req: NextApiRequest): Promise<Buffer> {
    return new Promise((resolve, reject) => {
        const chunks: Buffer[] = []
        req.on('data', chunk => chunks.push(chunk))
        req.on('end', () => resolve(Buffer.concat(chunks)))
        req.on('error', reject)
    })
}

export default async function handler(req: NextApiRequest, res: NextApiResponse) {
    if (req.method !== 'POST') {
        res.setHeader('Allow', 'POST')
        return res.status(405).json({ message: 'POSTを使用してください。' })
    }
    const userNumber = String(req.query.userNumber || '')
    const qNumber = Number(req.query.qNumber)
    if (!isValidSubjectId(userNumber) || !Number.isInteger(qNumber) || qNumber < 0 || qNumber > 10) {
        return res.status(400).json({ message: '被験者ID・問題番号を確認してください。' })
    }
    // 既定の保存先はプロジェクト直下の data/(backend/main.pyのDATA_DIR/WEB_DATA_DIRと揃えてある)。
    const root = process.env.YAMANA_WEB_DATA_DIR || path.join(process.cwd(), '..', 'data')
    const folder = path.join(root, userNumber, 'screenshot')
    const file = path.join(folder, `Q${qNumber}.jpg`)
    const temporary = file + '.' + randomUUID() + '.tmp'
    try {
        const buffer = await readRawBody(req)
        if (buffer.length === 0) return res.status(400).json({ message: '画像データが空です。' })
        await fs.mkdir(folder, { recursive: true })
        await fs.writeFile(temporary, buffer)
        await fs.rename(temporary, file)
        return res.status(200).json({ status: 'saved' })
    } catch (error) {
        await fs.unlink(temporary).catch(() => {})
        console.error('Screenshot save failed:', error)
        return res.status(500).json({ message: '問題画面の画像を保存できませんでした。フォルダの書き込み権限を確認してください。' })
    }
}
