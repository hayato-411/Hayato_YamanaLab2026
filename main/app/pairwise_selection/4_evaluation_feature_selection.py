"""特徴量選択を入れた本人内ペアワイズ学習の評価(行動のみ / 問題の平均+行動)。

【条件】
  A 全70特徴量      特徴量選択なし(pairwise/ の評価と同じ)
  B 相関削減+RFE    Spearman相関で削減 → 再帰的特徴量削減。重要度はモデル内部の値(線形=|係数|、木=feature_importances_)。
                    個数は {削減後の全部, 50, 40, 30, 20, 10} から、訓練データ内の正解率が最も高いもの(同じなら少ないほう)
  C 相関削減+上位10  Spearman相関で削減 → 置換重要度(permutation importance)の上位10個

【手順】外側は人を1人除くLOUO(43回)。選択はすべて、外側の訓練用42人だけで行う。
  ① 訓練用の人の前処理後の特徴量でSpearman相関を計算し、特徴量の並び順に見て、残した特徴量のどれかと
     |ρ|≥0.9 のものを除く(評定は使わないので、4指標で同じ)
  ② 指標・モデルごとに、訓練用42人を7組に分けた内側の検証で選ぶ。内側の正解率は、本人内ペアの順序が
     評定値の順と合う割合
  ③ 選んだ特徴量で42人から学習し、残りの1人を予測する
  注意: 学習の正解 z の「問題の平均」は訓練用42人で計算するので、内側の検証は完全には独立でない
  (外側のテストする人の情報は使わない)。

使い方: .venv-ml/bin/python main/app/pairwise_selection/4_evaluation_feature_selection.py
        → pairwise_selection/output/ の2つのExcel
"""
import os
import sys
import zlib

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from scipy.stats import spearmanr

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'pairwise'))
import pairwise_common as P  # noqa: E402

OUT_DIR = os.path.join(HERE, 'output')
OUT_B = os.path.join(OUT_DIR, 'evaluation_selection_behavior.xlsx')
OUT_C = os.path.join(OUT_DIR, 'evaluation_selection_ave_behavior.xlsx')
CONDS = ['A:全70特徴量', 'B:相関削減+RFE', 'C:相関削減+上位10']
RHO, TOP_N, RFE_SIZES, N_INNER, N_REPEAT = 0.9, 10, [50, 40, 30, 20, 10], 7, 10
PI, PJ = P.PI, P.PJ


def spearman_filter(X):
    """X: (行, 特徴量)。残す特徴量の番号を返す。並び順に見て、残したものと|ρ|≥RHOなら除く。"""
    rho = np.abs(np.nan_to_num(np.atleast_2d(spearmanr(X).statistic)))
    keep = []
    for j in range(X.shape[1]):
        if not keep or rho[j, keep].max() < RHO:
            keep.append(j)
    return np.array(keep)


def pair_hits(S, Y):
    """S: (..., 人, 45) のペアスコア、Y: (人, 10) の評定。当たり(同点は0.5)の合計と、使うペア数。"""
    dy = Y[:, PI] - Y[:, PJ]
    ok = np.abs(np.nan_to_num(dy)) > P.TOL
    hit = P.corr(S, np.nan_to_num(dy)) * ok
    return hit.sum((-1, -2)), ok.sum()


def scores(fn, X):
    """(..., 10, F) → ペアスコア (..., 45)。"""
    if getattr(fn, 'pairwise', False):
        return fn(X)[..., PI, PJ]
    g = fn(X)
    return g[..., PI] - g[..., PJ]


def select_rfe(model, X, Z, Y, cols, grp):
    sizes = [len(cols)] + [s for s in RFE_SIZES if s < len(cols)]

    def shrink(Xf, Zf, feats, size):
        """重要度の下位を除いて size 個にする(直前の学習の重要度を使う)。"""
        _, imp = P.FIT[model](Xf[..., feats], Zf)
        return feats[np.sort(np.argsort(-imp, kind='stable')[:size])]

    hit, num = np.zeros(len(sizes)), 0
    for f in range(N_INNER):
        tr, va = grp != f, grp == f
        feats = cols
        for k, size in enumerate(sizes):
            if size < len(feats):
                feats = shrink(X[tr], Z[tr], feats, size)
            fn, _ = P.FIT[model](X[tr][..., feats], Z[tr])
            h, n = pair_hits(scores(fn, X[va][..., feats]), Y[va])
            hit[k] += h
        num += n
    acc = hit / max(num, 1)
    best = min(sizes[k] for k in range(len(sizes)) if acc[k] >= acc.max() - 1e-12)
    feats = cols
    for size in sizes[1:]:
        if size < best:
            break
        feats = shrink(X, Z, feats, size)
    return feats


