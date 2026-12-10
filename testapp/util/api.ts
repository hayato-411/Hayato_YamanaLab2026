// 通信が固まって画面操作ができなくなることを防ぐためのタイムアウト(ms)
const API_TIMEOUT_MS = 8000

export async function apiFetch(url: string, options?: RequestInit): Promise<Response> {
    let response: Response
    const controller = new AbortController()
    const timeoutId = setTimeout(() => controller.abort(), API_TIMEOUT_MS)
    try {
        response = await fetch(url, { ...options, signal: controller.signal })
    } catch (error) {
        if ((error as any)?.name === 'AbortError') {
            throw new Error('サーバーからの応答がありません。起動状態を確認してください。')
        }
        throw new Error('サーバーに接続できません。起動状態を確認してください。')
    } finally {
        clearTimeout(timeoutId)
    }
    if (!response.ok) {
        const body = await response.json().catch(() => ({}))
        throw new Error(typeof body.detail === 'string' ? body.detail : body.message || '処理に失敗しました。サーバーの起動状態と入力を確認してください。')
    }
    return response
}
