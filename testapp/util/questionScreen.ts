import bounds from './questionImageBounds.json'
import { questionList } from './questions'
import { getTimeLimit } from './timeLimit'

// 問題画面(pages/question/[number].tsx, styles/Question.module.css)をcanvasに再現する。
// モニタリング動画とアンケート画面左側の問題画面の表示で共通して使う。

export type StrokeSample = {
    time: number; canvasId: string | number; type: string; x: number; y: number
    drawing?: boolean; pressure?: number; tool?: string; penWidth?: number; eraserWidth?: number
    canvasRect?: { x: number; y: number; width: number; height: number }
    viewport?: { width: number; height: number }
}
export type Rect = { x: number; y: number; width: number; height: number }
export type ScreenStroke = StrokeSample & { rel: number }

export type ScreenInput = {
    qNumber: number
    // 本番問題の出題順での何問目か(練習問題はnull)
    position: number | null
    viewport: { width: number; height: number }
    rectsById: Record<string, Rect>
    strokes: ScreenStroke[]
    // 視線位置(0〜1の画面内割合)。指定したときだけ動画用に描き足す
    gazePoints?: { rel: number; x: number; y: number }[]
}

export type Assets = {
    questionImage: HTMLImageElement | null
    diagram: HTMLImageElement | null
    pen: HTMLImageElement | null
    eraser: HTMLImageElement | null
}

const HEADER_HEIGHT = 72
const HEADER_CONTENT = HEADER_HEIGHT - 1
const PANEL_TOP = 80
const CALC_TOP_BAR = 40
const DIAGRAM_HEIGHT = 260
const FONT = "'Yu Gothic', 'Hiragino Kaku Gothic ProN', sans-serif"
const DEFAULT_PEN_WIDTH = 1.25
const DEFAULT_ERASER_WIDTH = 100
const ERASER_SIZES: [number, string][] = [[50, '小'], [100, '中'], [200, '大']]

function loadImage(src: string): Promise<HTMLImageElement | null> {
    return new Promise(resolve => {
        const image = new Image()
        image.onload = () => resolve(image)
        image.onerror = () => resolve(null)
        image.src = src
    })
}

export async function loadScreenAssets(qNumber: number): Promise<Assets> {
    const question = questionList().find(q => Number(q.number) === qNumber)
    // 本番問題(1〜10)は、問題画面と同じ見た目(フォント・組版)で表示するため、
    // 問題文の画像(testapp/public/initialData/img/Q{n}.png、questionImageBounds.jsonでクロップ)を使う。
    // 練習問題(qNumber===0)は対応する画像がないため、従来どおりKaTeXのDOM描画を使う。
    const hasQuestionImage = qNumber !== 0
    const [questionImage, diagram, pen, eraser] = await Promise.all([
        hasQuestionImage ? loadImage(`/initialData/img/Q${qNumber}.png`) : Promise.resolve(null),
        question?.diagram ? loadImage(question.diagram) : Promise.resolve(null),
        loadImage('/icon/pen.svg'),
        loadImage('/icon/eraser.svg')
    ])
    return { questionImage, diagram, pen, eraser }
}

type Layout = {
    viewport: { width: number; height: number }
    sentence: Rect
    calcBox: Rect
    calc: Rect
    answer: Rect
}

// 記録された各書き込み欄の位置を優先し、なければ画面寸法から問題画面と同じ配置を計算する。
function buildLayout(input: ScreenInput): Layout {
    const { width: vw, height: vh } = input.viewport
    const answer = input.rectsById['1'] || { x: vw * 0.34, y: PANEL_TOP, width: Math.round(vw * 0.66), height: vh - 88 }
    let calc = input.rectsById['0']
    if (!calc) {
        const crop = (bounds as Record<string, { width: number; height: number }>)[String(input.qNumber)]
        const width = Math.round(vw * 0.34 - 12)
        const sentenceHeight = 12 + (crop ? (width - 12) * crop.height / crop.width : 150)
        const calcTop = PANEL_TOP + sentenceHeight + 8
        calc = { x: 6, y: calcTop + CALC_TOP_BAR, width, height: Math.max(1, vh - 14 - calcTop - CALC_TOP_BAR) }
    }
    const calcBox = { x: calc.x, y: calc.y - CALC_TOP_BAR, width: calc.width, height: calc.height + CALC_TOP_BAR }
    const sentence = { x: calc.x, y: PANEL_TOP, width: calc.width, height: Math.max(20, calcBox.y - 8 - PANEL_TOP) }
    return { viewport: input.viewport, sentence, calcBox, calc, answer }
}

