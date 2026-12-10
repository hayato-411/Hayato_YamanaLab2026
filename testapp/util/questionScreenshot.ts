import html2canvas from 'html2canvas'
import { apiFetch } from './api'

export function questionScreenshotUrl(userNumber: string, qNumber: string | number): string {
    return `/api/screenshot/file?userNumber=${encodeURIComponent(userNumber)}&qNumber=${qNumber}`
}

export async function questionScreenshotExists(userNumber: string, qNumber: string | number): Promise<boolean> {
    try {
        const response = await fetch(questionScreenshotUrl(userNumber, qNumber), { method: 'HEAD' })
        return response.ok
    } catch (_) {
        return false
    }
}

// 解答終了時点の問題画面(ヘッダー・問題文・計算欄・方眼・筆跡を含む)をそのまま撮影してサーバーに保存する。
// 「制限時間終了」のダイアログ等、問題画面そのものではない重なり要素は撮影から除く。
// 撮影・保存の失敗は、呼び出し側で握りつぶして良い(アンケート画面側は保存できていなければ
// 従来どおりの再現表示にフォールバックするため、解答の進行を妨げてはならない)。
export async function captureQuestionScreenshot(main: HTMLElement, userNumber: string, qNumber: number): Promise<void> {
    const canvas = await html2canvas(main, {
        backgroundColor: '#faf9f3',
        scale: 1,
        logging: false,
        ignoreElements: element => {
            const el = element as HTMLElement
            return el.getAttribute?.('data-screenshot-ignore') === 'true'
        }
    })
    const blob: Blob | null = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.92))
    if (!blob) throw new Error('問題画面の撮影に失敗しました。')
    const response = await apiFetch(`/api/screenshot/writeData?userNumber=${encodeURIComponent(userNumber)}&qNumber=${qNumber}`, {
        method: 'POST',
        headers: { 'Content-Type': 'image/jpeg' },
        body: blob
    })
    if (!response.ok) {
        const body = await response.json().catch(() => ({}))
        throw new Error(body.message || '問題画面の保存に失敗しました。')
    }
}
