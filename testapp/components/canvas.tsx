import { useContext, useEffect, useRef } from 'react'
import { UserSettings } from '../pages/_app'
import { attachDrawing } from '../util/drawing'
import styles from '../styles/Question.module.css'

export const strokeData = []
// 筆跡以外の操作(取り消し/やり直し・ペンと消しゴムの切り替え)も、モニタリング動画に反映するため筆跡データに記録する。
// 'layout'は画面内の各領域(問題文・計算欄・解答欄など)の位置とサイズで、視線がどの領域を見ていたか
// (AOI)を後から解析するために、pages/question/[number].tsxがレイアウト確定時・変化時に記録する。
export function recordUiEvent(type: 'undo' | 'redo' | 'toolchange' | 'layout', extra: object = {}) {
    strokeData.push({ time: Date.now(), canvasId: 'ui', type, ...extra })
}
export default function Canvas({ id, size, qNumber }) {
    const ref = useRef<HTMLCanvasElement>(null)
    const { userSettings } = useContext(UserSettings)
    const settings = useRef(userSettings)
    settings.current = userSettings
    useEffect(() => attachDrawing(ref.current, id, () => settings.current, sample => strokeData.push(sample)), [id, qNumber])
    useEffect(() => {
        const canvas = ref.current
        const width = Math.max(1, Math.round(size.width))
        const height = Math.max(1, Math.round(size.height))
        if (canvas.width === width && canvas.height === height) return
        // Preserve existing writing when measured layout dimensions change.
        const copy = document.createElement('canvas')
        copy.width = canvas.width; copy.height = canvas.height
        copy.getContext('2d').drawImage(canvas, 0, 0)
        canvas.width = width; canvas.height = height
        canvas.getContext('2d').drawImage(copy, 0, 0)
    }, [size.width, size.height])
    return <div className={styles.canvas_frame} style={size}>
        <canvas id={`c-${id}`} ref={ref} aria-label={id === '0' ? '下書き欄' : '解答欄'} />
    </div>
}