function roundedRect(context: CanvasRenderingContext2D, x: number, y: number, width: number, height: number, radius: number) {
    const r = Math.min(radius, width / 2, height / 2)
    context.beginPath()
    context.moveTo(x + r, y)
    context.arcTo(x + width, y, x + width, y + height, r)
    context.arcTo(x + width, y + height, x, y + height, r)
    context.arcTo(x, y + height, x, y, r)
    context.arcTo(x, y, x + width, y, r)
    context.closePath()
}

// CSSのbox-shadow: 0 2px 2px 2px rgba(0,0,0,.05) 相当
function shadowedBox(context: CanvasRenderingContext2D, x: number, y: number, size: number, fill: string, shadow: boolean) {
    if (shadow) {
        context.fillStyle = 'rgba(0, 0, 0, 0.05)'
        roundedRect(context, x - 2, y, size + 4, size + 4, 5.2)
        context.fill()
    }
    context.fillStyle = fill
    roundedRect(context, x, y, size, size, 3.2)
    context.fill()
}

function fullWidthDigits(value: string): string {
    return value.replace(/[0-9]/g, c => String.fromCharCode(c.charCodeAt(0) + 0xFEE0))
}

const SUPERSCRIPTS: Record<string, string> = { '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴', '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹', '-': '⁻' }
const SUBSCRIPTS: Record<string, string> = { '0': '₀', '1': '₁', '2': '₂', '3': '₃', '4': '₄', '5': '₅', '6': '₆', '7': '₇', '8': '₈', '9': '₉', '-': '₋' }
function toScriptDigits(map: Record<string, string>, value: string): string {
    return value.replace(/[-0-9]/g, c => map[c] ?? c)
}

// 各問題の文章に含まれるTeX($$...$$)を、canvasに描ける文字列にする。問題文で使われている
// 範囲のコマンド(分数、ルート、不等号、ギリシャ文字、添字など)を平文に変換し、
// 対応していないコマンドが残っても「\」付きの生のTeXがそのまま表示されない(文字化けして
// 見える)ことがないよう、最後にバックスラッシュと波括弧を取り除く。
function texToPlain(text: string): string {
    return text
        .replace(/\$\$/g, ' ')
        .replace(/\\(?=\s)/g, '') // \ (制御スペース)
        .replace(/\\frac\{([^{}]*)\}\{([^{}]*)\}/g, (_, num, den) => `${num}/${den}`)
        .replace(/\\sqrt\{([^{}]*)\}/g, (_, inner) => `√(${inner})`)
        .replace(/\^\{(-?[0-9]+)\}/g, (_, digits) => toScriptDigits(SUPERSCRIPTS, digits))
        .replace(/\^(-?[0-9])/g, (_, digit) => toScriptDigits(SUPERSCRIPTS, digit))
        .replace(/_\{(-?[0-9]+)\}/g, (_, digits) => toScriptDigits(SUBSCRIPTS, digits))
        .replace(/_(-?[0-9])/g, (_, digit) => toScriptDigits(SUBSCRIPTS, digit))
        .replace(/\\triangle/g, '△')
        .replace(/\\angle/g, '∠')
        .replace(/\\parallel/g, '∥')
        .replace(/\\perp/g, '⊥')
        .replace(/\\ell/g, 'ℓ')
        .replace(/\\pi/g, 'π')
        .replace(/\\infty/g, '∞')
        .replace(/\\le/g, '≤')
        .replace(/\\ge/g, '≥')
        .replace(/\\neq/g, '≠')
        .replace(/\\pm/g, '±')
        .replace(/\\times/g, '×')
        .replace(/\\cdot/g, '·')
        .replace(/\\(,|;|quad|qquad)/g, ' ')
        .replace(/-/g, '−')
        .replace(/\\([a-zA-Z]+)/g, '$1') // その他未対応のコマンドは\を外してそのまま表示する
        .replace(/[{}]/g, '')
        .replace(/\s+/g, ' ')
        .trim()
}

