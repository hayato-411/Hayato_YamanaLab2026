import { useEffect, useState } from 'react'
import { useRouter } from 'next/router'
import { apiFetch } from '../util/api'
import { getLocalStorage } from '../util/localStorage'
import { getClientId } from '../util/clientId'
import { isValidSubjectId } from '../util/subjectId'

// ID入力前の画面・データ一覧では、使用中のIDとして通知しない。
const NO_HEARTBEAT_PATHS = ['/', '/tutorial/1', '/records', '/records/replay']

export default function BackendStatus() {
    const [message, setMessage] = useState('')
    const router = useRouter()
    // 使用中のIDとして、サーバーへ定期的に通知する。通知が途絶えたIDは使用中とみなされなくなる。
    useEffect(() => {
        if (NO_HEARTBEAT_PATHS.includes(router.pathname)) return
        const send = () => {
            const id = getLocalStorage('user_number')
            if (!isValidSubjectId(id)) return
            apiFetch('/backend/api/session/heartbeat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ number: id, client: getClientId() })
            }).catch(() => {})
        }
        send()
        const timer = setInterval(send, 10000)
        return () => clearInterval(timer)
    }, [router.pathname])
    useEffect(() => {
        let active = true
        const update = async () => {
            try {
                const state = await (await apiFetch('/backend/api/eyetracker')).json()
                if (active) setMessage(state.demo || !state.connected ? state.message : '')
            } catch (error) { if (active) setMessage(error.message) }
        }
        update()
        const timer = setInterval(update, 10000)
        return () => { active = false; clearInterval(timer) }
    }, [])
    return message ? <div role="status" style={{position: 'fixed', bottom: 0, left: 0, right: 0, zIndex: 10000, background: '#fff0bc', color: '#29200b', textAlign: 'center', padding: '4px', fontSize: '14px', pointerEvents: 'none'}}>{message}</div> : null
}
