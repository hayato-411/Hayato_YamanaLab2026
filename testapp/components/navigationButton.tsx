import { useEffect, useRef, useState, ReactNode } from 'react'
import { useRouter } from 'next/router'

// Keep tutorial navigation within the running app instead of unloading the page.
// Uses router.replace (not push) so the browser's back/forward buttons can't be
// used to revisit a previous screen of the experiment.
export default function NavigationButton({ to, beforeNavigate, disabled = false, className, children }: {
    to: string | (() => string); beforeNavigate?: () => void | Promise<void>;
    disabled?: boolean; className?: string; children: ReactNode
}) {
    const router = useRouter()
    const busy = useRef(false)
    const [ready, setReady] = useState(false)
    const [pending, setPending] = useState(false)
    const [error, setError] = useState('')
    useEffect(() => { setReady(true) }, [])
    async function navigate() {
        if (busy.current || disabled || !ready) return
        busy.current = true; setPending(true); setError('')
        try {
            await beforeNavigate?.()
            const destination = typeof to === 'function' ? to() : to
            const completed = await router.replace(destination)
            if (!completed) throw new Error('画面の移動が中断されました。もう一度お試しください。')
        } catch (error) {
            setError(error.message || '次の画面を開けませんでした。')
            busy.current = false; setPending(false)
        }
    }
    return <>
        <button type="button" className={className} disabled={!ready || disabled || pending} aria-busy={pending} onClick={navigate}>
            {pending ? '移動中…' : children}
        </button>
        {error && <p role="alert" className="navigation-error">{error}</p>}
    </>
}
