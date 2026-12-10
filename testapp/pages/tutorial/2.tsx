import NavigationButton from '../../components/navigationButton'
import { apiFetch } from '../../util/api'
import { useContext, useEffect, useState, useRef, FunctionComponent } from 'react'
import { isClassStaticBlockDeclaration } from 'typescript'
import Nav from '../../components/nav'

import styles from '../../styles/Tutorial.module.css'

export default function Tutorial({}) {
    const [screenSize, setScreenSize] = useState({width: 0, height: 0})
    const [number, setNumber] = useState(0)
    const [calibrationCondition, setCalibrationCondition] = useState(false)

    useEffect(() => {
        const updateScreenSize = () => setScreenSize({width: window.innerWidth, height: window.innerHeight})
        updateScreenSize()
        window.addEventListener('resize', updateScreenSize)
        return () => window.removeEventListener('resize', updateScreenSize)
    }, [])

    return (
        <div className={styles.tutorial} style = {screenSize}>
            <div className={styles.all_wrapper}>
                <Nav pageNumber = {2}/>

                <main>
                    <p>アイトラッカーの説明を行います。</p>

                    <p>
                        ディスプレイ下部に設置されている以下のデバイスがアイトラッカーです。
                    </p>

                    <img src="/img/tobii-pronano.png" alt="" width={700} />

                    <p>
                        アイトラッカーは、赤外線を照射することで眼球運動を検出します。
                        したがって、アイトラッカーの前面に手を出すなどの動作は正常なデータ取得に支障をきたすのでお控えください。
                    </p>

                    <p>
                        問題解答時などアイトラッカーでデータを取得している間は、可能な限りディスプレイを見つめるよう努力してください。
                        手元や天井など、ディスプレイ以外に視線を向けるとデータが取得できません。
                        また、ディスプレイに顔を近づけると視線データを取得できなくなるので、50cm以上ディスプレイから顔を遠ざけるようにしてください。
                    </p>

                    <p>Tobii Eye Tracker Managerでキャリブレーションを行ってください。</p>

                    <p className={styles.staff}>スタッフを呼んでください。</p>

                    {/* <div className={styles.button_wrapper_center}>
                        <button className={styles.orange} onClick={() => {calibration(setCalibrationCondition)}}>キャリブレーションを行う</button>
                    </div> */}

                    <label className={styles.control}>
                        <input type="checkbox" 
                                onClick={e => {e.currentTarget.checked ? setCalibrationCondition(true) : setCalibrationCondition(false)}} />
                        <div className={styles.control_indicator}></div>
                        キャリブレーション済み
                    </label>

                    <div className={styles.button_wrapper}>
                        <NavigationButton className={calibrationCondition ?  styles.next : styles.nextyet}
                                disabled={!calibrationCondition} to="/tutorial/3">次へ</NavigationButton>
                    </div>
                </main>
            </div>
        </div>
    )
}
