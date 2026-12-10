import { getLocalStorage, setLocalStorage } from './localStorage'

// このブラウザを識別するID。同じIDを別のブラウザ(=別のユーザー)が同時に使うのを検出するために使う。
export function getClientId(): string {
    let id = getLocalStorage('client_id')
    if (!id) {
        id = typeof crypto !== 'undefined' && 'randomUUID' in crypto
            ? crypto.randomUUID()
            : Array.from({ length: 4 }, () => Math.random().toString(16).slice(2, 10)).join('-')
        setLocalStorage({ client_id: id })
    }
    return id
}
