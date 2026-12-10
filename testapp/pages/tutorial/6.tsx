import NavigationButton from '../../components/navigationButton'
import Nav from '../../components/nav'
import { createQuestionOrder } from '../../util/questionOrder'
import styles from '../../styles/Tutorial.module.css'

const maxQuestionNumber = 10

export default function SurveyIntroduction() {
    return <div className={styles.tutorial} style={{minHeight: '100vh'}}>
        <div className={styles.all_wrapper} style={{minHeight: '100vh'}}>
            <Nav pageNumber={6} />
            <main style={{height: '100vh'}}>
                <h2>アンケートについて</h2>
                <ul>
                    <li>各問題を解き終えるごとに、問題を解いている間にどの程度脳に負荷がかかっていたかに関するアンケートに回答していただきます。</li>
                    <li>アンケート画面では、左側に解答した問題画面、右側にアンケートが表示されます。ご自身の解答を振り返りながら回答してください。</li>
                    <li>アンケート回答の制限時間はありません。</li>
                    <li>アンケート回答中は視線やペンの動きは記録しません。</li>
                    <li>アンケートの項目は以下のようになっています。それぞれの質問に対して、ご自身が実際に感じた負荷の強さを1〜7の点数(1. 全くあてはまらない 〜 7. 完全に当てはまる)で評価してください。</li>
                </ul>
                <table>
                    <thead>
                        <tr>
                            <th>観点</th>
                            <th>質問項目</th>
                            <th>評価基準</th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr>
                            <td>問題内容そのものの複雑さ</td>
                            <td>この問題を解いている間、多くのこと(条件、数式、解法など)を同時に考える必要があった。</td>
                            <td>問題の条件や数式を整理して、解答の方針を立てることが難しかったかどうか</td>
                        </tr>
                        <tr>
                            <td>問題内容そのものの複雑さ</td>
                            <td>この問題を解くのは難しかった。</td>
                            <td>問題の内容が総合的に難しかったかどうか</td>
                        </tr>
                        <tr>
                            <td>問題文の設計の分かりにくさ</td>
                            <td>問題文から解くために必要な情報（条件、数式など）を探し出すのが大変だった。</td>
                            <td>問題文に不要な情報が多く含まれていて、必要な情報が見つけにくかったかどうか</td>
                        </tr>
                        <tr>
                            <td>問題文の設計の分かりにくさ</td>
                            <td>問題文の設計(文章、数式、条件などの表現、配置の仕方)は、解くうえで不便だった。</td>
                            <td>問題文の文章、数式、条件、図などの表現、配置の仕方が分かりにくい、もしくは十分に書かれていないせいで、問題が解きづらかったかどうか</td>
                        </tr>
                        <tr>
                            <td>問題文の設計の分かりにくさ</td>
                            <td>問題文から解くために必要な情報を見つけて、互いに結びつけるのが大変だった。</td>
                            <td>問題文に必要な情報がバラバラに提示されている、もしくは情報同士の対応関係が分かりづらいせいで、それらを自分で集めて関連づけるのに手間がかかったかどうか</td>
                        </tr>
                        <tr>
                            <td>問題を理解しようとする取り組み</td>
                            <td>この問題を解いている間、個々の知識や解法手順の理解にとどまらず、問題や解法の全体的な構造を理解しようと努力した。</td>
                            <td>個々の知識を活用したり、解法手順をただ実行したりするだけでなく、それらが問題や解法全体においてどのように関係しているかを理解しようとしたか</td>
                        </tr>
                        <tr>
                            <td>問題を理解しようとする取り組み</td>
                            <td>この問題を解いている間、解法の流れを全て正しく理解しようと努力した。</td>
                            <td>答えを出すだけでなく、解法の流れや意味を全て正確に理解しようとしたかどうか</td>
                        </tr>
                        <tr>
                            <td>問題に取り組む際の精神的努力</td>
                            <td>この問題を解くために一生懸命努力した。</td>
                            <td>問題を解くためにどれくらい集中していたか</td>
                        </tr>
                    </tbody>
                </table>
                <ul>
                    <li>アンケートの回答が終わったら、「回答を保存して次の問題へ」を押してください。次の問題が始まります。最後の問題のアンケート画面では「回答を保存して終了」を押してください。</li>
                    <li>問題の解答 → アンケート → 次の問題の解答 → … の順に、全10問を繰り返します。</li>
                </ul>
                <p style={{fontWeight: 'bold'}}>【実験上の諸注意】</p>
                <p className={styles.staff}>問題およびアンケート解答中、前のページに戻ることは出来ません。</p>
                <p className={styles.staff}>アイトラッカーがモニターから落ちてしまったり、ペンの先がとれてしまうなど、実験機材にトラブルがあった場合はすぐに担当者にお知らせください。</p>
                <p className={styles.staff}>実験中、このページを閉じたり、他のタブやアプリなどを開いたりしないでください。</p>
                <p className={styles.staff}>実験中はなるべく姿勢を変えないようお願いいたします。顔を動かす、手などを上げる、座席を動いたり離れるといった行為は、正常な視線データが取得出来なくなる可能性があるので、なるべくお控えください。</p>
                <p className={styles.staff}>実験中、他の方の出入りがある可能性があります。予めご了承ください。</p>
                <p className={styles.staff}>実験中に何か質問や問題がございましたら、すぐに担当者までお声掛けください。すべての問題、アンケートへの解答が終了した際も同様にお声掛けください。</p>
                <div className={styles.button_wrapper_center}>
                    <NavigationButton className={styles.orange} to={() => `/question/${createQuestionOrder(maxQuestionNumber)[0]}`}>
                        本番問題を開始する
                    </NavigationButton>
                </div>
            </main>
        </div>
    </div>
}