function wrapText(context: CanvasRenderingContext2D, text: string, maxWidth: number): string[] {
    const lines: string[] = []
    let line = ''
    for (const char of text) {
        if (context.measureText(line + char).width > maxWidth && line) { lines.push(line); line = char } else line += char
    }
    if (line) lines.push(line)
    return lines
}

type Segment = {
    canvasId: string; from: { x: number; y: number }; to: { x: number; y: number }
    tool: string; penWidth: number; eraserWidth: number
}

export class QuestionScreenRenderer {
    private layout: Layout
    private base: HTMLCanvasElement
    private strokeLayer: HTMLCanvasElement
    private sx: number
    private sy: number
    private nextIndex = 0
    private previous: Record<string, { x: number; y: number } | null> = {}
    private tool = 'pen'
    private penWidth = DEFAULT_PEN_WIDTH
    private eraserWidth = DEFAULT_ERASER_WIDTH
    private pointer: { x: number; y: number } | null = null
    private gazeIndex = -1
    // 取り消し/やり直しを再現するため、描いたストロークを線分ごとに保持する。
    private strokeSegments: Segment[][] = []
    private applied: number[] = []
    private redoable: number[] = []
    private currentStroke: Segment[] | null = null
    private hasHover: boolean

    constructor(private input: ScreenInput, private assets: Assets, public readonly width: number, public readonly height: number,
        // renderSentenceText: false にすると、問題文の描画(後述のtexToPlainによる簡易描画)を省略する。
        // アンケート画面では、実際の問題画面と同じKaTeX描画をDOMで上に重ねて表示するために使う。
        private options: { renderSentenceText?: boolean } = {}) {
        this.layout = buildLayout(input)
        this.hasHover = input.strokes.some(sample => sample.type === 'hover')
        this.sx = width / input.viewport.width
        this.sy = height / input.viewport.height
        const make = () => { const c = document.createElement('canvas'); c.width = width; c.height = height; return c }
        this.base = make()
        this.strokeLayer = make()
        this.renderBase()
    }

    // 問題文の表示領域(input.viewport基準の座標)。アンケート画面でKaTeX描画を重ねる位置合わせに使う。
    get sentenceRect(): Rect { return this.layout.sentence }

    // 出力先canvasの大きさを、画面の縦横比を保ったまま最大幅・最大高さに収めて決める。
    static outputSize(viewport: { width: number; height: number }, maxWidth: number, maxHeight: number, even: boolean) {
        const scale = Math.min(1, maxWidth / viewport.width, maxHeight / viewport.height)
        const round = even ? (v: number) => Math.max(2, Math.floor(v / 2) * 2) : (v: number) => Math.max(1, Math.round(v))
        return { width: round(viewport.width * scale), height: round(viewport.height * scale) }
    }

