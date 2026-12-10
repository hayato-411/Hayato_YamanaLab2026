import NavigationButton from '../components/navigationButton'
import { useEffect, useState } from 'react'
import { apiFetch } from '../util/api'
import { getLocalStorage } from '../util/localStorage'
import { isValidSubjectId } from '../util/subjectId'
import styles from '../styles/Index.module.css'

export default function Index() {
    const [message, setMessage] = useState('接続を確認しています…')
    const [resumeRoute, setResumeRoute] = useState<string | null>(null)
    async function refresh() {
        const response = await apiFetch('/backend/api/eyetracker')
        const state = await response.json()
        setMessage(state.message)
    }
    useEffect(() => { refresh().catch(error => setMessage(error.message)) }, [])
    // アプリ/サーバーが実験の途中で落ちて再起動された場合、前回の続きから再開できるようにする
    // (resumeTracker.tsxが記録したlast_routeと、被験者IDが両方残っていれば対象)。
    useEffect(() => {
        const lastRoute = getLocalStorage('last_route')
        if (lastRoute && isValidSubjectId(getLocalStorage('user_number'))) setResumeRoute(lastRoute)
    }, [])
    async function recording(action: 'start' | 'stop') {
        try {
            const response = await apiFetch(`/backend/api/${action}`, { method: 'POST' })
            const result = await response.json()
            setMessage(action === 'start' ? (result.demo ? '動作確認を開始しました（視線は記録しません）。' : '視線の手動計測を開始しました。終了してから実験を始めてください。') : `手動計測を終了しました（${result.count}件）。`)
        } catch (error) { setMessage(error.message) }
    }
    return <div className={styles.index}><main className={styles.main}><div className={styles.wrapper}>
        <h1>数学問題・視線記録アプリ</h1>
        <p role="status">{message}</p>
        {resumeRoute && <NavigationButton className={styles.start} to={resumeRoute}>前回の状態から再開する</NavigationButton>}
        <NavigationButton className={styles.start} to={'/tutorial/1'}>被験者IDを入力して開始</NavigationButton>
        <NavigationButton to={'/question/0'}>練習問題</NavigationButton>
        <NavigationButton to={'/records'}>保存済みデータ一覧</NavigationButton>
        <button onClick={() => recording('start')}>視線の手動計測を開始</button>
        <button onClick={() => recording('stop')}>手動計測を終了・保存</button>
        <button onClick={() => refresh().catch(error => setMessage(error.message))}>接続を再確認</button>
        <p>キャリブレーションはTobii Eye Tracker Managerで行ってください。</p>
    </div></main></div>
}
