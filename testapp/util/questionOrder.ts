import { getLocalStorage, setLocalStorage } from './localStorage'

const ORDER_KEY = 'question_order'

function shuffle<T>(array: T[]): T[] {
    const result = [...array]
    for (let i = result.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [result[i], result[j]] = [result[j], result[i]]
    }
    return result
}

// 本番問題(1〜maxQuestionNumber)の出題順をランダムに生成し、localStorageに保存する
export function createQuestionOrder(maxQuestionNumber: number): number[] {
    const order = shuffle(Array.from({ length: maxQuestionNumber }, (_, i) => i + 1))
    setLocalStorage({ [ORDER_KEY]: JSON.stringify(order) })
    return order
}

export function getQuestionOrder(): number[] {
    const raw = getLocalStorage(ORDER_KEY)
    return raw ? JSON.parse(raw) : []
}

// 現在の問題番号の次に出題すべき問題番号。最後の問題であればnull
export function nextQuestionNumber(current: number): number | null {
    const order = getQuestionOrder()
    const index = order.indexOf(current)
    if (index === -1 || index === order.length - 1) return null
    return order[index + 1]
}
