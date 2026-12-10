import Head from 'next/head'
import { useRouter } from 'next/router'
import { useEffect, useRef, useState } from 'react'
import NavigationButton from '../../components/navigationButton'
import { ensureMonitoringVideo } from '../../util/monitoringVideo'
import styles from '../../styles/Replay.module.css'

const SEGMENT_SECONDS = 10

function formatQuestion(qNumber: string) {
    return qNumber === '0' ? '練習問題' : `大問${qNumber}`
}

function formatTime(seconds: number) {
    const m = Math.floor(seconds / 60)
    const s = Math.floor(seconds % 60)
    return `${m}:${String(s).padStart(2, '0')}`
}

export default function Replay() {
    const router = useRouter()
    const userNumber = Array.isArray(router.query.userNumber) ? router.query.userNumber[0] : router.query.userNumber
    const qNumber = Array.isArray(router.query.qNumber) ? router.query.qNumber[0] : router.query.qNumber

    const [loading, setLoading] = useState(true)
    const [progress, setProgress] = useState('動画を確認しています…')
    const [error, setError] = useState('')
    const [videoUrl, setVideoUrl] = useState('')
    const [duration, setDuration] = useState(0)
    const [currentSegment, setCurrentSegment] = useState(-1)

    const videoRef = useRef<HTMLVideoElement>(null)
    // 区間ボタンで再生したときだけ、その区間の終わりで自動停止させるための境界時刻(秒)。
    const segmentEndRef = useRef<number | null>(null)

    useEffect(() => {
        if (!router.isReady) return
        if (!userNumber || !qNumber) {
            setError('被験者IDまたは問題番号が指定されていません。')
            setLoading(false)
            return
        }
        let cancelled = false
        async function load() {
            setLoading(true); setError('')
            setProgress('モニタリング動画を準備しています…（初回はデータから生成するため時間がかかります）')
            try {
                const url = await ensureMonitoringVideo(userNumber, qNumber, ratio => {
                    if (!cancelled) setProgress(`モニタリング動画を生成しています…（${Math.floor(ratio * 100)}%）`)
                })
                if (!cancelled) setVideoUrl(url)
            } catch (e) {
                if (!cancelled) setError(e.message || '動画の準備に失敗しました。')
            } finally {
                if (!cancelled) setLoading(false)
            }
        }
        load()
        return () => { cancelled = true }
    }, [router.isReady, userNumber, qNumber])

    useEffect(() => {
        setDuration(0)
        setCurrentSegment(-1)
        segmentEndRef.current = null
    }, [videoUrl])

    function handleLoadedMetadata() {
        if (videoRef.current) setDuration(videoRef.current.duration)
    }

    function handleTimeUpdate() {
        const video = videoRef.current
        if (!video) return
        if (segmentEndRef.current !== null && video.currentTime >= segmentEndRef.current) {
            video.pause()
            segmentEndRef.current = null
        }
        setCurrentSegment(Math.floor(video.currentTime / SEGMENT_SECONDS))
    }

    function playSegment(index: number) {
        const video = videoRef.current
        if (!video) return
        const start = index * SEGMENT_SECONDS
        segmentEndRef.current = Math.min(start + SEGMENT_SECONDS, duration)
        video.currentTime = start
        setCurrentSegment(index)
        video.play()
    }

    const segmentCount = duration > 0 ? Math.ceil(duration / SEGMENT_SECONDS) : 0

    return (
        <div className={styles.page}>
            <Head>
                <title>解答動画</title>
            </Head>

            <div className={styles.top}>
                <NavigationButton to={'/records'}>← 一覧に戻る</NavigationButton>
                {userNumber && qNumber && (
                    <span className={styles.title}>被験者 {userNumber} ／ {formatQuestion(String(qNumber))}</span>
                )}
            </div>

            {loading && <p className={styles.loading}>{progress}</p>}
            {error && <p role="alert" className="navigation-error">{error}</p>}

            {!loading && !error && videoUrl && (
                <div className={styles.stage}>
                    <video
                        ref={videoRef}
                        src={videoUrl}
                        controls
                        autoPlay
                        playsInline
                        style={{ width: '100%', height: 'auto', background: '#000' }}
                        onLoadedMetadata={handleLoadedMetadata}
                        onTimeUpdate={handleTimeUpdate}
                    />
                </div>
            )}

            {!loading && !error && videoUrl && segmentCount > 0 && (
                <div className={styles.segments}>
                    <span className={styles.segmentsLabel}>{SEGMENT_SECONDS}秒ごとに再生:</span>
                    {Array.from({ length: segmentCount }, (_, i) => {
                        const start = i * SEGMENT_SECONDS
                        const end = Math.min(start + SEGMENT_SECONDS, duration)
                        return (
                            <button
                                key={i}
                                type="button"
                                className={currentSegment === i ? styles.segmentActive : styles.segment}
                                onClick={() => playSegment(i)}
                            >
                                {formatTime(start)}–{formatTime(end)}
                            </button>
                        )
                    })}
                </div>
            )}

            <p className={styles.legend}>
                この動画は、問題画面での解答中の様子を実際の経過時間どおりに再生したものです（赤い点：視線位置（左右の平均）、青い円：ペン先、灰色の円：消しゴム）。
            </p>
        </div>
    )
}