def select_top(model, X, Z, Y, cols, grp, seed):
    rng = np.random.default_rng(seed)
    drop = np.zeros(len(cols))
    for f in range(N_INNER):
        tr, va = grp != f, grp == f
        fn, _ = P.FIT[model](X[tr][..., cols], Z[tr])
        Xv, Yv = X[va][..., cols], Y[va]
        base, _ = pair_hits(scores(fn, Xv), Yv)
        for j in range(len(cols)):
            Xp = np.tile(Xv, (N_REPEAT, 1, 1, 1))                       # (繰り返し, 人, 10, F)
            for i in range(len(Xv)):
                used = np.flatnonzero(~np.isnan(Yv[i]))                  # 使う問題の中だけで入れ替える
                for r in range(N_REPEAT):
                    Xp[r, i, used, j] = Xv[i, rng.permutation(used), j]
            h, _ = pair_hits(scores(fn, Xp), Yv)
            drop[j] += base - h.mean()                                   # 当たりの数の減り(全組の合計)
    return cols[np.sort(np.argsort(-drop, kind='stable')[:TOP_N])]


def run_fold(u, target, model, users, Xs, Y, ORD):
    T = np.array([i for i in range(len(users)) if i != u])
    Yt, Xt, n_t = Y[target][T], Xs[T], len(T)
    base = np.nanmean(Yt, 0)
    Z = Yt - P.loo_mean(Yt)
    Xc, Xu = P.center_and_scale(Xt, Xs[u])
    grp = np.arange(n_t) % N_INNER
    kept = spearman_filter(Xc[~np.isnan(Z)])
    seed = zlib.crc32(f'{target}|{model}|{users[u]}'.encode())
    sel = {CONDS[0]: np.arange(Xc.shape[-1]),
           CONDS[1]: select_rfe(model, Xc, Z, Yt, kept, grp),
           CONDS[2]: select_top(model, Xc, Z, Yt, kept, grp, seed)}
    od, y = ORD[u], Y[target][u]
    res, chosen = [], []
    for cond, feats in sel.items():
        G, S_cv = np.zeros_like(Z), np.zeros((n_t, len(PI)))
        for f in range(N_INNER):   # 係数c
            fn, _ = P.FIT[model](Xc[grp != f][..., feats], Z[grp != f])
            G[grp == f], S = P.predict(fn, Xc[grp == f][..., feats], ORD[T][grp == f])
            S_cv[grp == f] = S[..., PI, PJ]
        c = P.scale_c(model, G, S_cv, Z)
        fn, _ = P.FIT[model](Xc[..., feats], Z)
        g, S = P.predict(fn, Xu[..., feats], od)
        d = pd.DataFrame({'target': target, 'model': model, 'cond': cond, 'user': users[u], 'q': np.arange(1, 11),
                          'order': od, 'y': y, 'base': base, 'g': g, 'c': c})
        d.loc[od == P.EXCLUDED_ORDER, 'g'] = np.nan
        d['_s'] = list(S)
        res.append(d)
        chosen.append({'target': target, 'model': model, 'cond': cond, 'user': users[u], 'n': len(feats),
                       'features': [P.FEATURES[j] for j in feats],
                       'corr_removed': [P.FEATURES[j] for j in range(Xc.shape[-1]) if j not in set(kept)]})
    return pd.concat(res, ignore_index=True), chosen


# ---------------------------------------------------------------- 集計
def judge(lo, hi):
    return '有意に高い' if lo > 0 else ('有意に低い' if hi < 0 else '差なし')


