import NavigationButton from '../../components/navigationButton'
import { useContext, useEffect, useState, useRef, FunctionComponent } from 'react'

import Canvas from '../../components/canvas'
import Cursor from '../../components/cursor'
import Nav from '../../components/nav'
import { UserSettings } from '../_app'

import styles from '../../styles/Tutorial.module.css'
import stylesQ from '../../styles/Question.module.css'

export default function Tutorial({}) {
    const [screenSize, setScreenSize] = useState({width: 0, height: 0})
    const [canvasSize, setCanvasSize] = useState({width: 700, height: 400})

    const { userSettings, setUserSettings } = useContext(UserSettings)


    const selectTool = (e) => {
        if(e.keyCode == 112) { // pキー
            setUserSettings(userSettings => {
                return {...userSettings, active_tool: 'pen'}
            })
        } else if(e.keyCode == 101) { // eキー
            setUserSettings(userSettings => {
                return {...userSettings, active_tool: 'eraser'}
            })
        }
    }

    useEffect(() => {
        const updateScreenSize = () => setScreenSize({width: window.innerWidth, height: window.innerHeight})
        updateScreenSize()
        window.addEventListener('resize', updateScreenSize)

        document.addEventListener('keypress', selectTool);

        return () => {
            window.removeEventListener('resize', updateScreenSize)
            document.removeEventListener('keypress', selectTool);
        }
    }, [])

    return (
        <div className={styles.tutorial} style = {screenSize} onContextMenu={e => e.preventDefault()}>
            <div className={styles.all_wrapper}>
                <Nav pageNumber = {3}/>

                <main>
                    <p>ペンタブレットの使い方を説明します。</p>

                    <img src="/img/wacom-intuos-pro.jpg" alt="" />

                    <p>
                        ペンをタブレットから数ミリ離して動かすことでカーソルを動かせます。
                        タブレット上に手を置いて水平に移動させることで、安定してカーソルを動かすことが出きます。
                        カーソル位置はタブレット上におけるペン先の絶対位置で画面に表示されます。
                    </p>


                    <p>また、ペンをタブレットにつけることでクリックができます。</p>

                    <p>次に、ペンタブレットを使って文字を書いてみましょう。</p>

                    <p>
                        下の枠内でペンをタブレットに押し付けたまま動かすことで文字を書くことができます。
                    </p>

                    <div className={stylesQ.question}>
                        <Canvas id = '0' size={canvasSize} qNumber={0}/>
                        <Cursor />
                    </div>

                    <p style={{'marginTop': '50px'}} >ペンの裏側にある消しゴムで、書いた文字を消すことが出来ます。</p>

                    <p>右手にあるカーソルを指でなぞることで、画面をスクロールすることが出来ます。</p>

                    <div className={styles.button_wrapper}>
                        <NavigationButton className={styles.next} to={'/tutorial/4'}>次へ</NavigationButton>
                    </div>
                </main>
            </div>
        </div>
    )
}