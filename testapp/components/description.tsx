import React, { useCallback, useContext, useEffect, useRef, useState } from 'react'

import styles from '../styles/Questionnaire.module.css'

export default function Description({  }) {

    const [isVisible, setIsVisible] = useState(true)
    const [activeSection, setActiveSection] = useState(0)

    const sectionWrapperRef = useRef<HTMLDivElement>(null)

    useEffect(() => {
        const qNumber = Number(location.search.split('=')[1])
        if(qNumber != 1) setIsVisible(false)
    }, [])

    return (
        <>
            <button className={styles.open} title="説明を開く" onClick={() => setIsVisible(true)}>?</button>
            
            <div className={styles.description} data-visible={isVisible ? true : false}>
                <div className={styles.contents}>
                    <button className={styles.delete} onClick={() => {setIsVisible(false)}}>×</button>
                    <button className={styles.prev} data-visible={activeSection != 0 ? true : false}
                            onClick={() => {setActiveSection(activeSection - 1)}}></button>
                    <button className={styles.next} data-visible={activeSection != 2 ? true : false}
                            onClick={() => {setActiveSection(activeSection + 1)}}></button>

                    <div className={styles.section_wrapper} ref={sectionWrapperRef}
                        style={{transform: `translateX(calc(-100% * ${activeSection} - 14rem * ${activeSection}))`}}>
                        <section>
                            <h2>機能紹介</h2>
                            <p>ここでは、ストロークデータを用いて解答中にあなたが考えていたことを書き下していただきます。</p>
                            <div className={styles.flex}>
                                <img src="./img/questionnaire.png" alt="" width={1000} height={562.5} />
                                <div>
                                    <div>
                                        <h3>❶ 解答画面</h3>
                                        <p>
                                            あなたの解答が表示されます。
                                            あるフレームにおける解答画面は、そのフレームの書き終わりの状態を表示します。
                                        </p>
                                    </div>
                                    <div>
                                        <h3>❷ タイムライン</h3>
                                        <p>
                                            あなたのストロークが時間順に左から右に並んでいます。
                                            ここでは、それぞれのストロークの集合をフレームと呼びます。
                                        </p>
                                    </div>
                                    <div>
                                        <h3>❸ 状態定義</h3>
                                        <p>
                                            セクションの状態の定義を表します。
                                            こちらを参考に各セクションの状態定義を行ってください。
                                        </p>
                                    </div>
                                    <div>
                                        <h3>❹ セクション</h3>
                                        <p>
                                            ある状態の範囲をフレームを用いて定義します。
                                            ここでひとくくりにされた状態の範囲をセクションと呼びます。
                                            各フレームには書き始めと書き終わりがあるので、セクションの開始位置と終了位置
                                            をフレームで定義する際に「始め」もしくは「終わり」で指定します。
                                        </p>
                                    </div>
                                    <div>
                                        <h3>❺ セクションの追加</h3>
                                        <p>
                                            新しいセクションを追加できます。
                                        </p>
                                    </div>
                                </div>
                            </div>
                            
                        </section>

                        <section>
                            <h2>記入例</h2>
                            <div className={styles.flex} style={{display: 'flex', justifyContent: 'center'}}>
                                <img src="./img/questionnaire-example.png" alt="" width={1300} />
                            </div>
                        </section>

                        <section>
                            <h2>注意事項</h2>

                            <p style={{margin: '1rem 0', fontWeight: 'bold'}}>
                                注意事項をよく読み、分からない場合はスタッフに聞いてください。
                                この説明は右上のはてなマークを押すことでいつでも見ることができます。
                            </p>
                            <div className={styles.flex}>
                                <div>
                                    <div>
                                        <h3>状態定義</h3>
                                        <table>
                                            <thead>
                                                <tr>
                                                    <th>状態</th>
                                                    <th>第一定義</th>
                                                    <th>第二定義</th>
                                                    <th>例</th>
                                                </tr>
                                            </thead>
                                            <tbody>
                                                <tr>
                                                    <td>明確な解法に基づく解答</td>
                                                    <td>
                                                        解法の正否に関わらず、特定の解法を想定して解答を行っている期間
                                                    </td>
                                                    <td>解答用紙に書くような内容を書いている、もしくは考えている期間</td>
                                                    <td>点と直線の距離を用いて最短距離を算出するなど</td>
                                                </tr>
                                                <tr>
                                                    <td>積極的な解法の探索</td>
                                                    <td>特定の解法の思考実験または積極的な解法探索</td>
                                                    <td>計算用紙に書くような内容を書いている、もしくは考えている期間</td>
                                                    <td>作図、とりあえずの式変形、思考中など</td>
                                                </tr>
                                                <tr>
                                                    <td>非積極的な解法の探索</td>
                                                    <td>解法の想定が不能もしくは厳しい状態</td>
                                                    <td>あきらめ状態</td>
                                                    <td>お手上げ状態、あきらめ状態など</td>
                                                </tr>
                                                <tr>
                                                    <td>問題文の読み取り</td>
                                                    <td>一番初めに問題文を読むとき</td>
                                                    <td>ー</td>
                                                    <td>ー</td>
                                                </tr>
                                                <tr>
                                                    <td>見直し</td>
                                                    <td>計算の見直し、検算</td>
                                                    <td>ー</td>
                                                    <td>ー</td>
                                                </tr>
                                            </tbody>
                                        </table>
                                    </div>
                                    <div>
                                        <h3>補足への記入事項</h3>
                                        <ul>
                                            <li>「明確な解法に基づく解答」を状態に選んだ場合、その解法の概要を簡潔に書いてください。</li>
                                            <li>「積極的な解法の探索」を状態に選んだ場合、何をしていたかを簡潔に書いてください。</li>
                                            <li>状態が二つ以上あり、ストロークデータで切り分けられない場合は、最も適切と思われる状態を選んだうえで、補足に他の状態を記入してください。</li>
                                        </ul>
                                    </div>
                                    <div>
                                        <h3>セクションの切り分け</h3>
                                        <ul>
                                            <li>異なる状態に遷移する際、セクションを分ける必要があります。</li>
                                            <li>
                                                状態が「積極的な解法の探索」のように一状態であったとしても、例えば補足に「作図と条件式の変形」などと二つの行ったことを書くような場合はセクションを分けてください。
                                            </li>
                                        </ul>
                                    </div>
                                </div>
                            </div>
                        </section>
                    </div>
                </div>
                <div className={styles.back}></div>
            </div>
        </>
    )
}