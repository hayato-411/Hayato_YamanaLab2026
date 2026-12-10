export type DrawingSettings = { active_tool: string; pen_width: number; eraser_width: number }

// ペン以外(マウス等)での入力は、ブラウザから筆圧が送られてこない(常に0/0.5の固定値になる)。
// 原因はOS・Wacomドライバー側(タブレットが「マウスモード」になっている等)にあり、
// このアプリのコードでは判定・修正できないため、記録中に気づけるようコンソールに警告するだけ。
let warnedNonPenInput = false

// 「戻る/進む」ボタンによる1ストローク単位のUndo/Redo。
// canvas要素とスナップショットはidごとに保持し、キャンバスが複数(下書き欄・解答欄)あっても
// それぞれ独立して、かつボタン操作としては最後に描かれたストロークから順に戻せるようにする。
const canvasRegistry = new Map<string, HTMLCanvasElement>()
const undoStack: { canvasId: string; imageData: ImageData }[] = []
const redoStack: { canvasId: string; imageData: ImageData }[] = []

function pushUndoSnapshot(canvas: HTMLCanvasElement, id: string) {
    const context = canvas.getContext('2d')
    undoStack.push({ canvasId: id, imageData: context.getImageData(0, 0, canvas.width, canvas.height) })
    redoStack.length = 0
}

// 実際に取り消し/やり直しが行われたときだけtrueを返す(操作の記録に使う)。
export function undoStroke(): boolean {
    const action = undoStack.pop()
    if (!action) return false
    const canvas = canvasRegistry.get(action.canvasId)
    if (!canvas) return false
    const context = canvas.getContext('2d')
    redoStack.push({ canvasId: action.canvasId, imageData: context.getImageData(0, 0, canvas.width, canvas.height) })
    context.putImageData(action.imageData, 0, 0)
    return true
}

export function redoStroke(): boolean {
    const action = redoStack.pop()
    if (!action) return false
    const canvas = canvasRegistry.get(action.canvasId)
    if (!canvas) return false
    const context = canvas.getContext('2d')
    undoStack.push({ canvasId: action.canvasId, imageData: context.getImageData(0, 0, canvas.width, canvas.height) })
    context.putImageData(action.imageData, 0, 0)
    return true
}

// 問題が切り替わるタイミングで、前の問題の履歴を引き継がないようにするために呼ぶ。
export function clearDrawingHistory() {
    undoStack.length = 0
    redoStack.length = 0
}

