"""ペアワイズ学習の評価: 行動のみ(行動特徴量から出したスコアgだけで、ペアの順序を決める)。基準は偶然の0.5。

  ペア正解率      正解が評定値の順の場合と、問題の平均を引いた値(問題補正後)の順の場合
  一致・逆転ペア  本人の順が問題の平均の順と同じ向き / 逆向き
  本人内スコア差  本人の2問の評定差が1点以上、2点以上のペアに絞る(正解を見て絞るので、分析用)
  (参考)特徴量重要度と置換重要度
使い方: .venv-ml/bin/python main/app/pairwise/4_evaluation_behavior.py → pairwise/output/evaluation_pairwise_behavior.xlsx
"""
import os

import pandas as pd

import pairwise_common as P

OUT = os.path.join(P.OUT_DIR, 'evaluation_pairwise_behavior.xlsx')


def row(boot, pairs, truth='dy'):
    cnt = P.counts(pairs, 'dB', truth)
    pt, lo, hi, pv, n = boot.ratio(cnt)
    return {'ベースライン(偶然)': 0.5, '行動のみ': pt, '95%CI下限': lo, '95%CI上限': hi, 'ベースラインとの差': pt - 0.5,
            'p値(0.5に対して)': pv, '判定': P.sig(lo, hi), '組数': n,
            **P.person_stats(boot, cnt)}


def main(limit=None, out=OUT):
    users, res, imp, perm = P.run_all(need_c=False, need_perm=True, limit=limit)
    boot = P.Boot(users)
    pairs = P.build_pairs(res)
    acc_y, acc_z, cd, gap = [], [], [], []
    for t in P.TARGETS:
        for m in P.MODELS:
            p = pairs[(pairs['target'] == t) & (pairs['model'] == m)]
            key = {'目標': t, 'モデル': m}
            acc_y.append({**key, **row(boot, p)})
            acc_z.append({**key, **row(boot, p, 'dz')})
            for cls in ['一致', '逆転']:
                cd.append({**key, 'ペアの種類': cls, **row(boot, p[p['cls'] == cls])})
            for name, g in P.SCORE_GAPS:
                gap.append({**key, '本人内スコア差': name, **row(boot, P.gap_pairs(p, g))})
    res, rf_pairs = P.split_detail(res)
    over = pd.DataFrame([
        ('評価', '行動のみ(B)。人を1人除くLOUO(43回)。ペアは同じ人の2問(全10問から作る45組)。'),
        ('モデル', '線形・XGBoost・RFの本人内ペアワイズ学習。70特徴量。'),
        ('特徴量の前処理', P.STD_NOTE),
        ('ベースライン', '偶然の0.5。'),
        ('正解', '評定値の順。「問題補正後」のシートは、問題の平均を引いた値の順。評定が同点のペアは除く。'),
        ('一致・逆転', '一致=本人の順が問題の平均の順と同じ向き、逆転=逆向き。'),
        ('本人内スコア差', '本人の2問の評定差で絞る。評定(正解)を見て絞るので、予測の前には使えない。'),
        ('検定', '人を単位としたブートストラップ10,000回。多重比較の補正なし(探索的)。'),
        ('人ごとの指標', '1人ずつ正解率を出して平均。基準(0.5)を上回った人の割合と、同じ人を除く符号検定(両側)。'
                   '該当ペアがない人は除く。'),
        ('置換重要度', f'|Spearman相関|が{P.RHO_GROUP}以上の特徴量は1グループにして同時に並べ替える(グループは全員の特徴量から'
                  '決め、評定は使わない)。学習と予測は70特徴量のまま。'),
    ], columns=['項目', '内容'])
    sheets = {'概要': over, 'ペア正解率_評定値': pd.DataFrame(acc_y), 'ペア正解率_問題補正後': pd.DataFrame(acc_z),
              '一致・逆転ペア': pd.DataFrame(cd), '本人内スコア差': pd.DataFrame(gap),
              '置換重要度': P.permutation_sheet(perm, boot),
              '特徴量グループ': perm[perm['size'] > 1][['feature', 'size']].drop_duplicates()
                          .rename(columns={'feature': 'グループ', 'size': '特徴量の数'}),
              '予測値明細': res.drop(columns='c'), 'RFのペア予測明細': rf_pairs}
    P.write_excel(out, sheets, importance={'特徴量重要度': P.importance_sheet(imp)})
    print('->', out)


if __name__ == '__main__':
    main()
