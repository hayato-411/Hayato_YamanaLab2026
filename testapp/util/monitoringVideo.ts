import { apiFetch } from './api'
import { Muxer, ArrayBufferTarget } from 'mp4-muxer'
import { QuestionScreenRenderer, loadScreenAssets, type ScreenInput, type StrokeSample, type Rect } from './questionScreen'

type GazeRow = { timestamp: number | null; left_x: number | null; left_y: number | null; right_x: number | null; right_y: number | null }
type Basic = { userNumber: string; qNumber: number; start: number; end?: number; position?: number }

export type LoadedScreen = { input: ScreenInput; duration: number }

// 動画は実際の解答時間と同じ長さ(等速)で書き出す。
// 実時間を待つのではなく、動画上の時刻を指定してフレームを順に符号化するため、
// 生成自体は再生時間よりずっと短く済む。
const VIDEO_FPS = 12
// H.264のレベル上限・生成時間に収まるよう、動画の解像度はこの範囲に縮小する。
const MAX_VIDEO_WIDTH = 1440
const MAX_VIDEO_HEIGHT = 900
// QuickTime Player・Safariで再生できるよう、H.264/MP4で書き出す。
const AVC_CODECS = ['avc1.640032', 'avc1.4d0032', 'avc1.42003d', 'avc1.42001f']

function average(a: number | null, b: number | null): number | null {
    if (a != null && b != null) return (a + b) / 2
    if (a != null) return a
    if (b != null) return b
    return null
}

export function monitoringVideoUrl(userNumber: string, qNumber: string | number): string {
    return `/api/video/file?userNumber=${encodeURIComponent(userNumber)}&qNumber=${qNumber}`
}

export async function monitoringVideoExists(userNumber: string, qNumber: string | number): Promise<boolean> {
    try {
        const response = await fetch(monitoringVideoUrl(userNumber, qNumber), { method: 'HEAD' })
        return response.ok
    } catch (_) {
        return false
    }
}

// 問題画面の再現に必要な記録(筆跡・視線・記録時刻・出題順)を読み込む。
export async function loadScreenInput(userNumber: string, qNumber: string | number, withGaze = true): Promise<LoadedScreen> {
    const body = JSON.stringify({ userNumber, qNumber: Number(qNumber) })
    let basic: Basic | null = null
    let strokes: StrokeSample[] = []
    let gaze: GazeRow[] = []
    try {
        const response = await apiFetch('/backend/api/basicdata', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body })
        basic = await response.json()
    } catch (_) { /* 記録時刻がなくても、筆跡・視線から動画の長さを推定できる */ }
    try {
        const response = await apiFetch('/backend/api/strokedata', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body })
        strokes = await response.json()
    } catch (_) { /* 筆跡データなし */ }
    if (withGaze) {
        try {
            const response = await apiFetch('/backend/api/gazedata', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body })
            gaze = await response.json()
        } catch (_) { /* 視線データなし */ }
    }

    if (!basic && strokes.length === 0 && gaze.length === 0) {
        throw new Error('この問題の記録データが見つかりません。')
    }

    const strokeTimes = strokes.map(s => s.time)
    const gazeTimesMs = gaze.filter(row => row.timestamp != null).map(row => (row.timestamp as number) * 1000)
    const allTimes = [...strokeTimes, ...gazeTimesMs]
    const base = basic?.start ?? (allTimes.length > 0 ? Math.min(...allTimes) : 0)
    const end = basic?.end ?? (allTimes.length > 0 ? Math.max(...allTimes) : base + 1000)
    const duration = Math.max(1000, end - base)

    const rectsById: Record<string, Rect> = {}
    let viewport = { width: 1280, height: 800 }
    for (const sample of strokes) {
        if (sample.canvasRect) rectsById[String(sample.canvasId)] = sample.canvasRect
        if (sample.viewport) viewport = sample.viewport
    }

    const strokesRel = strokes
        .map(sample => ({ ...sample, rel: sample.time - base }))
        .sort((a, b) => a.rel - b.rel)

    const gazePoints = gaze
        .filter(row => row.timestamp != null)
        .map(row => ({
            rel: (row.timestamp as number) * 1000 - base,
            x: average(row.left_x, row.right_x),
            y: average(row.left_y, row.right_y)
        }))
        .filter(point => point.x != null && point.y != null)
        .sort((a, b) => a.rel - b.rel) as { rel: number; x: number; y: number }[]

    return {
        duration,
        input: { qNumber: Number(qNumber), position: basic?.position ?? null, viewport, rectsById, strokes: strokesRel, gazePoints }
    }
}

