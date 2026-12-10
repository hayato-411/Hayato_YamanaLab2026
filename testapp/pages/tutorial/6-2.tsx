import NavigationButton from '../../components/navigationButton'
import { getLocalStorage } from '../../util/localStorage'
import { apiFetch } from '../../util/api'
import { useContext, useEffect, useState, useRef, FunctionComponent } from 'react'

import { UserSettings } from '../_app'
import Nav from '../../components/nav'

import styles from '../../styles/Tutorial.module.css'

export default function Tutorial({}) {
    const [screenSize, setScreenSize] = useState({width: 0, height: 0})
    const [number, setNumber] = useState(0)
    const [isSubmit, setIsSubmit] = useState(false)

    const { userSettings, setUserSettings } = useContext(UserSettings)

    useEffect(() => {
        const updateScreenSize = () => setScreenSize({width: window.innerWidth, height: window.innerHeight})
        updateScreenSize()
        window.addEventListener('resize', updateScreenSize)
        return () => window.removeEventListener('resize', updateScreenSize)
    }, [])

    return (
        <div className={styles.tutorial} style = {screenSize}>
            <div className={styles.all_wrapper}>
                <Nav pageNumber = {6}/>

                <main>
                <div className={styles.question_tile}>
                        <div className={styles.question}>
                            問１　時系列データを切り分ける際の説明として適切な選択肢を一つ選べ。
                        </div>
                        <div className={styles.choice_list}>
                            <label>
                                <input type="radio" name="q1" value="1" />
                                ある状態下の時間が短い場合、他の状態とみなして分割してよい。
                            </label>
                            <label>
                                <input type="radio" name="q1" value="2" />
                                状態が1つの場合には、どのような場合でも1つのセクションとして分割する。
                            </label>
                            <label>
                                <input type="radio" name="q1" value="3" data-answer　/>
                                状態が2つ以上あり、ストロークデータで分割できない場合、最も適切な（時間の長い）状態を割り当てた上で補足で他の状態を書く。
                            </label>
                        </div>
                        <div className={`${styles.answer} ${isSubmit ? styles.active : ''}`}>
                            <p>答え　状態が2つ以上あり、ストロークデータで分割できない場合、最も適切な（時間の長い）状態を割り当てた上で補足に他の状態を書く。</p>
                            <p>
                                状態が切り替わる際には必ず他のセクションとして分割してください。
                                ストロークデータで分割できない場合には、最も適切な（時間の長い）状態を割り当てた上で補足に他の状態を書いてください。
                                状態が同じでも、例えば補足に「作図と条件式の変形」などと二つの行ったことを書くような場合はセクションを分けてください。
                            </p>
                        </div>
                    </div>

                    <div className={styles.question_tile}>
                        <div className={styles.question}>
                            問２　状態を選ぶ際の説明として適切な選択肢を一つ選べ。
                        </div>
                        <div className={styles.choice_list}>
                            <label>
                                <input type="radio" name="q2" value="1" />
                                1つの問題に対して5つの状態全てを割り当てる必要がある。
                            </label>
                            <label>
                                <input type="radio" name="q2" value="2" data-answer/>
                                第一定義を優先して状態を選び、分類できなかった際に第二定義を使用する。
                            </label>
                            <label>
                                <input type="radio" name="q2" value="3"/>
                                第一定義と第二定義に関わらず、最も当てはまる定義を持つ状態を割り当てる。
                            </label>
                        </div>
                        <div className={`${styles.answer} ${isSubmit ? styles.active : ''}`}>
                            <p>答え　第一定義を優先して状態を選び、分類できなかった際に第二定義を使用する。</p>
                            <p>
                                第一定義で分類できなかった際に第二定義を使用してください。
                            </p>
                        </div>
                    </div>

                    <div className={styles.question_tile}>
                        <div className={styles.question}>
                            問３　あるフレームを選択した際に解答画面に映る画像は、そのフレームの最初（書き始め）もしくは最後（書き終わり）どちらの画像ですか？
                        </div>

                        <div className={styles.choice_list}>
                            <label>
                                <input type="radio" name="q3" value="1" />
                                最初（書き始め）
                            </label>
                            <label>
                                <input type="radio" name="q3" value="2" data-answer/>
                                最後（書き終わり）
                            </label>
                        </div>
                        <div className={`${styles.answer} ${isSubmit ? styles.active : ''}`}>
                            <p>答え　最後（書き終わり）</p>
                            <p>
                                あるフレームを選択した際、解答画面はそのフレームの最後（書き終わり）の状態を表示します。
                                すなわち、最初（書き始め）の状態は、一つ前のフレームを選択した際に表示されます。
                            </p>
                        </div>
                    </div>

                    {
                        isSubmit
                            ?
                            <div className={styles.button_wrapper_center}>
                                <NavigationButton className={styles.orange} to={'/questionnaire?q=1'}>
                                    アンケートを開始する
                                </NavigationButton>
                            </div>
                            :
                            <div className={styles.button_wrapper_center}>
                                <button className={styles.orange} onClick={() => {submitAnswer(setIsSubmit)}}>
                                    答え合わせをする
                                </button>
                            </div>
                    }
                </main>
            </div>
        </div>
    )
}

function submitAnswer(setIsSubmit) {
    const qTiles = document.querySelectorAll('[class*="question_tile"]')
    const checkedList = []

    qTiles.forEach((qTile) => {
        const option = qTile.querySelectorAll('input')
        option.forEach((op, i) => {
            if(op.getAttribute('data-answer')) {
                op.parentElement.setAttribute('data-correct', 'true')
            } else if(op.checked) {
                op.parentElement.setAttribute('data-wrong', 'true')
            }

            if(op.checked) checkedList.push(i)
        })
    })

    setIsSubmit(true)

    //データ送信
    sendCheckTestData(checkedList).catch(error => alert(error.message))

    // 上までスクロール
    document.querySelector('main').scrollTo({top: 0, behavior: "smooth"})
}

async function sendCheckTestData(list) {
    await apiFetch('/backend/api/checktestdata', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify({
            userNumber: getLocalStorage('user_number'),
            stage: '6-2',
            data: list
        })
    })
    .then(async (res) => {
        const response = await res.json()
        console.log(response)
    })
}