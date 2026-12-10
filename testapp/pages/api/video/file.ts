import type { NextApiRequest, NextApiResponse } from 'next'
import { createReadStream, promises as fs } from 'fs'
import path from 'path'
import { isValidSubjectId } from '../../../util/subjectId'

// 保存済みの動画を配信する。`next start`ではpublic配下に後から追加したファイルは配信されないうえ、
// Safari/QuickTimeの再生にはRangeリクエストへの対応が必要なため、専用のAPIで配信する。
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
    // 既定の保存先はプロジェクト直下の data/(video/writeData.ts・backend/main.pyのWEB_DATA_DIRと揃えてある)。
    const root = process.env.YAMANA_WEB_DATA_DIR || path.join(process.cwd(), '..', 'data')
    const file = path.join(root, userNumber, 'video', `Q${qNumber}.mp4`)
    let size: number
    try {
        const stat = await fs.stat(file)
        if (!stat.isFile()) throw new Error('not a file')
        size = stat.size
    } catch (_) {
        return res.status(404).json({ message: '動画が見つかりません。' })
    }

    res.setHeader('Content-Type', 'video/mp4')
    res.setHeader('Accept-Ranges', 'bytes')
    res.setHeader('Cache-Control', 'no-cache')

    const range = /^bytes=(\d*)-(\d*)$/.exec(String(req.headers.range || ''))
    let start = 0
    let end = size - 1
    if (range && (range[1] !== '' || range[2] !== '')) {
        if (range[1] === '') {
            start = Math.max(0, size - Number(range[2]))
        } else {
            start = Number(range[1])
            if (range[2] !== '') end = Math.min(end, Number(range[2]))
        }
        if (start > end || start >= size) {
            res.setHeader('Content-Range', `bytes */${size}`)
            return res.status(416).end()
        }
        res.status(206)
        res.setHeader('Content-Range', `bytes ${start}-${end}/${size}`)
    }
    res.setHeader('Content-Length', end - start + 1)
    if (req.method === 'HEAD') return res.end()
    createReadStream(file, { start, end }).on('error', () => res.destroy()).pipe(res)
}
