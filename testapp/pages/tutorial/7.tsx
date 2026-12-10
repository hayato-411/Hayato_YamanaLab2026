import { useContext, useEffect, useState, useRef, FunctionComponent } from 'react'

import Nav from '../../components/nav'
import NavigationButton from '../../components/navigationButton'
import { getLocalStorage, removeLocalStorage } from '../../util/localStorage'
import { isValidSubjectId } from '../../util/subjectId'
import { getQuestionOrder } from '../../util/questionOrder'
import { ensureMonitoringVideo } from '../../util/monitoringVideo'

import styles from '../../styles/Tutorial.module.css'

export default function Tutorial({}) {
    const [screenSize, setScreenSize] = useState({width: 0, height: 0})
    const [progress, setProgress] = useState('')

    useEffect(() => {
        const updateScreenSize = () => setScreenSize({width: window.innerWidth, height: window.innerHeight})
        updateScreenSize()
        window.addEventListener('resize', updateScreenSize)
        return () => window.removeEventListener('resize', updateScreenSize)
    }, [])

    // 視線運動・筆記行動つきのモニタリング動画は、問題ごとではなく、全問・アンケートが終わった
    // この画面でまとめて生成する(1問ずつだと、問題からアンケートへ移るたびに生成を待たせてしまうため)。
    useEffect(() => {
        let cancelled = false
        async function generateAll() {
            const userNumber = getLocalStorage('user_number')
            if (!isValidSubjectId(userNumber)) return
            const order = getQuestionOrder()
            const qNumbers = order.length === 10 ? order : Array.from({ length: 10 }, (_, i) => i + 1)
            setProgress('モニタリング動画を保存しています…')
            for (let i = 0; i < qNumbers.length; i++) {
                if (cancelled) return
                const label = (ratio: number) => `モニタリング動画を保存しています…（${i + 1}/${qNumbers.length}　${Math.floor(ratio * 100)}%）`
                setProgress(label(0))
                try {
                    await ensureMonitoringVideo(userNumber, qNumbers[i], ratio => { if (!cancelled) setProgress(label(ratio)) })
                } catch (error) {
                    console.error(`モニタリング動画の保存に失敗しました(問題${qNumbers[i]}):`, error)
                }
            }
            // 全問のモニタリング動画の保存が終わったところで、アンケート結果一覧(questionnaire_summary.xlsx)
            // にこの被験者の回答を反映し直す(問題ごとのライブ更新が何らかの理由で漏れていた場合の保険)。
            if (!cancelled) {
                try {
                    await fetch('/api/questionnaire/sync', {
                        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ userNumber })
                    })
                } catch (error) {
                    console.error('アンケート結果一覧(Excel)の更新に失敗しました:', error)
                }
            }
            if (!cancelled) setProgress('')
        }
        generateAll()
        return () => { cancelled = true }
    }, [])

    return (
        <div className={styles.tutorial} style = {screenSize}>
            <div className={styles.all_wrapper}>
                <Nav pageNumber = {7}/>

                <main>
                    <p>実験は以上です。お疲れ様でした。</p>
                    <p>最後に被験者リストへの記入をお願いいたします。</p>

                    <div className={`${styles.button_wrapper_center} ${styles.row}`}>
                        <NavigationButton className={styles.orange} to={'/'} disabled={!!progress}
                            beforeNavigate={() => removeLocalStorage('last_route', 'user_number', 'question_order')}>
                            ホームに戻る
                        </NavigationButton>
                    </div>
                </main>
            </div>
        </div>
    )
}
