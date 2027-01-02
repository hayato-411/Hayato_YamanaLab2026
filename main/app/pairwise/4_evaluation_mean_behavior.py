"""ペアワイズ学習の評価: 問題の平均+行動(スコア = base_q + c·g)。基準は問題の平均のみ(base_q)。

  ペア正解率      全ペア
  本人内スコア差  本人の2問の評定差が1点以上、2点以上のペアに絞る(正解を見て絞るので、分析用)
  base_q は訓練用の42人の、その問題の評定値の平均。c は訓練用の人を7組に分けて当てはめる(負なら0)。
使い方: .venv-ml/bin/python main/app/pairwise/4_evaluation_mean_behavior.py
        → pairwise/output/evaluation_pairwise_ave_behavior.xlsx
"""
import os

import pandas as pd

import pairwise_common as P

OUT = os.path.join(P.OUT_DIR, 'evaluation_pairwise_ave_behavior.xlsx')


def row(boot, pairs):
    base, full = P.counts(pairs, 'dA'), P.counts(pairs, 'dC')
    a = boot.ratio(base)
    pt, lo, hi, _, n = boot.ratio(full)
    d, dlo, dhi, pv = boot.ratio_diff(full, base)
    return {'ベースライン(問題の平均のみ)': a[0], '問題の平均+行動': pt, '95%CI下限': lo, '95%CI上限': hi,
            'ベースラインとの差': d, '差の95%CI下限': dlo, '差の95%CI上限': dhi, 'p値(差)': pv,
            '判定': 'ベースラインより有意に高い' if dlo > 0 else ('ベースラインより有意に低い' if dhi < 0 else '差なし'),
            '組数': n,
            **P.person_stats(boot, full, base)}


def main(limit=None, out=OUT):
    users, res, _, _ = P.run_all(need_c=True, need_perm=False, limit=limit)
    boot = P.Boot(users)
    pairs = P.build_pairs(res)
    acc, gap = [], []
    for t in P.TARGETS:
        for m in P.MODELS:
            p = pairs[(pairs['target'] == t) & (pairs['model'] == m)]
            key = {'目標': t, 'モデル': m}
            acc.append({**key, **row(boot, p)})
            for name, g in P.SCORE_GAPS:
                gap.append({**key, '本人内スコア差': name, **row(boot, P.gap_pairs(p, g))})
    res, rf_pairs = P.split_detail(res)
    cfg = res.groupby(['target', 'model', 'user'])[['c']].first().reset_index().groupby(['target', 'model']).agg(
        平均c=('c', 'mean'), c_0の人数=('c', lambda v: int((v <= 0).sum()))).reset_index()
    over = pd.DataFrame([
        ('評価', '問題の平均+行動(C)。人を1人除くLOUO(43回)。ペアは同じ人の2問(全10問から作る45組)。'),
        ('モデル', 'スコア=base_q+c·g。gは線形・XGBoost・RFの本人内ペアワイズ学習。70特徴量。'),
        ('特徴量の前処理', P.STD_NOTE),
        ('ベースライン', '問題の平均のみ(base_q の順)。'),
        ('本人内スコア差', '本人の2問の評定差で絞る。評定(正解)を見て絞るので、予測の前には使えない。'),
        ('検定', '人を単位としたブートストラップ10,000回。多重比較の補正なし(探索的)。'),
        ('人ごとの指標', '1人ずつ正解率を出して平均。基準は同じ人の「問題の平均のみ」の正解率。上回った人の割合と、'
                   '同じ人を除く符号検定(両側)。該当ペアがない人は除く。'),
        ('制約', 'base_q は他の人が解いた問題でしか使えない。'),
    ], columns=['項目', '内容'])
    sheets = {'概要': over, 'ペア正解率': pd.DataFrame(acc), '本人内スコア差': pd.DataFrame(gap), '設定(c)': cfg,
              '予測値明細': res, 'RFのペア予測明細': rf_pairs}
    P.write_excel(out, sheets)
    print('->', out)


if __name__ == '__main__':
    main()
