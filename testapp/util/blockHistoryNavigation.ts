import { useEffect } from 'react'
import { useRouter } from 'next/router'

// ブラウザの「戻る」「進む」ボタンで画面を行き来できないようにする。
// 各画面への遷移(NavigationButton、question/[number].tsxのpageTransition、
// questionnaireのproceed)は、戻る先の画面がそもそも履歴に残らないよう、
// pushではなくreplaceで行っている。
// ここでは、Next.jsのルーターが万一popstateに反応して画面を切り替えて
// しまわないよう、念のため経路変更を止めておく(履歴へのpushStateは行わない。
// 行うと、replaceで上書きされるはずの古い画面のエントリがその下に残ってしまい、
// 戻るボタンでその画面に戻れてしまう)。
export function useBlockHistoryNavigation() {
    const router = useRouter()
    useEffect(() => {
        router.beforePopState(() => false)
        return () => router.beforePopState(() => true)
    }, [])
}
