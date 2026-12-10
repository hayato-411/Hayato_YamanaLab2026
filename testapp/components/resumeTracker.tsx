import { useEffect } from 'react'
import { useRouter } from 'next/router'
import { setLocalStorage } from '../util/localStorage'

// チュートリアル・問題・アンケートの画面に居る間、現在のURLをlast_routeとして保存しておく。
// アプリやサーバーが途中で落ちて再起動しても、ホーム画面の「前回の状態から再開する」から
// 同じ画面に戻れるようにするため(util/localStorage.tsのuser_numberと組み合わせて使う)。
const RESUMABLE_PREFIXES = ['/tutorial/', '/question/', '/questionnaire']

export default function ResumeTracker() {
    const router = useRouter()
    useEffect(() => {
        if (RESUMABLE_PREFIXES.some(prefix => router.asPath.startsWith(prefix))) {
            setLocalStorage({ last_route: router.asPath })
        }
    }, [router.asPath])
    return null
}