    private renderBase() {
        const context = this.base.getContext('2d') as CanvasRenderingContext2D
        context.setTransform(this.sx, 0, 0, this.sy, 0, 0)
        const { width: vw, height: vh } = this.layout.viewport
        const { qNumber } = this.input
        context.fillStyle = '#eaf0e8'
        context.fillRect(0, 0, vw, vh)
        context.fillStyle = '#faf9f3'
        context.fillRect(0, 0, vw, HEADER_HEIGHT)
        context.fillStyle = '#d5ddd3'
        context.fillRect(0, HEADER_CONTENT, vw, 1)

        // 問題文
        const { sentence } = this.layout
        context.fillStyle = '#ffffff'
        roundedRect(context, sentence.x, sentence.y, sentence.width, sentence.height, 8)
        context.fill()
        context.save()
        roundedRect(context, sentence.x, sentence.y, sentence.width, sentence.height, 8)
        context.clip()
        const innerWidth = sentence.width - 12
        const image = this.assets.questionImage
        const crop = (bounds as Record<string, { x: number; y: number; width: number; height: number; sourceWidth: number }>)[String(qNumber)]
        if (image) {
            // 幅だけでなく高さも枠に収まるよう、両方の制約のうち厳しい方に合わせて縮小する。
            const sx0 = crop ? crop.x * (image.naturalWidth / crop.sourceWidth) : 0
            const sy0 = crop ? crop.y * (image.naturalWidth / crop.sourceWidth) : 0
            const sw = crop ? crop.width * (image.naturalWidth / crop.sourceWidth) : image.naturalWidth
            const sh = crop ? crop.height * (image.naturalWidth / crop.sourceWidth) : image.naturalHeight
            const fit = Math.min(innerWidth / sw, (sentence.height - 12) / sh)
            context.drawImage(image, sx0, sy0, sw, sh, sentence.x + 6, sentence.y + 6, sw * fit, sh * fit)
        } else if (this.options.renderSentenceText !== false) {
            // 画像でない問題(練習問題)は、問題画面と同じく各文を1行以上のブロックとして並べる。
            const question = questionList().find(q => Number(q.number) === qNumber)
            context.fillStyle = '#173e34'
            context.font = `500 16px ${FONT}`
            context.textAlign = 'left'
            context.textBaseline = 'top'
            let y = sentence.y + 6 + 3.2
            for (const content of question?.contents || []) {
                for (const line of wrapText(context, texToPlain(content.sentence), innerWidth)) {
                    context.fillText(line, sentence.x + 6, y)
                    y += 27
                }
                y += 6.4
            }
        }
        context.restore()

        // 計算欄
        const { calcBox } = this.layout
        context.fillStyle = '#ffffff'
        roundedRect(context, calcBox.x, calcBox.y, calcBox.width, calcBox.height, 8)
        context.fill()
        context.save()
        roundedRect(context, calcBox.x, calcBox.y, calcBox.width, calcBox.height, 8)
        context.clip()
        context.fillStyle = '#f4f6f1'
        context.fillRect(calcBox.x, calcBox.y, calcBox.width, CALC_TOP_BAR)
        context.fillStyle = '#173e34'
        context.font = `500 14px ${FONT}`
        context.textAlign = 'left'
        context.textBaseline = 'middle'
        context.fillText('計算欄', calcBox.x + 16, calcBox.y + CALC_TOP_BAR / 2)
        if (this.assets.diagram) {
            const box = { x: calcBox.x, y: calcBox.y + CALC_TOP_BAR, width: calcBox.width, height: DIAGRAM_HEIGHT }
            const ratio = Math.min(box.width / this.assets.diagram.naturalWidth, box.height / this.assets.diagram.naturalHeight)
            const w = this.assets.diagram.naturalWidth * ratio
            const h = this.assets.diagram.naturalHeight * ratio
            context.drawImage(this.assets.diagram, box.x + (box.width - w) / 2, box.y + (box.height - h) / 2, w, h)
        }
        context.restore()

        // 解答欄(方眼): CSSのbackground-size 24px / center center と同じ位置に線を引く。
        // 縮小表示でも線が消えないよう、出力上で最低1px以上の太さにする。
        const { answer } = this.layout
        context.fillStyle = '#ffffff'
        roundedRect(context, answer.x, answer.y, answer.width, answer.height, 8)
        context.fill()
        context.save()
        roundedRect(context, answer.x, answer.y, answer.width, answer.height, 8)
        context.clip()
        const lineWidth = Math.max(1, 1 / Math.min(this.sx, this.sy))
        context.fillStyle = lineWidth > 1.5 ? '#e4e4e4' : '#f0f0f0'
        const grid = 24
        const firstX = ((((answer.width - grid) / 2) % grid) + grid + grid - 1) % grid
        const firstY = ((((answer.height - grid) / 2) % grid) + grid + grid - 1) % grid
        for (let x = firstX; x < answer.width; x += grid) context.fillRect(answer.x + x, answer.y, lineWidth, answer.height)
        for (let y = firstY; y < answer.height; y += grid) context.fillRect(answer.x, answer.y + y, answer.width, lineWidth)
        context.restore()
    }

