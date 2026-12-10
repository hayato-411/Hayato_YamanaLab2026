import { useContext, useEffect, useState } from 'react'
import { UserSettings } from '../pages/_app'
import styles from '../styles/Question.module.css'
export default function Cursor() {
    const { userSettings } = useContext(UserSettings)
    const [position, setPosition] = useState<{left: number; top: number}>(null)
    // ペンの消しゴム側(W3C Pointer Events仕様: button===5、buttonsのビット32)で触れている間は、
    // 選択中のツールに関わらずカーソルも消しゴム表示にする(drawing.tsの描画・記録側と同じ判定)。
    const [physicalEraser, setPhysicalEraser] = useState(false)
    useEffect(() => {
        const move = (event: PointerEvent) => {
            setPhysicalEraser(event.button === 5 || (event.buttons & 32) !== 0)
            const target = event.target
            if (!(target instanceof HTMLCanvasElement)) { setPosition(null); return }
            const rect = target.getBoundingClientRect()
            setPosition(event.clientX >= rect.left && event.clientX <= rect.right && event.clientY >= rect.top && event.clientY <= rect.bottom ? {left: event.clientX, top: event.clientY} : null)
        }
        const leave = () => setPosition(null)
        document.addEventListener('pointermove', move)
        document.addEventListener('pointerout', leave)
        return () => { document.removeEventListener('pointermove', move); document.removeEventListener('pointerout', leave) }
    }, [])
    if (!position || !(physicalEraser || userSettings.active_tool === 'eraser')) return null
    return <div className={styles.cursor} style={{...position, width: userSettings.eraser_width / 2, height: userSettings.eraser_width / 2}} data-tool-name="eraser" />
}
