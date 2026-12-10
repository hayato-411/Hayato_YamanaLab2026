import React, { useEffect, useRef, useState } from 'react'
import { Tex, InlineTex } from 'react-tex'

import styles from '../styles/Tutorial.module.css'

export default function Nav({ pageNumber }) {
    return (
        <nav>
            <ol>
                <li className={pageNumber == 1 ? styles.active : ''}>
                    <span>STEP1</span>
                    <h3>本実験について</h3>
                </li>
                <li className={pageNumber == 2 ? styles.active : ''}>
                    <span>STEP2</span>
                    <h3>アイトラッカーのキャリブレーション</h3>
                </li>
                <li className={pageNumber == 3 ? styles.active : ''}>
                    <span>STEP3</span>
                    <h3>ペンタブレットの使用方法</h3>
                </li>
                <li className={pageNumber == 4 ? styles.active : ''}>
                    <span>STEP4</span>
                    <h3>問題のチュートリアル</h3>
                </li>
                <li className={pageNumber == 5 ? styles.active : ''}>
                    <span>STEP5</span>
                    <h3>本番</h3>
                </li>
                <li className={pageNumber == 6 ? styles.active : ''}>
                    <span>STEP6</span>
                    <h3>アンケート</h3>
                </li>
                <li className={pageNumber == 7 ? styles.active : ''}>
                    <span>STEP7</span>
                    <h3>終了</h3>
                </li>
            </ol>
        </nav>
    )
}