    private rectFor(canvasId: string | number): Rect {
        return String(canvasId) === '0' ? this.layout.calc : this.layout.answer
    }

    private drawSegment(context: CanvasRenderingContext2D, segment: Segment) {
        const rect = this.rectFor(segment.canvasId)
        context.save()
        context.beginPath()
        context.rect(rect.x, rect.y, rect.width, rect.height)
        context.clip()
        context.globalCompositeOperation = segment.tool === 'eraser' ? 'destination-out' : 'source-over'
        context.lineWidth = segment.tool === 'eraser' ? segment.eraserWidth / 2 : segment.penWidth
        context.lineCap = 'round'
        context.strokeStyle = '#111'
        context.beginPath()
        context.moveTo(segment.from.x, segment.from.y)
        context.quadraticCurveTo(segment.from.x, segment.from.y, (segment.from.x + segment.to.x) / 2, (segment.from.y + segment.to.y) / 2)
        context.lineTo(segment.to.x, segment.to.y)
        context.stroke()
        context.restore()
    }

    // 取り消しで残ったストロークだけを、描いた順に描き直す。
    private redrawApplied() {
        const context = this.strokeLayer.getContext('2d') as CanvasRenderingContext2D
        context.setTransform(1, 0, 0, 1, 0, 0)
        context.clearRect(0, 0, this.width, this.height)
        context.setTransform(this.sx, 0, 0, this.sy, 0, 0)
        for (const id of this.applied) for (const segment of this.strokeSegments[id]) this.drawSegment(context, segment)
    }

    private advanceStrokes(time: number) {
        const context = this.strokeLayer.getContext('2d') as CanvasRenderingContext2D
        context.setTransform(this.sx, 0, 0, this.sy, 0, 0)
        const samples = this.input.strokes
        while (this.nextIndex < samples.length && samples[this.nextIndex].rel <= time) {
            const sample = samples[this.nextIndex++]
            if (sample.tool) this.tool = sample.tool
            if (sample.penWidth) this.penWidth = sample.penWidth
            if (sample.eraserWidth) this.eraserWidth = sample.eraserWidth
            if (sample.type === 'toolchange') continue
            if (sample.type === 'undo') {
                const id = this.applied.pop()
                if (id !== undefined) { this.redoable.push(id); this.redrawApplied() }
                continue
            }
            if (sample.type === 'redo') {
                const id = this.redoable.pop()
                if (id !== undefined) {
                    this.applied.push(id)
                    for (const segment of this.strokeSegments[id]) this.drawSegment(context, segment)
                }
                continue
            }
            const rect = this.rectFor(sample.canvasId)
            const gx = rect.x + sample.x
            const gy = rect.y + sample.y
            const key = String(sample.canvasId)
            if (sample.type === 'hover') {
                this.pointer = { x: gx, y: gy }
            } else if (sample.type === 'hoverleave') {
                this.pointer = null
            } else if (sample.type === 'pointerdown') {
                this.previous[key] = { x: gx, y: gy }
                this.pointer = { x: gx, y: gy }
                this.currentStroke = []
                this.strokeSegments.push(this.currentStroke)
                this.applied.push(this.strokeSegments.length - 1)
                this.redoable = []
            } else if (sample.type === 'pointermove' && this.previous[key]) {
                if (sample.drawing || sample.pressure === undefined || sample.pressure > 0) {
                    const segment: Segment = {
                        canvasId: key, from: this.previous[key] as { x: number; y: number }, to: { x: gx, y: gy },
                        tool: sample.tool || 'pen', penWidth: sample.penWidth || 2, eraserWidth: sample.eraserWidth || 100
                    }
                    if (!this.currentStroke) { this.currentStroke = []; this.strokeSegments.push(this.currentStroke); this.applied.push(this.strokeSegments.length - 1) }
                    this.currentStroke.push(segment)
                    this.drawSegment(context, segment)
                }
                this.previous[key] = { x: gx, y: gy }
                this.pointer = { x: gx, y: gy }
            } else if (['pointerup', 'pointercancel', 'pointerleave'].includes(sample.type)) {
                this.previous[key] = null
                this.currentStroke = null
                if (!this.hasHover) this.pointer = null
            }
        }
    }

