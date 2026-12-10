// 練習問題(0番)は5分、本番問題(1〜10番)は7分
export function getTimeLimit(qNumber: number): number {
    return qNumber === 0 ? 300 : 420
}
