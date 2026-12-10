import { apiFetch } from '../../util/api'
import Head from 'next/head'
import Image from 'next/image'
import Question from '../../components/question'
import Canvas from '../../components/canvas'
import Cursor from '../../components/cursor'
import { questionList } from '../../util/questions'
import { getLocalStorage } from '../../util/localStorage'
import { getTimeLimit } from '../../util/timeLimit'
import { getQuestionOrder } from '../../util/questionOrder'
import { useHiddenSkipCommand } from '../../util/hiddenSkip'
import { captureQuestionScreenshot } from '../../util/questionScreenshot'
import { UserSettings } from '../_app'

import { strokeData, recordUiEvent } from '../../components/canvas'
import { undoStroke, redoStroke, clearDrawingHistory } from '../../util/drawing'

import { useContext, useEffect, useState, useRef } from 'react'

import styles from '../../styles/Question.module.css'


import subscribe from '../api/eyetracker/subscribe'

let userNumber = ''
let mode = 'test'
let qNumber = 0
let orderPosition: number | null = null
let transitioning = false
let startPromise: Promise<void> = Promise.resolve()
let ended = false

let maxQuestionNumber = 10
let canvases = null


export default function Home({ question, questionNumber }) {
    const calcRef = useRef<HTMLDivElement>(null)
    const containerRef = useRef<HTMLDivElement>(null)
    const { initSettings, userSettings, setUserSettings, tempSettings, setTempSettings } = useContext(UserSettings)

    const [screenSize, setScreenSize] = useState({width: 0, height: 0})
    const [calcSize, setCalcSize] = useState({width: 0, height: 0})
    const outerFrameSize = {width: screenSize.width, height: `calc(${screenSize.height}px - 4.5rem)`}
    const sideSize = {width: screenSize.width * 0.34, height: `calc(${screenSize.height}px - 5.5rem)`}
    // const mainSize = {width: screenSize.width * 0.66, height: screenSize.height - 88}
    const [mainSize, setMainSize] = useState({width: 0, height: 0})
    const containerStyle = {
        width: (mainSize.width + 16) * initSettings.max_page - 16,
        transform: `translateX(${- (tempSettings.active_page - 1) * (mainSize.width + 16)}px)`
    }

    const [time, setTime] = useState(0)
    const [eyetrackerState, setEyetrackerSate] = useState(true)
    const [eyetrackerWarningState, setEyetrackerWarningState] = useState(false)
    const [isTransitioning, setIsTransitioning] = useState(false)
    const [questionPosition, setQuestionPosition] = useState<number | null>(null)
    // 制限時間が0になったら true にする。この画面からは、次の画面への遷移はこれが
    // trueになって初めて(ボタンを押して)できるようにし、時間内の途中離脱を防ぐ。
    const [timeUp, setTimeUp] = useState(false)

    // 隠しコマンド(「skip」と連続入力)で、制限時間に関わらず次の画面へ進められるようにする(動作確認用)。
    useHiddenSkipCommand(() => pageTransition(setIsTransitioning))

    // 画面内の各領域(問題文・計算欄・図・解答欄・下書き欄・ヘッダー)の、ビューポート座標系
    // (CSSピクセル、ブラウザウィンドウ左上が原点)での位置とサイズを記録する。視線側(backend)が
    // 記録するTobiiの正規化座標(0〜1)は、フルスクリーン運用であればこの座標系にほぼ一致するため、
    // 解析側(features_as_old.py)は視線がどの領域を見ていたか(AOI)をこれと突き合わせて判定できる。
    // レイアウトが確定した直後と、サイズが変わるたびに(ResizeObserver経由で)呼び出す。
    const recordLayout = () => {
        const rectOf = (el: Element | null) => {
            if (!el) return null
            const r = el.getBoundingClientRect()
            return { x: Math.round(r.left), y: Math.round(r.top), width: Math.round(r.width), height: Math.round(r.height) }
        }
        recordUiEvent('layout', {
            viewport: { width: window.innerWidth, height: window.innerHeight },
            regions: {
                question: rectOf(document.querySelector(`.${CSS.escape(styles.sentence)}`)), // 問題文
                calc: rectOf(calcRef.current), // 計算欄(下書き欄・図を含む)
                diagram: rectOf(document.querySelector(`.${CSS.escape(styles.diagram)}`)), // 問題の図(無ければnull)
                canvas0: rectOf(document.getElementById('c-0')), // 下書き欄のキャンバス
                canvas1: rectOf(document.getElementById('c-1')), // 解答欄のキャンバス
                header: rectOf(document.querySelector('header')),
            },
        })
    }

    const selectTool = (e) => {
        if(e.keyCode == 112) { // pキー
            setUserSettings(userSettings => {
                return {...userSettings, active_tool: 'pen'}
            })
            recordUiEvent('toolchange', {tool: 'pen'})
        } else if(e.keyCode == 101) { // eキー
            setUserSettings(userSettings => {
                return {...userSettings, active_tool: 'eraser'}
            })
            recordUiEvent('toolchange', {tool: 'eraser'})
        }
    }

    // const changeActivePage = (direction) => {
    //     if(direction == 'next') {
    //         if(tempSettings.active_page < tempSettings.max_page) {
    //             setTempSettings(tempSettings => {
    //                 return {...tempSettings, active_page: tempSettings.active_page + 1}
    //             })
    //         } else if(tempSettings.max_page < initSettings.max_page) {
    //             setTempSettings(tempSettings => {
    //                 return {
    //                     ...tempSettings, 
    //                     active_page: tempSettings.active_page + 1,
    //                     max_page: tempSettings.max_page + 1
    //                 }
    //             })
    //         }
    //     } else {
    //         if(tempSettings.active_page > 1) {
    //             setTempSettings(tempSettings => {
    //                 return {...tempSettings, active_page: tempSettings.active_page - 1}
    //             })
    //         }
    //     }
    // }

    // async function sendCanvasImage() {
    //     const canvases = containerRef.current.querySelectorAll('canvas')
    //     const canvasImages = []

    //     canvases.forEach((canvas) => {
    //         canvasImages.push(canvas.toDataURL("image/png"))
    //     })
        
    //     console.log(canvasImages)

    //     sendImage()
    // }

    useEffect(() => {
        let id = null
        let events: EventSource = null
        transitioning = false
        ended = false
        strokeData.length = 0
        clearDrawingHistory()
        userNumber = getLocalStorage('user_number') || ''
        qNumber = Number(questionNumber)
        mode = initSettings.mode
        maxQuestionNumber = initSettings.max_question_number

        const order = getQuestionOrder()
        const orderIndex = order.indexOf(qNumber)
        orderPosition = orderIndex === -1 ? null : orderIndex + 1
        setQuestionPosition(orderPosition)

        if(qNumber == 0) events = linkWithEyetracker(setEyetrackerSate, setEyetrackerWarningState)

        setTime(getTimeLimit(qNumber))

        if(mode == 'test') {
            // if(qNumber != 0) init(qNumber)
            // alert()はモーダルで入力をブロックし、「次の問題へ/終了する」クリックが
            // 効かなくなる(再クリックが必要になる)ため、失敗時もログ出力のみに留める
            startPromise = init(qNumber)
            startPromise.catch(error => console.error('計測の開始に失敗しました:', error))

            id = setInterval(() => {
                setTime(t => {
                    if(t <= 1) {
                        if (id) clearInterval(id)
                        setTimeUp(true)
                        return 0
                    }
                    return t - 1
                });
            }, 1000);
        }

        canvases = containerRef.current.querySelectorAll('canvas')

        // 画面が最大化されていない状態でマウントされた後に最大化された場合でも追従するよう、
        // マウント時だけでなくresizeイベントでもサイズを更新する。
        const updateScreenSize = () => {
            const screenWidth = window.innerWidth
            const screenHeight = window.innerHeight
            setScreenSize({width: screenWidth, height: screenHeight})
            setMainSize({width: screenWidth * 0.66, height: screenHeight - 88})
        }
        updateScreenSize()
        window.addEventListener('resize', updateScreenSize)

        document.addEventListener('keypress', selectTool);

        const observer = new ResizeObserver(() => {
            const calc = calcRef.current
            if (calc) setCalcSize({width: calc.clientWidth, height: Math.max(1, calc.clientHeight - 40)})
            if(mode == 'test') recordLayout()
        })
        observer.observe(calcRef.current)

        return () => {
            observer.disconnect()
            if(mode == 'test' && id) clearInterval(id);
            window.removeEventListener('resize', updateScreenSize)
            document.removeEventListener('keypress', selectTool);
            events?.close()
        }
    }, [])

    return (
        <div className={styles.question} style = {screenSize} data-qnumber={qNumber} onContextMenu={e => e.preventDefault()}>
            <Head>
                <title>数学問題・視線記録アプリ</title>
                <meta name="description" content="Generated by create next app" />
                <link rel="icon" href="/favicon.ico" />
            </Head>

            <main>
                <header>
                    <div className={styles.left}>
                        <div className={styles.menu}>
                            <span></span>
                        </div>
                        <div className={styles.question_number}>
                            {questionPosition !== null ? `${questionPosition}/10問目` : '練習問題'}
                        </div>
                        <div className={styles.time}>
                            <span>残り</span>
                            <span className={`${styles.page_transition} ${styles.hide}`}>--:--</span>
                            <span>{`${('0' + Math.floor(time/60)).slice(-2)}:${('0' + time%60).slice(-2)}`}</span>
                        </div>
                    </div>
                    <div className={styles.right}>
                        <div className={styles.history}>
                            <button type="button" title="1ストローク戻る" aria-label="1ストローク戻る" onClick={() => { if (undoStroke()) recordUiEvent('undo') }} />
                            <button type="button" title="1ストローク進む" aria-label="1ストローク進む" onClick={() => { if (redoStroke()) recordUiEvent('redo') }} />
                        </div>
                        {/* <div className={styles.slides_switcher}>
                            <button className={styles.prev} onClick={() => {changeActivePage('prev')}}></button>
                            <div className={styles.page}>
                                {`${tempSettings.active_page} / ${tempSettings.max_page}`}
                            </div>
                            <button className={styles.next} onClick={() => {changeActivePage('next')}}></button>
                        </div> */}
                        {/* 残り時間が3分(180秒)以下になったら押せるようにする早期終了ボタン。
                            それまでは押せないようにして、時間内の途中離脱を防ぐ。練習問題では使わない。 */}
                        {questionPosition !== null &&
                            <button type="button" className={styles.finish_early} disabled={time > 180 || isTransitioning}
                                onClick={() => pageTransition(setIsTransitioning)}>
                                解答を終了する
                            </button>
                        }
                    </div>
                </header>

                <div className={styles.outer_frame} style={outerFrameSize}>
                    <div className={styles.side} style={sideSize}>
                        <Question data = {question}/>
                        <div className={styles.calc}  ref={calcRef}>
                            <div className={styles.top_bar}>
                                <span>計算欄</span>
                            </div>
                            {
                                question.diagram &&
                                <div className={styles.diagram}>
                                    <img src={question.diagram} alt="問題の図" draggable={false}/>
                                </div>
                            }
                            <Canvas id = '0' size={calcSize} qNumber={questionNumber}/>
                        </div>
                    </div>
                    <div className={styles.main} style={mainSize}>
                        <div className={styles.main_frame}>
                            <div className={styles.container} style={containerStyle} ref={containerRef}>
                                <Canvas id = '1' size={mainSize} qNumber={questionNumber}/>
                                {/* <Canvas id = '2' size={mainSize} qNumber={questionNumber}/>
                                <Canvas id = '3' size={mainSize} qNumber={questionNumber}/> */}
                            </div>
                        </div>
                    </div>
                </div>

                <Cursor />
                {timeUp && !isTransitioning &&
                    <div className={styles.confirm_overlay} data-screenshot-ignore="true" role="dialog" aria-modal="true" aria-label="制限時間の終了">
                        <div className={styles.confirm_box}>
                            <p>制限時間が終了しました。</p>
                            <div className={styles.confirm_buttons}>
                                <button type="button" className={styles.confirm_yes} onClick={() => pageTransition(setIsTransitioning)}>
                                    {Number(questionNumber) === 0 ? '解答を終了する' : 'アンケートに回答する'}
                                </button>
                            </div>
                        </div>
                    </div>
                }
                <div className={`${styles.page_transition} ${isTransitioning ? '' : styles.hide}`} data-screenshot-ignore="true">処理中です</div>
                <div className={`${styles.eyetracker_warning}
                                 ${eyetrackerWarningState ? '' : styles.hide}
                                 ${eyetrackerState ? '' : styles.disabled}`} data-screenshot-ignore="true">
                    <div>データを正常に取得出来ません。</div>
                    <div>
                        <p>1. 画面内を見つめるようにしてください</p>
                        <p>2. モニターに顔を近づけないでください</p>
                    </div>
                    <button onClick={() => {stopStream(setEyetrackerWarningState).catch(error => alert(error.message))}}>再開</button>
                </div>
            </main>
        </div>
    )
}

