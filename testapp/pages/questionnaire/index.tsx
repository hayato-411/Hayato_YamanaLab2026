import QuestionImage from '../../components/questionImage'
import { useEffect, useRef, useState } from 'react'
import { apiFetch } from '../../util/api'
import { getLocalStorage } from '../../util/localStorage'
import { getQuestionOrder } from '../../util/questionOrder'
import { completeAnswers, surveyItems, scaleLegend, scaleOptionLabels, SCALE_MIN, SCALE_MAX } from '../../util/cognitiveLoad'
import { isValidSubjectId } from '../../util/subjectId'
import { useHiddenSkipCommand } from '../../util/hiddenSkip'
import QuestionScreenCanvas from '../../components/questionScreenCanvas'
import styles from '../../styles/CognitiveLoad.module.css'

const groups = ['問題内容の難しさ', '問題文の設計の分かりにくさ', '問題を理解しようとする取り組み', '問題に取り組む際の精神的努力']
export default function Questionnaire() {
    const [order, setOrder] = useState<number[]>([])
    const [position, setPosition] = useState(0)
    const [user, setUser] = useState<string>(null)
    const [answers, setAnswers] = useState<(number | null)[]>(Array(surveyItems.length).fill(null))
    // order/position はlocalStorage・URLクエリ由来でSSR時には分からないため、
    // マウント前は常にSSRと同じ表示(「次へ」)にしておく。
    // ここをrender中にposition===order.length-1で直接出し分けると、
    // 最後の設問でだけサーバー/クライアントのHTMLが食い違うhydrationエラーになり、
    // その結果この送信ボタンのクリックが効かなくなることがあったため。
    const [mounted, setMounted] = useState(false)
    const [loading, setLoading] = useState(true)
    const [loadError, setLoadError] = useState('')
    const [error, setError] = useState('')
    const [saving, setSaving] = useState(false)
    const savingRef = useRef(false)
    const qNumber = order[position]

    useEffect(() => {
        const rawUser = getLocalStorage('user_number')
        if (!isValidSubjectId(rawUser)) {
            setLoadError('被験者IDがありません。開始画面から被験者IDを入力してください。')
            setLoading(false)
            return
        }
        let saved: number[] = []
        try { saved = getQuestionOrder() } catch (_) { /* Fall back to numeric order for older sessions. */ }
        const valid = Array.isArray(saved) && saved.length === 10 && new Set(saved).size === 10 && saved.every(n => Number.isInteger(n) && n >= 1 && n <= 10)
        setOrder(valid ? saved : Array.from({length: 10}, (_, i) => i + 1))
        const params = new URLSearchParams(window.location.search)
        // Legacy ?q=1 links enter the survey at its first position.
        const requested = Number(params.get('step') || params.get('q') || 1)
        setPosition(Number.isInteger(requested) && requested >= 1 && requested <= 10 ? requested - 1 : 0)
        setUser(rawUser)
        setMounted(true)
    }, [])

    async function loadStrokes() {
        if (!qNumber || user === null) return
        setLoading(true); setLoadError('')
        try {
            const response = await apiFetch('/backend/api/strokedata', {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({qNumber, userNumber: user})
            })
            const data = await response.json()
            if (!Array.isArray(data)) throw new Error('筆跡データの形式を確認してください。')
        } catch (error) { setLoadError(error.message) }
        finally { setLoading(false) }
    }
    useEffect(() => { loadStrokes() }, [qNumber, user])

    async function submit(event) {
        event.preventDefault()
        if (savingRef.current || loading || loadError) return
        if (!completeAnswers(answers)) {
            setError('すべての設問で１〜７から１つ選択してください。')
            return
        }
        if (!window.confirm('解答を送信してよろしいですか？')) return
        await proceed()
    }

    // 隠しコマンド(「skip」と連続入力)で、回答状況に関わらず次の画面へ進められるようにする(動作確認用)。
    useHiddenSkipCommand(() => { if (!savingRef.current) proceed() })

    async function proceed() {
        savingRef.current = true; setSaving(true); setError('')
        // 1問ごとにアンケートを挟むため、送信後は次の問題へ進む(最後の問題のアンケートなら終了画面へ)
        const dest = position === order.length - 1 ? '/tutorial/7' : `/question/${order[position + 1]}`
        // 「保存中…」表示は最低1.5秒出し、以下が完了するまでは延長する:
        // 1. アンケート回答の保存
        // 2. 遷移先ページの準備(事前に一度取得しておくことで、devモードのオンデマンド
        //    コンパイルなどで遷移先の初回表示が遅れて「反応がない」ように見える事態を防ぐ)
        // 各問題ページや最後の遷移先(/tutorial/7)は初回表示が遅れやすいため、
        // 特に「まだサーバー側で準備できていない」状態に当たりやすい。
        const minimumWait = new Promise(resolve => setTimeout(resolve, 1500))
        const prefetchDestination = fetch(dest, { credentials: 'same-origin' }).catch(() => {})
        const save = apiFetch('/api/questionnaire/writeData', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({userNumber: user, qNumber, data: surveyItems.map((item, i) => ({
                itemNumber: i + 1, category: item.category, question: item.text,
                score: answers[i], scaleMin: SCALE_MIN, scaleMax: SCALE_MAX, surveyVersion: 'cognitive-load-v3',
                surveyPosition: position + 1
            }))})
        }).catch(error => console.error('アンケート回答の保存に失敗しました:', error))
        const work = Promise.all([save, minimumWait, prefetchDestination])
        // 保存や遷移先の準備が万一長引いても、最終的には必ず遷移させるための上限。
        // (原因を問わず「ボタンを押しても画面が変わらない」状態を残さないための保険)
        const hardCeiling = new Promise(resolve => setTimeout(resolve, 8000))
        await Promise.race([work, hardCeiling])
        // replaceで遷移し、ブラウザの「戻る」でこのアンケート画面に戻れないようにする。
        window.location.replace(dest)
    }
    const isLastStep = mounted && position === order.length - 1
    return <main className={styles.survey}>
        <h1>アンケート　{mounted ? position + 1 : 1}/10問目</h1>
        <div className={styles.columns}>
            <section className={styles.left} aria-label="解答した問題画面">
                <h2 className={styles.caption}>解答した問題画面</h2>
                {loadError && <div role="alert" className={styles.error}>{loadError}
                    {user !== null && <button type="button" onClick={loadStrokes}>再読み込み</button>}
                </div>}
                {loading && <p role="status">筆跡を読み込んでいます…</p>}
                {mounted && qNumber && user !== null && <QuestionScreenCanvas userNumber={user} qNumber={qNumber} position={position + 1} />}
                <ul className={styles.legend} aria-label="回答の目安">
                    {scaleLegend.map(text => <li key={text}>{text}</li>)}
                </ul>
            </section>
            <section className={styles.right} aria-label="アンケート">
                <form onSubmit={submit}>
                    <p className={styles.instruction}>各設問について、１〜７から１つ選択してください。</p>
                    {groups.map((group, groupIndex) => <section className={styles.group} key={group}>
                        <h2>【{group}】</h2>
                        {surveyItems.map((item, i) => (i < 2 ? 0 : i < 5 ? 1 : i < 7 ? 2 : 3) === groupIndex &&
                            <fieldset key={i} disabled={saving}>
                                <legend>{i + 1}. {item.text}</legend>
                                <p className={styles.criteria}>評価基準：{item.criteria}</p>
                                <div className={styles.options}>
                                    {Array.from({length: SCALE_MAX - SCALE_MIN + 1}, (_, index) => index + SCALE_MIN).map(score => <label key={score}>
                                        <span className={styles.optionScore}>{score}</span>
                                        <input type="radio" name={`item-${i}`} value={score} checked={answers[i] === score}
                                            onChange={() => setAnswers(values => values.map((value, index) => index === i ? score : value))} />
                                        <span className={styles.optionText}>{scaleOptionLabels[score - SCALE_MIN]}</span>
                                    </label>)}
                                </div>
                            </fieldset>
                        )}
                    </section>)}
                    {error && <p className={styles.error} role="alert">{error}</p>}
                    <div className={styles.footer}><span>{answers.filter(value => value !== null).length} / {surveyItems.length} 回答済み</span>
                        <button type="submit" disabled={saving || loading || !!loadError}>{saving ? '保存中…' : isLastStep ? '回答を保存して終了' : '回答を保存して次の問題へ'}</button>
                    </div>
                </form>
            </section>
        </div>
    </main>
}
