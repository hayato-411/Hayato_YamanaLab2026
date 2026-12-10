import Head from 'next/head'
import { useRouter } from 'next/router'
import { useEffect, useRef, useState } from 'react'
import NavigationButton from '../../components/navigationButton'
import { apiFetch } from '../../util/api'
import { ensureMonitoringVideo } from '../../util/monitoringVideo'
import styles from '../../styles/Records.module.css'

type DataRecord = { userNumber: string; qNumber: string; size: number; modified: number; hasVideo: boolean }
type Pair = { userNumber: string; qNumber: string }

function keyOf(r: Pair) {
    return `${r.userNumber}:${r.qNumber}`
}

function formatSize(bytes: number) {
    if (bytes < 1024) return `${bytes} B`
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function formatQuestion(qNumber: string) {
    return qNumber === '0' ? '練習問題' : `大問${qNumber}`
}

export default function Records() {
    const router = useRouter()
    const [records, setRecords] = useState<DataRecord[]>([])
    const [selected, setSelected] = useState<Set<string>>(new Set())
    const [loading, setLoading] = useState(true)
    const [busy, setBusy] = useState(false)
    const [busyLabel, setBusyLabel] = useState('')
    const [error, setError] = useState('')
    // 選択範囲の起点・キーボード操作中の焦点位置は画面に表示しないため、
    // stateではなくrefで持つ。stateにすると更新のたびにkeydownリスナーを
    // 貼り直すことになり、短い間隔で連続してキーが押されたときに
    // 貼り直し前の古いリスナーが古い値のまま処理してしまうことがあるため。
    const recordsRef = useRef<DataRecord[]>([])
    const anchorIndexRef = useRef<number | null>(null)
    const focusIndexRef = useRef<number | null>(null)
    recordsRef.current = records

    async function loadRecords() {
        setLoading(true); setError('')
        try {
            const response = await apiFetch('/backend/api/records')
            const loaded: DataRecord[] = await response.json()
            // 削除などで一覧が変わったあとに、古い行番号で範囲選択して存在しない行を参照しないよう、
            // 選択の起点・焦点位置と、一覧にない選択キーを破棄する。
            recordsRef.current = loaded
            anchorIndexRef.current = null
            focusIndexRef.current = null
            const existing = new Set(loaded.map(keyOf))
            setSelected(previous => new Set(Array.from(previous).filter(key => existing.has(key))))
            setRecords(loaded)
        } catch (error) {
            setError(error.message || '一覧の取得に失敗しました。')
        } finally {
            setLoading(false)
        }
    }

    useEffect(() => { loadRecords() }, [])

    function selectRange(fromIndex: number, toIndex: number) {
        const [start, end] = fromIndex <= toIndex ? [fromIndex, toIndex] : [toIndex, fromIndex]
        const current = recordsRef.current
        setSelected(previous => {
            const next = new Set(previous)
            for (let i = start; i <= end; i++) if (current[i]) next.add(keyOf(current[i]))
            return next
        })
    }

    // 上下キーでの範囲選択は、押すたびに選択範囲をanchor〜focusちょうどに
    // 置き換える(Finder/Excelと同様、進めれば広がり戻せば縮む)。
    function setExactRange(fromIndex: number, toIndex: number) {
        const [start, end] = fromIndex <= toIndex ? [fromIndex, toIndex] : [toIndex, fromIndex]
        const current = recordsRef.current
        setSelected(new Set(current.slice(start, end + 1).map(keyOf)))
    }

    function toggleOne(key: string) {
        setSelected(previous => {
            const next = new Set(previous)
            if (next.has(key)) next.delete(key); else next.add(key)
            return next
        })
    }

    function setAnchorAndFocus(anchor: number, focus: number) {
        anchorIndexRef.current = anchor
        focusIndexRef.current = focus
    }

    function handleRowClick(event: { shiftKey: boolean; metaKey: boolean; ctrlKey: boolean }, index: number) {
        if (!recordsRef.current[index]) return
        const key = keyOf(recordsRef.current[index])
        if (event.shiftKey && anchorIndexRef.current !== null) {
            selectRange(anchorIndexRef.current, index)
        } else if (event.metaKey || event.ctrlKey) {
            toggleOne(key)
            anchorIndexRef.current = index
        } else {
            setSelected(new Set([key]))
            anchorIndexRef.current = index
        }
        focusIndexRef.current = index
    }

    function selectAll() {
        const current = recordsRef.current
        setSelected(new Set(current.map(keyOf)))
        setAnchorAndFocus(0, current.length - 1)
    }

    function toggleSelectAll() {
        if (selected.size === recordsRef.current.length && recordsRef.current.length > 0) {
            setSelected(new Set())
        } else {
            selectAll()
        }
    }

    // Cmd/Ctrl+Aで全選択、Shift(またはCmd/Ctrl)+上下キーで範囲選択を1行ずつ広げる。
    // リスナーはマウント時に一度だけ登録し、選択範囲の起点・焦点位置は
    // refから読むことで、連続したキー入力を取りこぼさないようにする。
    useEffect(() => {
        function handleKeyDown(event: KeyboardEvent) {
            // 確認ダイアログやオートフィル等で、keyを持たないキーイベントが届くことがある
            if (typeof event.key !== 'string') return
            const current = recordsRef.current
            if (current.length === 0) return
            const meta = event.metaKey || event.ctrlKey
            if (meta && event.key.toLowerCase() === 'a') {
                event.preventDefault()
                selectAll()
                return
            }
            if ((event.key === 'ArrowDown' || event.key === 'ArrowUp') && (event.shiftKey || meta)) {
                event.preventDefault()
                const anchor = anchorIndexRef.current ?? 0
                const base = focusIndexRef.current ?? anchor
                const next = Math.min(current.length - 1, Math.max(0, base + (event.key === 'ArrowDown' ? 1 : -1)))
                setExactRange(anchor, next)
                focusIndexRef.current = next
            }
        }
        window.addEventListener('keydown', handleKeyDown)
        return () => window.removeEventListener('keydown', handleKeyDown)
    }, [])

    function selectedItems(): Pair[] {
        return records.filter(r => selected.has(keyOf(r))).map(({ userNumber, qNumber }) => ({ userNumber, qNumber }))
    }

    function openVideo() {
        const items = selectedItems()
        if (items.length !== 1) return
        const { userNumber, qNumber } = items[0]
        router.push(`/records/replay?userNumber=${userNumber}&qNumber=${qNumber}`)
    }

    async function downloadSelected() {
        const items = selectedItems()
        if (items.length === 0) return
        setBusy(true); setError('')
        try {
            setBusyLabel('モニタリング動画を準備しています…')
            const videoResults = await Promise.allSettled(items.map(item => ensureMonitoringVideo(item.userNumber, item.qNumber)))
            const failedVideos = videoResults.filter(result => result.status === 'rejected').length
            setBusyLabel('ダウンロードを準備しています…')
            const response = await apiFetch('/backend/api/records/download', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ items })
            })
            const blob = await response.blob()
            const url = URL.createObjectURL(blob)
            const link = document.createElement('a')
            link.href = url
            link.download = 'selected_data.zip'
            document.body.appendChild(link)
            link.click()
            link.remove()
            URL.revokeObjectURL(url)
            if (failedVideos > 0) setError(`${failedVideos}件のモニタリング動画を生成できませんでした（他のデータはダウンロードされています）。`)
        } catch (error) {
            setError(error.message || 'ダウンロードに失敗しました。')
        } finally {
            setBusy(false); setBusyLabel('')
        }
    }

    async function deleteSelected() {
        const items = selectedItems()
        if (items.length === 0) return
        if (!window.confirm(`選択した${items.length}件のデータを削除します。この操作は取り消せません。よろしいですか？`)) return
        setBusy(true); setError('')
        try {
            await apiFetch('/backend/api/records/delete', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ items })
            })
            setSelected(new Set())
            await loadRecords()
        } catch (error) {
            setError(error.message || '削除に失敗しました。')
        } finally {
            setBusy(false)
        }
    }

    const allSelected = records.length > 0 && selected.size === records.length

    return (
        <div className={styles.page}>
            <Head>
                <title>保存済みデータ一覧</title>
            </Head>

            <div className={styles.top}>
                <NavigationButton to={'/'}>← ホームに戻る</NavigationButton>
            </div>

            <div className={styles.header}>
                <div>
                    <h1>保存済みデータ一覧</h1>
                    <p className={styles.hint}>
                        クリックで選択、Shift+クリックで範囲選択、Cmd/Ctrl+クリックで複数選択できます。
                        Cmd/Ctrl+Aで全選択、Shift+上下キーで選択範囲を広げられます。
                    </p>
                </div>
            </div>

            <div className={styles.toolbar}>
                <button type="button" onClick={loadRecords} disabled={loading || busy}>更新</button>
                <button type="button" onClick={selectAll} disabled={busy || records.length === 0}>
                    すべて選択
                </button>
                <button type="button" onClick={openVideo} disabled={busy || selected.size !== 1}>
                    解答動画を開く
                </button>
                <button type="button" className={styles.primary} onClick={downloadSelected} disabled={busy || selected.size === 0}>
                    {busy && busyLabel ? busyLabel : '選択したデータをダウンロード'}
                </button>
                <button type="button" className={styles.danger} onClick={deleteSelected} disabled={busy || selected.size === 0}>
                    選択したデータを削除
                </button>
                <span className={styles.count}>{selected.size} / {records.length} 件選択中</span>
            </div>

            {error && <p role="alert" className="navigation-error">{error}</p>}

            <div className={styles.tableWrap}>
                {loading ? (
                    <p className={styles.loading}>読み込んでいます…</p>
                ) : records.length === 0 ? (
                    <p className={styles.empty}>保存されているデータはありません。</p>
                ) : (
                    <table className={styles.table}>
                        <thead>
                            <tr>
                                <th>
                                    <input type="checkbox" checked={allSelected} onChange={toggleSelectAll} aria-label="すべて選択" />
                                </th>
                                <th>被験者ID</th>
                                <th>問題</th>
                                <th>サイズ</th>
                                <th>更新日時</th>
                            </tr>
                        </thead>
                        <tbody>
                            {records.map((record, index) => {
                                const key = keyOf(record)
                                const isSelected = selected.has(key)
                                return (
                                    <tr
                                        key={key}
                                        className={isSelected ? styles.selected : ''}
                                        onClick={(event) => handleRowClick(event, index)}
                                    >
                                        <td onClick={(event) => event.stopPropagation()}>
                                            <input
                                                type="checkbox"
                                                checked={isSelected}
                                                onChange={() => { toggleOne(key); setAnchorAndFocus(index, index) }}
                                            />
                                        </td>
                                        <td>{record.userNumber}</td>
                                        <td>{formatQuestion(record.qNumber)}</td>
                                        <td>{formatSize(record.size)}</td>
                                        <td>{new Date(record.modified).toLocaleString('ja-JP')}</td>
                                    </tr>
                                )
                            })}
                        </tbody>
                    </table>
                )}
            </div>
        </div>
    )
}