// 保存(筆跡データ・tobii視線記録)が失敗しても、リクエストが決着するまでは待ってから遷移する
// (次の問題のデータと混ざらないよう、遷移前に必ず保存を完了させる。apiFetch側に8秒のタイムアウトがあるため無限に固まることはない)
// startPromise(視線計測の開始)が失敗しても、筆跡データの保存とend()は独立して必ず試みる
// (ここで1つでもthrowすると以降がスキップされ、保存されないまま次の画面へ遷移してしまうため)
async function saveBeforeLeaving() {
    try {
        await startPromise
    } catch (error) {
        console.error('計測の開始に失敗していました:', error)
    }
    try {
        await sendStrokeData(qNumber, userNumber)
    } catch (error) {
        console.error('筆跡データの保存に失敗しました:', error)
    }
    try {
        if (!ended) { await end(); ended = true }
    } catch (error) {
        console.error('計測の終了に失敗しました:', error)
    }
}

async function pageTransition(setIsTransitioning?: (value: boolean) => void) {
    if (transitioning) return
    transitioning = true
    setIsTransitioning?.(true)

    // 本番問題は1問ごとにその問題のアンケートを挟む(アンケート送信後に次の問題へ進む)
    const dest = qNumber == 0 ? '/tutorial/5' : `/questionnaire?step=${(orderPosition ?? qNumber)}`

    // 「処理中です」表示は最低1.5秒出し、以下が完了するまでは延長する:
    // 1. 保存(筆跡データ・tobii視線記録)
    // 2. 遷移先ページの準備(事前に一度取得しておくことで、devモードのオンデマンド
    //    コンパイルなどで遷移先の初回表示が遅れて「反応がない」ように見える事態を防ぐ)
    // /tutorial/5,6,7やquestionnaireは一連の流れの中で1回しか訪れないため、
    // 特に「まだサーバー側で準備できていない」状態に当たりやすい。
    const minimumWait = new Promise(resolve => setTimeout(resolve, 1500))
    const prefetchDestination = fetch(dest, { credentials: 'same-origin' }).catch(() => {})
    const work = (async () => {
        const tasks: Promise<any>[] = [minimumWait, prefetchDestination]
        if (mode === 'test') {
            tasks.push(saveBeforeLeaving())
            // アンケート画面では、この問題画面をそのまま縮小した画像を表示するため、
            // 解答終了時点の画面(ヘッダー・問題文・計算欄・方眼・筆跡)を撮影して保存しておく。
            // 失敗しても解答の進行は妨げない(アンケート画面側は従来の再現表示にフォールバックする)。
            const main = document.querySelector('main')
            if (main) {
                tasks.push(captureQuestionScreenshot(main as HTMLElement, userNumber, qNumber)
                    .catch(error => console.error('問題画面の撮影に失敗しました:', error)))
            }
        }
        await Promise.all(tasks)
    })()
    // 保存や遷移先の準備が万一長引いても、最終的には必ず遷移させるための上限。
    // (原因を問わず「ボタンを押しても画面が変わらない」状態を残さないための保険)
    const hardCeiling = new Promise(resolve => setTimeout(resolve, 8000))
    await Promise.race([work, hardCeiling])

    // replaceで遷移し、ブラウザの「戻る」でこの問題画面に戻れないようにする。
    window.location.replace(dest)
}