def evaluate(boot, pairs, kind):
    """kind='B'(行動のみ) / 'C'(問題の平均+行動)。正解率の表と、条件間の差の表を返す。"""
    score = 'dB' if kind == 'B' else 'dC'
    views = [('全ペア', None, 'dy', 0.0), ('本人の評定差1点以上', None, 'dy', 1.0), ('本人の評定差2点以上', None, 'dy', 2.0)]
    if kind == 'B':
        views += [('問題補正後の順', None, 'dz', 0.0), ('一致ペア', '一致', 'dy', 0.0), ('逆転ペア', '逆転', 'dy', 0.0)]
    acc, diff = [], []
    for view, cls, truth, gap in views:
        for t in P.TARGETS:
            for m in P.MODELS:
                cnt = {}
                for cond in CONDS:
                    q = pairs[(pairs['target'] == t) & (pairs['model'] == m) & (pairs['cond'] == cond)]
                    q = q if cls is None else q[q['cls'] == cls]
                    q = P.gap_pairs(q, gap) if gap else q
                    cnt[cond] = P.counts(q, score, truth)
                    pt, lo, hi, pv, n = boot.ratio(cnt[cond])
                    row = {'目標': t, 'モデル': m, '評価': view, '条件': cond, 'ペア正解率': pt, '95%CI下限': lo,
                           '95%CI上限': hi, '組数': n}
                    if kind == 'B':
                        row.update({'ベースライン(偶然)': 0.5, '判定(0.5に対して)': P.sig(lo, hi)})
                    else:
                        a = P.counts(q, 'dA', truth)
                        d, dlo, dhi, _ = boot.ratio_diff(cnt[cond], a)
                        row.update({'ベースライン(問題の平均のみ)': boot.ratio(a)[0], 'ベースラインとの差': d,
                                    '差の95%CI下限': dlo, '差の95%CI上限': dhi, '判定(基準に対して)': judge(dlo, dhi)})
                    acc.append(row)
                for a, b in [(1, 0), (2, 0), (2, 1)]:
                    d, lo, hi, pv = boot.ratio_diff(cnt[CONDS[a]], cnt[CONDS[b]])
                    diff.append({'目標': t, 'モデル': m, '評価': view, '比較': f'{CONDS[a]} − {CONDS[b]}', '差': d,
                                 '95%CI下限': lo, '95%CI上限': hi, 'p値': pv, '判定': judge(lo, hi)})
    return pd.DataFrame(acc), pd.DataFrame(diff)


def main(limit=None, out_dir=OUT_DIR):
    df = P.load_dataset()
    users = list(df['user'].drop_duplicates())
    U = len(users)
    Xs = df[P.FEATURES].to_numpy(float).reshape(U, 10, -1)
    Y = {t: df[t].to_numpy(float).reshape(U, 10) for t in P.TARGETS}
    ORD = df['order'].to_numpy().reshape(U, 10)
    out = Parallel(n_jobs=-1, verbose=5)(
        delayed(run_fold)(u, t, m, users, Xs, Y, ORD)
        for t in P.TARGETS for m in P.MODELS for u in range(limit or U))
    res = pd.concat([o[0] for o in out], ignore_index=True)
    chosen = pd.DataFrame([r for o in out for r in o[1]])
    test_users = users[:limit] if limit else users
    boot = P.Boot(test_users)
    pairs = pd.concat([P.build_pairs(x).assign(cond=cond) for cond, x in res.groupby('cond', sort=False)],
                      ignore_index=True)

    keys = ['target', 'model', 'cond']
    size = chosen.groupby(keys)['n'].agg(['mean', 'min', 'max']).reset_index()
    size.columns = ['目標', 'モデル', '条件', '個数_平均', '個数_最小', '個数_最大']
    sel = chosen[chosen['cond'] != CONDS[0]].explode('features')
    freq = sel.groupby(keys + ['features']).size().reset_index(name='選ばれた回数')
    freq.columns = ['目標', 'モデル', '条件', '特徴量', '選ばれた回数']
    freq = freq.sort_values(['目標', 'モデル', '条件', '選ばれた回数'], ascending=[True, True, True, False])
    one = chosen[(chosen['cond'] == CONDS[0]) & (chosen['target'] == P.TARGETS[0]) & (chosen['model'] == P.MODELS[0])]
    removed = one.explode('corr_removed')['corr_removed'].value_counts().rename_axis('特徴量').reset_index(name='除かれた回数')
    detail = res.drop(columns='_s')

    os.makedirs(out_dir, exist_ok=True)
    for kind, path, name in [('B', OUT_B, '行動のみ'), ('C', OUT_C, '問題の平均+行動')]:
        acc, diff = evaluate(boot, pairs, kind)
        over = pd.DataFrame([('評価', name), ('条件と手順', __doc__.strip()), ('特徴量の前処理', P.STD_NOTE),
                             ('検定', '人を単位としたブートストラップ10,000回。多重比較の補正なし(探索的)。'),
                             ('本人内スコア差・一致・逆転', '正解の評定値を見て分けるので、分析用。')], columns=['項目', '内容'])
        main_view = acc[acc['評価'] == '全ペア']
        table = main_view.pivot(index=['目標', 'モデル'], columns='条件', values='ペア正解率')[CONDS].reset_index()
        sheets = {'概要': over, '比較表_全ペア': table, 'ペア正解率': acc, '条件間の差': diff, '特徴量の個数': size,
                  '選ばれた回数': freq, '相関で除いた特徴量': removed, '予測値明細': detail}
        P.write_excel(os.path.join(out_dir, os.path.basename(path)), sheets)
        print('->', os.path.join(out_dir, os.path.basename(path)))


if __name__ == '__main__':
    main(limit=int(sys.argv[1]) if len(sys.argv) > 1 else None,
         out_dir=sys.argv[2] if len(sys.argv) > 2 else OUT_DIR)