async function pickEncoderConfig(width: number, height: number): Promise<VideoEncoderConfig> {
    for (const codec of AVC_CODECS) {
        const config: VideoEncoderConfig = { codec, width, height, bitrate: 1_500_000, framerate: VIDEO_FPS, avc: { format: 'avc' } } as VideoEncoderConfig
        try {
            const support = await VideoEncoder.isConfigSupported(config)
            if (support.supported) return config
        } catch (_) { /* 次の候補を試す */ }
    }
    throw new Error('お使いのブラウザはMP4動画の書き出しに対応していません。Google ChromeまたはSafariの最新版でお試しください。')
}

async function recordScreen(loaded: LoadedScreen, onProgress?: (ratio: number) => void): Promise<Blob> {
    if (typeof document === 'undefined' || typeof VideoEncoder === 'undefined' || typeof VideoFrame === 'undefined') {
        throw new Error('お使いのブラウザはMP4動画の書き出しに対応していません。Google ChromeまたはSafariの最新版でお試しください。')
    }
    const { input, duration } = loaded
    const assets = await loadScreenAssets(input.qNumber)
    // H.264は幅・高さが偶数である必要がある。
    const { width, height } = QuestionScreenRenderer.outputSize(input.viewport, MAX_VIDEO_WIDTH, MAX_VIDEO_HEIGHT, true)
    const canvas = document.createElement('canvas')
    canvas.width = width
    canvas.height = height
    const context = canvas.getContext('2d')
    if (!context) throw new Error('動画の書き出しに失敗しました。')
    const renderer = new QuestionScreenRenderer(input, assets, width, height)

    const config = await pickEncoderConfig(width, height)
    const muxer = new Muxer({
        target: new ArrayBufferTarget(),
        video: { codec: 'avc', width, height, frameRate: VIDEO_FPS },
        fastStart: 'in-memory',
        firstTimestampBehavior: 'offset'
    })
    let encoderError: Error | null = null
    const encoder = new VideoEncoder({
        output: (chunk, meta) => muxer.addVideoChunk(chunk, meta),
        error: error => { encoderError = error }
    })
    encoder.configure(config)

    // 動画上の時刻(タイムスタンプ)を指定して、実際の経過時間どおりにフレームを符号化する。
    const totalFrames = Math.max(2, Math.ceil(duration / 1000 * VIDEO_FPS) + 1)
    for (let i = 0; i < totalFrames; i++) {
        if (encoderError) throw encoderError
        const time = i === totalFrames - 1 ? duration : Math.min(duration, i * 1000 / VIDEO_FPS)
        renderer.draw(context, time, { overlay: true })
        const frame = new VideoFrame(canvas, { timestamp: Math.round(i * 1_000_000 / VIDEO_FPS), duration: Math.round(1_000_000 / VIDEO_FPS) })
        encoder.encode(frame, { keyFrame: i % (VIDEO_FPS * 5) === 0 })
        frame.close()
        // エンコーダーに未処理のフレームがたまりすぎないようにしつつ、画面操作を止めない。
        if (encoder.encodeQueueSize > 12) {
            while (encoder.encodeQueueSize > 4) await new Promise(resolve => setTimeout(resolve, 0))
        }
        if (i % 24 === 0) {
            onProgress?.(i / totalFrames)
            await new Promise(resolve => setTimeout(resolve, 0))
        }
    }
    await encoder.flush()
    if (encoderError) throw encoderError
    encoder.close()
    muxer.finalize()
    onProgress?.(1)
    return new Blob([muxer.target.buffer], { type: 'video/mp4' })
}

async function uploadVideo(userNumber: string, qNumber: string | number, blob: Blob) {
    const response = await fetch(`/api/video/writeData?userNumber=${encodeURIComponent(userNumber)}&qNumber=${qNumber}`, {
        method: 'POST',
        headers: { 'Content-Type': 'video/mp4' },
        body: blob
    })
    if (!response.ok) {
        const body = await response.json().catch(() => ({}))
        throw new Error(body.message || '動画の保存に失敗しました。')
    }
}

// すでに保存済みの動画があればそのURLを返し、なければ問題画面・視線運動・筆記データから
// 生成してサーバーに保存したうえでURLを返す。
export async function ensureMonitoringVideo(userNumber: string, qNumber: string | number, onProgress?: (ratio: number) => void): Promise<string> {
    if (await monitoringVideoExists(userNumber, qNumber)) {
        return monitoringVideoUrl(userNumber, qNumber)
    }
    const loaded = await loadScreenInput(userNumber, qNumber)
    const blob = await recordScreen(loaded, onProgress)
    await uploadVideo(userNumber, qNumber, blob)
    return `${monitoringVideoUrl(userNumber, qNumber)}&t=${Date.now()}`
}
