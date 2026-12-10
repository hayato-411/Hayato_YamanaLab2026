import NavigationButton from '../../components/navigationButton'
import { apiFetch } from '../../util/api'
import { useContext, useEffect, useState, useRef, FunctionComponent } from 'react'
import { setLocalStorage } from '../../util/localStorage'
import { isValidSubjectId } from '../../util/subjectId'
import { getClientId } from '../../util/clientId'
import Nav from '../../components/nav'

import styles from '../../styles/Tutorial.module.css'

export default function Tutorial({}) {
    const [screenSize, setScreenSize] = useState({width: 0, height: 0})
    const [subjectId, setSubjectId] = useState('')

    useEffect(() => {
        // 画面が最大化されていない状態でマウントされた後に最大化された場合でも追従するよう、
        // マウント時だけでなくresizeイベントでもサイズを更新する。
        const updateScreenSize = () => setScreenSize({width: window.innerWidth, height: window.innerHeight})
        updateScreenSize()
        window.addEventListener('resize', updateScreenSize)
        return () => window.removeEventListener('resize', updateScreenSize)
    }, [])

    return (
        <div className={styles.tutorial} style = {screenSize}>
            <div className={styles.all_wrapper}>
                <Nav pageNumber = {1}/>
                
                <main>
                    <p>本実験では、ペンタブレットを用いて高校レベル（数学ⅠA、数学Ⅱ）の標準的な数学の問題を10問解いていただき、その間のペンストロークとモニターの視線運動のデータを収集します。また、1問解き終わるごとにアンケートにも解答していただきます。</p>

                    <p>本日の実験は以下の流れで行います。</p>

                    <ul>
                        <li>実験の事前説明（15分）</li>
                        <li>実験実施（80分）
                            <ul className={styles.sub_list}>
                                <li>- 問題への解答（約70分）</li>
                                <li>- アンケートへの回答（約10分）</li>
                            </ul>
                        </li>
                        <li>被験者リスト記入（5分）</li>
                    </ul>

                    <p>本実験は機材の都合上、席を動いたり離れたりすることが出来ません。お手洗いや水分補給などはなるべく事前にお済ませください。</p>

                    <p>以下に、被験者IDを入力し、次へを押してください。</p>

                    <p className={styles.input_subject_number}>
                        被験者ID（半角英数字１６文字まで）：
                        <input type="text" value={subjectId} autoComplete="off"
                            onChange={e => setSubjectId(e.target.value)} />
                    </p>

                    <div className={styles.button_wrapper}>
                        <NavigationButton className={styles.next} to="/tutorial/2" beforeNavigate={async () => {
                            if (!isValidSubjectId(subjectId)) throw new Error('半角英数字(16字以内)で入力してください')
                            await mkdir(subjectId)
                            setLocalStorage({user_number: subjectId})
                        }}>次へ</NavigationButton>
                    </div>
                </main>
            </div>
        </div>
    )
}

async function mkdir(id: string) {
    await apiFetch('/backend/api/mkdir', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify({'number': id, 'client': getClientId()})
    })
    .then(async (res) => {
        const response = await res.json()
    })
}
