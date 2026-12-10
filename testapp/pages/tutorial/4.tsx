import NavigationButton from '../../components/navigationButton'
import { useContext, useEffect, useState, useRef, FunctionComponent } from 'react'

import { UserSettings } from '../_app'
import Nav from '../../components/nav'

import styles from '../../styles/Tutorial.module.css'

export default function Tutorial({}) {
    const [screenSize, setScreenSize] = useState({width: 0, height: 0})
    const [number, setNumber] = useState(0)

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
                <Nav pageNumber = {4}/>

                <main>
                    <p>問題の解答ページは以下のようになっています。</p>

                    <img src="/img/Q0.png" alt="" />

                    <p>
                        左側には、上部に問題、下部に計算用紙として使える計算欄があります。右側にはマス目がある解答欄があります。
                        基本的には、右側のマス目のある解答欄に解答を書き込んでください。
                    </p>

                    <p>
                        また、制限時間表示の右側にある矢印ボタンを使うと、筆記状態を一つ前に戻したり、戻した操作をやり直したりできます。
                    </p>

                    <h3>記入例</h3>

                    <img src="/img/sample.png" alt="" />

                    <p style={{marginTop: '50px'}}>
                        この後、本番テスト前にチュートリアル問題を1問解いていただきます。
                        チュートリアル問題は、ペンタブレットの使用やディスプレイのみを見つめる練習のために行います。
                        また、チュートリアル中に限り、一定時間の間に十分な視線データを得られなかった際に以下のような警告がでます。
                    </p>

                    <img src="/img/warning.png" alt="" />

                    <p>
                        上図左側の赤い枠で囲まれている場合は、視線データがリアルタイムでうまく取れていないことを示し、右側の緑の枠で囲まれている場合は、視線データがとれていることを示しています。
                        <b>この警告が出た際には、ディスプレイから顔を離して画面内を見つめるようにし、緑枠の表示になることを確認してからチュートリアルを再開してください。</b>
                        なお、この警告はチュートリアル中のみに出るものであり、本番テスト中には出ません。
                    </p>

                    <p style={{marginTop: "60px"}}>本番の問題解答に先立ち、チュートリアル問題を解いていただきます。</p>

                    <ul>
                        <li>このチュートリアルは、問題を解く過程で、ペンタブレットの使用になれることを目的とします。</li>
                        <li>本番に視線データが正確に得られるように、ディスプレイ上のみを見る練習も行ってください。</li>
                        <li>チュートリアル問題で取得するデータは分析には使用しません。</li>
                        <li>制限時間は5分であり、中断することは出来ません。</li>
                    </ul>

                    <div className={styles.button_wrapper_center}>
                        <NavigationButton className={styles.orange} to={'/question/0'}>
                            チュートリアル問題を開始する
                        </NavigationButton>
                    </div>

                </main>
            </div>
        </div>
    )
}