    private drawHeader(context: CanvasRenderingContext2D, elapsedMs: number) {
        const { width: vw } = this.layout.viewport
        const { qNumber, position } = this.input
        const middle = HEADER_CONTENT / 2
        context.fillStyle = '#173e34'

        // 左: 問題番号・(何問目)・残り時間
        context.textBaseline = 'middle'
        context.textAlign = 'left'
        context.font = `500 20.8px ${FONT}`
        const title = `問題${fullWidthDigits(String(qNumber))}`
        context.fillText(title, 11.2, middle)
        if (position !== null) {
            const titleWidth = context.measureText(title).width
            context.fillStyle = '#666'
            context.font = `500 16px ${FONT}`
            context.fillText(`(${position}/10)`, 11.2 + titleWidth + 6.4, middle)
            context.fillStyle = '#173e34'
        }
        const remaining = Math.max(0, getTimeLimit(qNumber) - Math.floor(elapsedMs / 1000))
        const timeText = `${String(Math.floor(remaining / 60)).padStart(2, '0')}:${String(remaining % 60).padStart(2, '0')}`
        context.textAlign = 'right'
        context.font = `500 20.8px ${FONT}`
        const timeRight = vw * 0.34 - 11.2
        context.fillText(timeText, timeRight, middle)
        const timeWidth = context.measureText(timeText).width
        context.font = `500 16px ${FONT}`
        context.fillText('残り', timeRight - timeWidth, middle + 1)

        // 右: 戻る/進む・ペン/消しゴム・次へ(終了する)ボタンの位置(space-between)
        const nextLabel = this.isLastQuestion() ? '終了する' : '次の問題へ'
        context.font = `500 16px ${FONT}`
        const nextWidth = context.measureText(nextLabel).width + 64
        const historyWidth = 28.8 * 2 + 9.6
        const toolsWidth = 28.8 + 16 + 104
        const rightStart = vw * 0.34
        const free = vw * 0.66 - 14 - (16 + historyWidth + 16 + toolsWidth + nextWidth)
        const gap = Math.max(0, free / 2)
        const historyX = rightStart + 16
        const toolsX = rightStart + 16 + historyWidth + gap + 16
        const nextX = vw - 14 - nextWidth

        // 戻る/進む
        const historyY = (HEADER_CONTENT - 28.8) / 2
        for (let i = 0; i < 2; i++) {
            const x = historyX + i * (28.8 + 9.6)
            shadowedBox(context, x, historyY, 28.8, '#ffffff', true)
            context.strokeStyle = '#315f4f'
            context.lineWidth = 2
            context.lineCap = 'butt'
            const cx = x + 14.4
            const cy = historyY + 14.4
            context.beginPath()
            if (i === 0) { context.moveTo(cx + 2, cy - 4); context.lineTo(cx - 2, cy); context.lineTo(cx + 2, cy + 4) }
            else { context.moveTo(cx - 2, cy - 4); context.lineTo(cx + 2, cy); context.lineTo(cx - 2, cy + 4) }
            context.stroke()
        }

        // ペン/消しゴム
        const toolsY = (HEADER_CONTENT - 57.6) / 2
        const rows: [string, HTMLImageElement | null, number][] = [['pen', this.assets.pen, toolsY], ['eraser', this.assets.eraser, toolsY + 28.8]]
        for (const [name, icon, y] of rows) {
            if (this.tool === name) {
                context.fillStyle = '#cbded0'
                roundedRect(context, toolsX, y, 28.8, 28.8, 3.2)
                context.fill()
            }
            if (icon) context.drawImage(icon, toolsX + 1.6, y + 1.6, 25.6, 25.6)
        }
        context.fillStyle = '#173e34'
        context.textAlign = 'left'
        context.textBaseline = 'middle'
        context.font = `500 12.8px ${FONT}`
        context.fillText(`ペン ${this.penWidth}px`, toolsX + 44.8, toolsY + 14.4)
        const activeSize = ERASER_SIZES.reduce((best, entry) => Math.abs(entry[0] - this.eraserWidth) < Math.abs(best[0] - this.eraserWidth) ? entry : best)
        ERASER_SIZES.forEach(([, label], i) => {
            const x = toolsX + 44.8 + i * 40
            const y = toolsY + 28.8 + 2.4
            const active = label === activeSize[1]
            context.fillStyle = active ? '#e5ebe3' : '#ffffff'
            if (!active) {
                context.fillStyle = 'rgba(0, 0, 0, 0.05)'
                roundedRect(context, x - 2, y, 28, 28, 5.2)
                context.fill()
                context.fillStyle = '#ffffff'
            }
            roundedRect(context, x, y, 24, 24, 3.2)
            context.fill()
            context.fillStyle = '#173e34'
            context.textAlign = 'center'
            context.font = `500 12.8px ${FONT}`
            context.fillText(label, x + 12, y + 12)
            context.textAlign = 'left'
        })

        // 次へ(終了する)ボタン
        context.fillStyle = '#315f4f'
        roundedRect(context, nextX, (HEADER_CONTENT - 46) / 2, nextWidth, 46, 23)
        context.fill()
        context.fillStyle = '#ffffff'
        context.textAlign = 'center'
        context.font = `500 16px ${FONT}`
        context.fillText(nextLabel, nextX + nextWidth / 2, HEADER_CONTENT / 2)
    }

