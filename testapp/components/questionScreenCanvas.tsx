import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import katex from 'katex'
import { loadScreenInput } from '../util/monitoringVideo'
import { QuestionScreenRenderer, loadScreenAssets, Rect } from '../util/questionScreen'
import { questionList } from '../util/questions'
import { questionScreenshotExists, questionScreenshotUrl } from '../util/questionScreenshot'
import styles from '../styles/CognitiveLoad.module.css'

type Overlay = { rect: Rect; scale: number; blocks: string[] } | null

// 問題文中の$$...$$をKaTeXのHTMLに置き換える(components/question.tsxのInlineTexと同じ変換)。
function renderSentenceHtml(sentence: string): string {
    return sentence.replace(/\$\$(.*?)\$\$/g, (_, tex) => tex ? katex.renderToString(tex, { throwOnError: false }) : '')
}

// 解答終了時点の問題画面を、表示幅に合わせて縮小して表示する。
// 解答終了時に撮影したスクリーンショット(util/questionScreenshot.ts、画面そのもの)があれば
// それをそのまま使い、無い場合(撮影前に記録された古いデータ等)だけ、筆跡・記録データから
// 再現して描画する(モニタリング動画と同じ描画。問題文はKaTeXをDOMで重ねて表示する)。
export default function QuestionScreenCanvas({ userNumber, qNumber, position }: {
    userNumber: string; qNumber: number; position: number | null
}) {
    const wrapperRef = useRef<HTMLDivElement>(null)
    const canvasRef = useRef<HTMLCanvasElement>(null)
    const contentRef = useRef<HTMLDivElement>(null)
    const [error, setError] = useState('')
    const [aspect, setAspect] = useState(1280 / 800)
    const [overlay, setOverlay] = useState<Overlay>(null)
    const [fit, setFit] = useState(1)
    const [screenshotUrl, setScreenshotUrl] = useState<string | null>(null)
    const [screenshotChecked, setScreenshotChecked] = useState(false)

    // まずは撮影済みのスクリーンショットがあるかを確認する。
    useEffect(() => {
        let cancelled = false
        setScreenshotChecked(false)
        setScreenshotUrl(null)
        setError('')
        questionScreenshotExists(userNumber, qNumber).then(exists => {
            if (cancelled) return
            setScreenshotUrl(exists ? questionScreenshotUrl(userNumber, qNumber) : null)
            setScreenshotChecked(true)
        })
        return () => { cancelled = true }
    }, [userNumber, qNumber])

    // スクリーンショットが無い場合のみ、筆跡等から再現して描画する。
    useEffect(() => {
        if (!screenshotChecked || screenshotUrl) return
        let cancelled = false
        let observer: ResizeObserver | null = null
        setError('')
        setOverlay(null)
        async function render() {
            try {
                const { input, duration } = await loadScreenInput(userNumber, qNumber, false)
                const assets = await loadScreenAssets(qNumber)
                if (cancelled || !wrapperRef.current || !canvasRef.current) return
                const screenInput = { ...input, position: input.position ?? position }
                setAspect(input.viewport.width / input.viewport.height)
                const question = questionList().find(q => Number(q.number) === qNumber)
                const sentenceBlocks = assets.questionImage ? null
                    : (question?.contents || []).filter(c => c.mode !== 'image').map(c => renderSentenceHtml(c.sentence))
                const draw = () => {
                    const wrapper = wrapperRef.current
                    const canvas = canvasRef.current
                    if (!wrapper || !canvas) return
                    const ratio = Math.max(1, window.devicePixelRatio || 1)
                    const { width, height } = QuestionScreenRenderer.outputSize(
                        input.viewport, Math.max(1, wrapper.clientWidth * ratio), Number.MAX_SAFE_INTEGER, false)
                    canvas.width = width
                    canvas.height = height
                    const context = canvas.getContext('2d')
                    if (!context) return
                    const renderer = new QuestionScreenRenderer(screenInput, assets, width, height, { renderSentenceText: !sentenceBlocks })
                    renderer.draw(context, Infinity, { elapsedMs: duration })
                    if (sentenceBlocks) {
                        const cssScale = Math.max(1, wrapper.clientWidth) / input.viewport.width
                        setOverlay({ rect: renderer.sentenceRect, scale: cssScale, blocks: sentenceBlocks })
                    }
                }
                draw()
                observer = new ResizeObserver(draw)
                observer.observe(wrapperRef.current)
            } catch (e) {
                if (!cancelled) setError(e.message || '問題画面を表示できませんでした。')
            }
        }
        render()
        return () => { cancelled = true; observer?.disconnect() }
    }, [userNumber, qNumber, position, screenshotChecked, screenshotUrl])

    // 問題文が枠の高さに収まらない場合、はみ出さないようさらに縮小する。
    // transformによる拡大縮小はレイアウト上の高さ(offsetHeight)に影響しないため、
    // 等倍で測った自然な高さと、枠の高さから必要な縮小率を求められる。
    useLayoutEffect(() => {
        if (!overlay || !contentRef.current) { setFit(1); return }
        const available = overlay.rect.height - 12
        const natural = contentRef.current.offsetHeight
        setFit(natural > available && natural > 0 ? Math.max(0.01, available / natural) : 1)
    }, [overlay])

    return <div ref={wrapperRef} className={styles.screen} style={{ aspectRatio: String(aspect) }}>
        {screenshotUrl ? (
            <img src={screenshotUrl} alt="解答した問題画面" style={{ display: 'block', width: '100%', height: '100%', objectFit: 'contain' }}
                onLoad={e => {
                    const img = e.currentTarget
                    if (img.naturalWidth && img.naturalHeight) setAspect(img.naturalWidth / img.naturalHeight)
                }}
                onError={() => setError('問題画面の画像を表示できませんでした。')} />
        ) : error ? <p role="alert" className={styles.error}>{error}</p> : screenshotChecked ? <>
            <canvas ref={canvasRef} role="img" aria-label="解答した問題画面" />
            {overlay && <div style={{
                position: 'absolute', left: overlay.rect.x * overlay.scale, top: overlay.rect.y * overlay.scale,
                width: overlay.rect.width * overlay.scale, height: overlay.rect.height * overlay.scale,
                borderRadius: 8 * overlay.scale, overflow: 'hidden', pointerEvents: 'none'
            }}>
                <div ref={contentRef} style={{
                    position: 'absolute', left: 6 * overlay.scale, top: 6 * overlay.scale,
                    width: overlay.rect.width - 12, transform: `scale(${overlay.scale * fit})`, transformOrigin: 'top left',
                    fontFamily: "'Yu Gothic', 'Hiragino Kaku Gothic ProN', sans-serif", fontWeight: 500, color: '#173e34', textAlign: 'left'
                }}>
                    {overlay.blocks.map((html, i) => <span key={i} style={{ display: 'block', padding: '.2rem 0' }} dangerouslySetInnerHTML={{ __html: html }} />)}
                </div>
            </div>}
        </> : null}
    </div>
}
