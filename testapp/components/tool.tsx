import { useContext } from 'react'
import { UserSettings } from '../pages/_app'
import { recordUiEvent } from './canvas'
import styles from '../styles/Question.module.css'
export default function Tool({ toolName }) {
    const { userSettings, setUserSettings } = useContext(UserSettings)
    const label = toolName === 'pen' ? 'ペン' : '消しゴム'
    const active = userSettings.active_tool === toolName
    return <div className={active ? styles.active : ''} data-tool-name={toolName}>
        <button type="button" title={label} aria-label={label} aria-pressed={active}
            onClick={() => {
                setUserSettings(value => ({...value, active_tool: toolName}))
                recordUiEvent('toolchange', {tool: toolName, penWidth: userSettings.pen_width, eraserWidth: userSettings.eraser_width})
            }} />
        <div className={styles.detail}>
            {toolName === 'pen' ? <span className={styles.size}>ペン {userSettings.pen_width}px</span> :
                <div className={styles.sizeChanger}>
                    {[['small', '小', 50], ['medium', '中', 100], ['large', '大', 200]].map(([size, text, width]) =>
                        <button key={size} type="button" data-active={userSettings.eraser_size === size || undefined}
                            aria-label={`消しゴム ${text}`} aria-pressed={userSettings.eraser_size === size}
                            onClick={() => {
                                setUserSettings(value => ({...value, active_tool: 'eraser', eraser_width: width, eraser_size: size}))
                                recordUiEvent('toolchange', {tool: 'eraser', penWidth: userSettings.pen_width, eraserWidth: width})
                            }}>{text}</button>)}
                </div>}
        </div>
    </div>
}