    private isLastQuestion(): boolean {
        return this.input.qNumber === 0 || this.input.position === 10
    }

    // time: この時刻までの筆跡を描く / elapsedMs: 残り時間の表示に使う経過時間(省略時はtime)
    // overlay: 動画用に視線位置とペン先・消しゴムの位置を重ねる
    draw(context: CanvasRenderingContext2D, time: number, options: { elapsedMs?: number; overlay?: boolean } = {}) {
        this.advanceStrokes(time)
        context.setTransform(1, 0, 0, 1, 0, 0)
        context.globalCompositeOperation = 'source-over'
        context.drawImage(this.base, 0, 0)
        context.drawImage(this.strokeLayer, 0, 0)
        context.setTransform(this.sx, 0, 0, this.sy, 0, 0)
        this.drawHeader(context, options.elapsedMs ?? time)
        if (!options.overlay) return

        const { width: vw, height: vh } = this.layout.viewport
        if (this.pointer) {
            context.beginPath()
            if (this.tool === 'eraser') {
                context.arc(this.pointer.x, this.pointer.y, this.eraserWidth / 4, 0, Math.PI * 2)
                context.fillStyle = 'rgba(80, 80, 80, 0.12)'
                context.fill()
                context.strokeStyle = '#555'
            } else {
                context.arc(this.pointer.x, this.pointer.y, 8, 0, Math.PI * 2)
                context.fillStyle = 'rgba(29, 78, 216, 0.18)'
                context.fill()
                context.strokeStyle = '#1d4ed8'
            }
            context.lineWidth = 2
            context.stroke()
        }

        const points = this.input.gazePoints || []
        while (this.gazeIndex + 1 < points.length && points[this.gazeIndex + 1].rel <= time) this.gazeIndex++
        if (this.gazeIndex >= 0) {
            const point = points[this.gazeIndex]
            const gx = point.x * vw
            const gy = point.y * vh
            context.beginPath()
            context.arc(gx, gy, 16, 0, Math.PI * 2)
            context.fillStyle = 'rgba(220, 38, 38, 0.30)'
            context.fill()
            context.beginPath()
            context.arc(gx, gy, 5, 0, Math.PI * 2)
            context.fillStyle = 'rgba(220, 38, 38, 0.95)'
            context.fill()
        }
    }
}
