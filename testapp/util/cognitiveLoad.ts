export const surveyItems = [
    { category: 'ICL', text: 'この問題を解いている間、多くのこと(条件、数式、解法など)を同時に考える必要があった。',
        criteria: '問題の条件や数式を整理して、解答の方針を立てることが難しかったかどうか' },
    { category: 'ICL', text: 'この問題を解くのは難しかった。',
        criteria: '問題の内容が総合的に難しかったかどうか' },
    { category: 'ECL', text: '問題文から解くために必要な情報（条件、数式など）を探し出すのが大変だった。',
        criteria: '問題文に不要な情報が多く含まれていて、必要な情報が見つけにくかったかどうか' },
    { category: 'ECL', text: '問題文の設計(文章、数式、条件などの表記、配置の仕方)は、解くうえで不便だった。',
        criteria: '問題文の文章、数式、条件、図などの表現、配置の仕方が分かりにくい、もしくは十分に書かれていないせいで、問題が解きづらかったかどうか' },
    { category: 'ECL', text: '問題文から解くために必要な情報を見つけて、互いに結びつけるのが大変だった。',
        criteria: '問題文に必要な情報がバラバラに提示されている、もしくは情報同士の対応関係が分かりづらいせいで、それらを自分で集めて関連づけるのに手間がかかったかどうか' },
    { category: 'GCL', text: 'この問題を解いている間、個々の知識や解法手順の理解にとどまらず、問題や解法の全体的な構造を理解しようと努力した。',
        criteria: '個々の知識を活用したり、解法手順をただ実行したりするだけでなく、それらが問題や解法全体においてどのように関係しているかを理解しようとしたか' },
    { category: 'GCL', text: 'この問題を解いている間、解法の流れを全て正しく理解しようと努力した。',
        criteria: '答えを出すだけでなく、解法の流れや意味を全て正確に理解しようとしたかどうか' },
    { category: 'ME', text: 'この問題を解くために一生懸命努力した。',
        criteria: '問題を解くためにどれくらい集中していたか' },
]
export const SCALE_MIN = 1
export const SCALE_MAX = 7
// 回答の意味(アンケート画面左下の凡例)
export const scaleLegend = [
    '1　全く当てはまらない',
    '2　当てはまらない',
    '3　やや当てはまらない',
    '4　どちらとも言えない',
    '5　やや当てはまる',
    '6　当てはまる',
    '7　完全に当てはまる',
]
// 各設問の選択肢(右側の文言)。indexはSCALE_MINからのオフセット。
export const scaleOptionLabels = [
    '全く当てはまらない',
    '当てはまらない',
    'やや当てはまらない',
    'どちらとも言えない',
    'やや当てはまる',
    '当てはまる',
    '完全に当てはまる',
]
export function completeAnswers(answers: (number | null)[]) {
    return answers.length === surveyItems.length && answers.every(value => Number.isInteger(value) && value >= SCALE_MIN && value <= SCALE_MAX)
}