export function attachDrawing(canvas: HTMLCanvasElement, id: string, getSettings: () => DrawingSettings, record: (sample: any) => void) {
    canvasRegistry.set(id, canvas)
    const context = canvas.getContext('2d')
    let pointer: number | null = null
    let previous: {x: number; y: number} | null = null
    // getBoundingClientRect()は強制的にレイアウト計算を発生させるため、
    // 毎回(pointermoveのたび、描画中は毎秒60〜120回)呼ぶと描画中の応答が重くなる。
    // ストローク開始時(pointerdown)にだけ計測してキャッシュし、
    // 描画中(pointermove)はキャッシュを使い回す。
    let rect: DOMRect | null = null
    // ペン(マウス)が紙面に触れていない間の位置も、モニタリング動画でペン先・消しゴムを表示するために
    // 間引いて記録する(50msに1回)。
    let lastHover = 0
    function recordHover(event: PointerEvent) {
        const now = performance.now()
        if (now - lastHover < 50) return
        lastHover = now
        const bounds = canvas.getBoundingClientRect()
        record({
            time: Date.now(), canvasId: id, type: 'hover',
            x: Math.round((event.clientX - bounds.left) * canvas.width / bounds.width * 10) / 10,
            y: Math.round((event.clientY - bounds.top) * canvas.height / bounds.height * 10) / 10
        })
    }
    function recordHoverLeave() {
        if (pointer !== null) return
        lastHover = 0
        record({ time: Date.now(), canvasId: id, type: 'hoverleave' })
    }
    function handle(event: PointerEvent) {
        // スタイラスペンの「消しゴム側」での接触は、W3C Pointer Events仕様で
        // button===5(そのイベントで押された/離されたボタン)、buttonsのビット32(押下中は常に立つ)
        // として報告される。pointerup時はbuttonsが0に戻るため、button===5も合わせて見る必要がある。
        const physicalEraser = event.button === 5 || (event.buttons & 32) !== 0
        if (event.type === 'pointermove' && pointer === null) { recordHover(event); return }
        if (event.type === 'pointerdown') {
            if (pointer !== null || !event.isPrimary || !(event.button === 0 || event.button === 5)) return
            pointer = event.pointerId
            canvas.setPointerCapture(pointer)
            rect = canvas.getBoundingClientRect()
            pushUndoSnapshot(canvas, id)
            if (event.pointerType !== 'pen' && !warnedNonPenInput) {
                warnedNonPenInput = true
                console.warn(
                    `筆跡の入力がペンとして認識されていません(pointerType="${event.pointerType}")。` +
                    '筆圧は記録されません。Wacomタブレットのプロパティで「ペンモード」(マウスモードではない)' +
                    'になっているか確認してください。'
                )
            }
        } else if (event.pointerId !== pointer) return
        event.preventDefault()
        if (!rect) rect = canvas.getBoundingClientRect()
        const point = {x: (event.clientX - rect.left) * canvas.width / rect.width, y: (event.clientY - rect.top) * canvas.height / rect.height}
        const settings = getSettings()
        // ペンの消しゴム側で触れている間は、画面上で選択中のツール(pen/eraser)に関わらず消しゴムとして扱う。
        const effectiveTool = physicalEraser ? 'eraser' : settings.active_tool
        if (event.type === 'pointermove' && previous) {
            context.globalCompositeOperation = effectiveTool === 'eraser' ? 'destination-out' : 'source-over'
            context.lineWidth = effectiveTool === 'eraser' ? settings.eraser_width / 2 : settings.pen_width
            context.strokeStyle = '#111'
            context.lineCap = 'round'
            context.beginPath()
            context.moveTo(previous.x, previous.y)
            context.quadraticCurveTo(previous.x, previous.y, (previous.x + point.x) / 2, (previous.y + point.y) / 2)
            context.lineTo(point.x, point.y)
            context.stroke()
        }
        const terminal = ['pointerup', 'pointercancel', 'lostpointercapture'].includes(event.type)
        const sample: any = {
            time: Date.now(), canvasId: id, type: terminal ? (event.type === 'pointerup' ? 'pointerup' : 'pointercancel') : event.type,
            x: point.x, y: point.y, pressure: event.pressure, drawing: !terminal,
            tool: effectiveTool, penWidth: settings.pen_width, eraserWidth: settings.eraser_width,
            // 'mouse' | 'pen' | 'touch'。筆圧が0/0.5の2値しか無い記録が、筆圧非対応の入力(マウス等)
            // によるものか、ペンではあるがドライバー側が筆圧を報告していないのかを、後から区別するため。
            pointerType: event.pointerType,
            layoutVersion: 2
        }
        // canvasRect/viewportはストローク全体で不変なので、ペイロードを軽くするため
        // ストローク開始時(pointerdown)のサンプルにだけ付与する。
        if (event.type === 'pointerdown') {
            sample.canvasRect = {x: rect.left, y: rect.top, width: canvas.width, height: canvas.height}
            sample.viewport = {width: window.innerWidth, height: window.innerHeight}
        }
        record(sample)
        previous = terminal ? null : point
        if (terminal) {
            const captured = pointer
            pointer = null
            rect = null
            if (canvas.hasPointerCapture(captured)) canvas.releasePointerCapture(captured)
        }
    }
    const events = ['pointerdown', 'pointermove', 'pointerup', 'pointercancel', 'lostpointercapture']
    events.forEach(type => canvas.addEventListener(type, handle))
    canvas.addEventListener('pointerleave', recordHoverLeave)
    return () => {
        events.forEach(type => canvas.removeEventListener(type, handle))
        canvas.removeEventListener('pointerleave', recordHoverLeave)
        if (pointer !== null && canvas.hasPointerCapture(pointer)) canvas.releasePointerCapture(pointer)
        pointer = null; previous = null; rect = null
    }
}