async function sendStrokeData(qNumber, userNumber) {
    const data = strokeData

    await apiFetch('/api/pentablet/writeData', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify({
            qNumber: qNumber,
            userNumber: userNumber,
            data: data
        })
    })
    .then(async (res) => {
        const response = await res.json()
        console.log(response)
    })
}

async function init(qNumber) {
    await apiFetch('/backend/api/init', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify({
            qNumber: qNumber,
            userNumber: userNumber,
            position: orderPosition
        })
    })
    .then(async (res) => {
        const response = await res.json()
        console.log(response)
    })
}

async function end() {
    await apiFetch('/backend/api/end', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify({})
    })
    .then(async (res) => {
        const response = await res.json()
        console.log(response)
    })
}

export function getStaticPaths() {
  return {
      paths: [
          ...questionList().filter(q => /^[0-9]+$/.test(String(q.number))).map(q => ({ params: { number: String(q.number) } })),
      ],
      fallback: false,
  }
}

export async function getStaticProps({ params }) {
    const questionNumber = params.number
    const question = questionList().find(q => String(q.number) === String(params.number))
    if (!question || !/^[0-9]+$/.test(String(params.number))) return { notFound: true }

    return {
        props: {
            questionNumber,
            question
        }
    }
}

function linkWithEyetracker(setEyetrackerSate, setEyetrackerWarningState) {
    const evtSource = new EventSource("/backend/stream")
      
    evtSource.onmessage = function(event) {
        const data = JSON.parse(event.data)

        setEyetrackerWarningState(data['stream_flg'])
        setEyetrackerSate(data['state'])
    }
    return evtSource
}

async function stopStream(setEyetrackerWarningState) {
    await apiFetch('/backend/api/stopstream', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify({})
    })
    .then(async (res) => {
        const response = await res.json()
        console.log(response)
        setEyetrackerWarningState(false)
    })
}