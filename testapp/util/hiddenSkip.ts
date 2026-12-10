import { useEffect, useRef } from 'react'

// 連続して「skip」と入力すると起動する隠しコマンド。動作確認用に、制限時間や
// アンケートの回答状況に関わらず次の画面へ進められるようにする。
const SECRET = 'skip'
// 最後のキー入力からこの時間(ms)以上経つと、それまでの入力はリセットする。
const RESET_MS = 1500

export function useHiddenSkipCommand(onTrigger: () => void) {
    const bufferRef = useRef('')
    const lastKeyTimeRef = useRef(0)
    const onTriggerRef = useRef(onTrigger)
    onTriggerRef.current = onTrigger

    useEffect(() => {
        const handler = (e: KeyboardEvent) => {
            const now = Date.now()
            if (now - lastKeyTimeRef.current > RESET_MS) bufferRef.current = ''
            lastKeyTimeRef.current = now
            if (e.key.length !== 1) return // Shiftなど文字以外のキーは無視する
            bufferRef.current = (bufferRef.current + e.key.toLowerCase()).slice(-SECRET.length)
            if (bufferRef.current === SECRET) {
                bufferRef.current = ''
                onTriggerRef.current()
            }
        }
        document.addEventListener('keydown', handler)
        return () => document.removeEventListener('keydown', handler)
    }, [])
}
