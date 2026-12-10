import NavigationButton from '../../components/navigationButton'
import { useContext, useEffect, useState, useRef, FunctionComponent } from 'react'

import Nav from '../../components/nav'

import styles from '../../styles/Tutorial.module.css'

export default function Tutorial({}) {
    const [screenSize, setScreenSize] = useState({width: 0, height: 0})

    useEffect(() => {
        const updateScreenSize = () => setScreenSize({width: window.innerWidth, height: window.innerHeight})
        updateScreenSize()
        window.addEventListener('resize', updateScreenSize)
        return () => window.removeEventListener('resize', updateScreenSize)
    }, [])

    return (
        <div className={styles.tutorial} style = {screenSize}>
            <div className={styles.all_wrapper}>
                <Nav pageNumber = {5}/>

                <main>
                    <p>チュートリアルはいかがだったでしょうか。</p>

                    <p>質問等がありましたら、スタッフを呼んでください。</p>

                    <p>次に、本番の問題解答を行います。</p>

                    <ul>
                        <li>問題は全10問で、制限時間は1問7分です。</li>
                        <li>制限時間が残り3分以下になると、右上の「アンケートへ」ボタンをクリックして、アンケート画面に進むことが出来ます。</li>
                        <li>解き終わった場合や、考えたうえで問題が解けそうにない場合は、アンケートへ移っていただいてもかまいません。</li>
                        <li>制限時間経過もしくは右上の「アンケートへ」をクリックすると、その問題についてのアンケートの画面に進みます。アンケートに回答すると次の問題が出題されます。</li>
                        <li>終了まで中断はできません。</li>
                    </ul>

                    <div className={styles.button_wrapper_center}>
                        <NavigationButton className={styles.orange} to={'/tutorial/6'}>
                            次へ
                        </NavigationButton>
                    </div>

                </main>
            </div>
        </div>
    )
}