import QuestionImage from './questionImage'
import React, { useEffect, useRef, useState } from 'react'
import { Tex, InlineTex } from 'react-tex'

import styles from '../styles/Question.module.css'

export default function Question({ data }) {
    return (
        <div className={styles.sentence}>
            {
                data.contents.map((content, i) => {
                    if(content.mode == 'image') {
                        return <QuestionImage key={`c-${i}`} src={content.sentence} alt="問題文" />
                    } else if(content.mode == 'inline') {
                        return <InlineTex key = {`c-${i}`} texContent={content.sentence}/>
                    } else {
                        return <Tex key = {`c-${i}`} texContent={content.sentence}/>
                    }
                })
            }
        </div>
    )
}