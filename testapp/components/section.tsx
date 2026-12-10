import React, { useEffect, useRef, useState, useContext } from 'react'

import styles from '../styles/Questionnaire.module.css'

export let sectionList = [{start: '', end: ''}]

export default function Section({}) {
    useEffect(() => {
        
    }, [])

    return (
        <section>
            <div className={styles.frame}>
                <h3>フレーム</h3>
                <div onChange={(e) => changeSection(e)}>
                    <div className={styles.start}>
                        <input type="number" />
                        の
                        <select name="example">
                            <option>始め</option>
                            <option>終わり</option>
                        </select>
                    </div>
                    から
                    <div className={styles.end}>
                        <input type="number" />
                        の
                        <select name="example">
                            <option>始め</option>
                            <option>終わり</option>
                        </select>
                    </div>
                </div>
            </div>
            <div className={styles.condition}>
                <h3>状態</h3>
                <div>
                    <label>
                        <input type="radio" name="radios" value="" />
                        <span className={styles.outside}>
                            <span className={styles.inside}>
                            </span>
                        </span>
                        <span>目的のある式変形</span>
                    </label>
                    <label>
                        <input type="radio" name="radios" value="" />
                        <span className={styles.outside}>
                            <span className={styles.inside}>
                            </span>
                        </span>
                        <span>目的の乏しい式変形</span>
                    </label>
                    <label>
                        <input type="radio" name="radios" value="" />
                        <span className={styles.outside}>
                            <span className={styles.inside}>
                            </span>
                        </span>
                        <span>活性的な解法の探索</span>
                    </label>
                    <label>
                        <input type="radio" name="radios" value="" />
                        <span className={styles.outside}>
                            <span className={styles.inside}>
                            </span>
                        </span>
                        <span>非活性的な解法の探索</span>
                    </label>
                    <label>
                        <input type="radio" name="radios" value="" />
                        <span className={styles.outside}>
                            <span className={styles.inside}>
                            </span>
                        </span>
                        <span>問題文の読み取り</span>
                    </label>
                    <label>
                        <input type="radio" name="radios" value="" />
                        <span className={styles.outside}>
                            <span className={styles.inside}>
                            </span>
                        </span>
                        <span>見直し</span>
                    </label>
                </div>
            </div>
            <div className={styles.additional}>
                <h3>補足</h3>
                <textarea name="" id=""></textarea>
            </div>
        </section>
    )
}

function changeSection(e) {
    console.log(e.currentTarget)
}

export function addSection() {
    sectionList.push({start: '', end: ''})
}