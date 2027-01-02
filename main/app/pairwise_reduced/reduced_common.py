"""相関の強い特徴量を置換重要度で削減した版の共通部分。70特徴量を全て使う版は ../pairwise/。

分割(テストする1人)・目標・モデルごとに、訓練用の42人だけで次を行う。
  ① |Spearman相関|が0.9以上でつながる特徴量をグループにする(評定は使わない)
  ② 2個以上のグループの特徴量を1個ずつ並べ替え、内側の7分割でペア正解率の低下(置換重要度)を求める
     (モデルは70特徴量で学習する)
  ③ 各グループで置換重要度が最も高い1個だけを残し、残した特徴量で学習し直して予測する
学習・予測・係数c・置換重要度・集計の処理は ../pairwise/pairwise_common.py と同じものを使う。
"""
import importlib.util
import os
import sys
import zlib

import numpy as np
import pandas as pd
from joblib import Parallel, delayed

HERE = os.path.dirname(os.path.abspath(__file__))
FULL = os.path.join(os.path.dirname(HERE), 'pairwise')
sys.path[:0] = [HERE, FULL]
import pairwise_common as P  # noqa: E402

OUT_DIR = os.path.join(HERE, 'output')
ORIG_FIT = dict(P.FIT)
N_INNER, N_REPEAT = 7, 10


def pair_hits(fn, X, Y):
    """X: (..., 人, 10, F)、Y: (人, 10)。順序が合ったペア数(スコア同点は0.5)。"""
    S = fn(X)[..., P.PI, P.PJ] if getattr(fn, 'pairwise', False) else None
    if S is None:
        g = fn(X)
        S = g[..., P.PI] - g[..., P.PJ]
    dy = np.nan_to_num(Y[:, P.PI] - Y[:, P.PJ])
    return (P.corr(S, dy) * (np.abs(dy) > P.TOL)).sum((-1, -2))


def choose_features(model, X, Z, Y, groups, seed):
    """残す特徴量の番号を返す。X: 訓練用の人の前処理後の特徴量(人, 10, F)。"""
    cand = [j for g in groups if len(g) > 1 for j in g]
    rng = np.random.default_rng(seed)
    part = np.arange(len(X)) % N_INNER
    drop = dict.fromkeys(cand, 0.0)
    for f in range(N_INNER):
        tr, va = part != f, part == f
        fn, _ = ORIG_FIT[model](X[tr], Z[tr])
        Xv, Yv = X[va], Y[va]
        base = pair_hits(fn, Xv, Yv)
        for j in cand:
            Xp = np.tile(Xv, (N_REPEAT, 1, 1, 1))
            for i in range(len(Xv)):
                used = np.flatnonzero(~np.isnan(Yv[i]))            # 使う問題の中だけで入れ替える
                for r in range(N_REPEAT):
                    Xp[r, i, used, j] = Xv[i, rng.permutation(used), j]
            drop[j] += base - pair_hits(fn, Xp, Yv).mean()
    return np.array(sorted(g[0] if len(g) == 1 else max(g, key=lambda j: drop[j]) for g in groups))


def restricted_fit(model, keep):
    """70特徴量を受け取り、keepの列だけで学習・予測する学習関数。"""
    def fit(X, Z):
        fn, imp = ORIG_FIT[model](X[..., keep], Z)

        def narrowed(Xn):
            return fn(Xn[..., keep])

        narrowed.pairwise = getattr(fn, 'pairwise', False)
        narrowed.model = fn.model
        full = np.full(X.shape[-1], np.nan)          # NaN = 削減した特徴量
        full[keep] = imp
        return narrowed, full
    return fit


def run_fold(u, target, model, users, Xs, Y, ORD, need_c, need_perm):
    T = np.array([i for i in range(len(users)) if i != u])
    Yt = Y[target][T]
    X = P.center_and_scale(Xs[T], Xs[u])[0]
    seed = zlib.crc32(f'{target}|{model}|{users[u]}'.encode())
    keep = choose_features(model, X, Yt - P.loo_mean(Yt), Yt, P.feature_groups(Xs[T]), seed)
    P.FIT[model] = restricted_fit(model, keep)
    try:
        return P.run_fold(u, target, model, users, Xs, Y, ORD, need_c, need_perm, [np.array([j]) for j in keep])
    finally:
        P.FIT[model] = ORIG_FIT[model]


def run_all(need_c, need_perm, limit=None):
    df = P.load_dataset()
    users = list(df['user'].drop_duplicates())
    U = len(users)
    Xs = df[P.FEATURES].to_numpy(float).reshape(U, 10, -1)
    Y = {t: df[t].to_numpy(float).reshape(U, 10) for t in P.TARGETS}
    ORD = df['order'].to_numpy().reshape(U, 10)
    results = Parallel(n_jobs=-1, verbose=3)(
        delayed(run_fold)(u, t, m, users, Xs, Y, ORD, need_c, need_perm)
        for t in P.TARGETS for m in P.MODELS for u in range(limit or U))
    res = pd.concat([r[0] for r in results], ignore_index=True)
    imp = pd.concat([r[1] for r in results], ignore_index=True)
    perm = pd.concat([r[2] for r in results], ignore_index=True) if need_perm else None
    return (users[:limit] if limit else users), res, imp, perm


# ---------------------------------------------------------------- 70特徴量版との比較
def read_side_by_side(path, sheet):
    """モデルごとに横に並べたシートを、model列を持つ1つの表にする。"""
    raw = pd.read_excel(path, sheet_name=sheet, header=None)
    starts = [i for i, v in enumerate(raw.iloc[0]) if isinstance(v, str)]
    out = []
    for k, s in enumerate(starts):
        e = starts[k + 1] if k + 1 < len(starts) else raw.shape[1]
        head = raw.iloc[1, s:e]
        d = raw.iloc[2:, s:e].loc[:, head.notna().to_numpy()]
        d.columns = head.dropna()
        out.append(d.dropna(how='all').assign(model=raw.iloc[0, s]))
    return pd.concat(out, ignore_index=True)


def saved_pairs(path):
    """保存済みの予測値明細(とRFのペア予測明細)から、ペアの表を作り直す。"""
    res = read_side_by_side(path, '予測値明細')
    if 'c' not in res:
        res['c'] = 0.0
    for col in ['q', 'order', 'y', 'base', 'g', 'c']:
        res[col] = res[col].astype(float)
    res['user'] = res['user'].astype(str)
    rf = pd.read_excel(path, sheet_name='RFのペア予測明細', dtype={'user': str})
    pos = {(i + 1, j + 1): (i, j) for i, j in zip(P.PI, P.PJ)}
    S = {}
    for (t, u), x in rf.groupby(['target', 'user']):
        M = np.zeros((10, 10))
        for qi, qj, v in zip(x['q_i'], x['q_j'], x['score']):
            i, j = pos[(qi, qj)]
            M[i, j], M[j, i] = v, -v
        S[(t, u)] = M
    res = res.sort_values(['target', 'model', 'user', 'q']).reset_index(drop=True)
    g = res['g'].fillna(0).to_numpy()
    res['_s'] = [S[(t, u)][int(q) - 1] if m == 'RF' else g[k] - g[k - int(q) + 1:k - int(q) + 11]
                 for k, (t, m, u, q) in enumerate(zip(res['target'], res['model'], res['user'], res['q']))]
    return P.build_pairs(res)


def compare_sheet(boot, reduced, full, score):
    rows = []
    for t in P.TARGETS:
        for m in P.MODELS:
            a, b = (P.counts(p[(p['target'] == t) & (p['model'] == m)], score) for p in (reduced, full))
            d, lo, hi, pv = boot.ratio_diff(a, b)
            rows.append({'目標': t, 'モデル': m, '70特徴量': boot.ratio(b)[0], '削減版': boot.ratio(a)[0], '差(削減版−70特徴量)': d,
                         '95%CI下限': lo, '95%CI上限': hi, 'p値': pv,
                         '判定': '有意に高い' if lo > 0 else ('有意に低い' if hi < 0 else '差なし'),
                         '70特徴量_人ごと平均': (b['c'] / b['n']).mean(), '削減版_人ごと平均': (a['c'] / a['n']).mean()})
    return pd.DataFrame(rows)


def removed_sheet(imp):
    """グループに入ったことのある特徴量ごとに、削減された分割の数。"""
    s = imp.assign(removed=imp['importance'].isna()).groupby(['target', 'model', 'feature'], sort=False)['removed'].sum()
    s = s[s > 0].reset_index()
    return s.rename(columns={'target': '目標', 'model': 'モデル', 'feature': '特徴量', 'removed': '削減された分割数'})


def main(script, filename, score, limit=None, out_dir=OUT_DIR):
    """70特徴量版の評価スクリプトを、削減版の学習に差し替えて実行し、削減の内容と70特徴量版との差を追記する。"""
    spec = importlib.util.spec_from_file_location('full_' + script, os.path.join(FULL, script + '.py'))
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    kept = {}

    def patched_run_all(need_c, need_perm, limit=None):
        kept['users'], res, kept['imp'], perm = run_all(need_c, need_perm, limit)
        kept['pairs'] = P.build_pairs(res)
        return kept['users'], res, kept['imp'], perm

    P.run_all = patched_run_all
    out = os.path.join(out_dir, filename)
    ev.main(limit=limit, out=out)

    full = saved_pairs(os.path.join(FULL, 'output', filename))
    full = full[full['user'].isin(kept['users'])]
    comp = compare_sheet(P.Boot(kept['users']), kept['pairs'], full, score)

    from openpyxl import load_workbook
    wb = load_workbook(out)
    ws = wb['概要']
    for row in ws.iter_rows(min_row=2):
        if row[0].value == 'モデル':
            row[1].value = row[1].value.replace('70特徴量', '相関グループを置換重要度で1個に削減した特徴量')
        if row[0].value == '置換重要度':
            row[1].value = '残した特徴量を1個ずつ並べ替えたときの、テストする人の正解率の低下。'
    ws.append(['特徴量の削減', '|Spearman相関|が0.9以上でつながる特徴量のうち、訓練用の人の内側7分割で置換重要度が最も高い1個だけを残す。'
               'グループも代表も分割・目標・モデルごとに訓練用の人だけで決める。内側の検証と係数cは、同じ訓練用の人を使うので完全には独立でない。'])
    if '特徴量グループ' in wb.sheetnames:
        del wb['特徴量グループ']
    wb.save(out)
    extra = {'70特徴量との差': comp, '削減した特徴量': removed_sheet(kept['imp'])}
    tmp = out + '.extra.xlsx'
    P.write_excel(tmp, extra)
    wb, src = load_workbook(out), load_workbook(tmp)
    for name in src.sheetnames:
        ws = wb.create_sheet(name, 1)
        for row in src[name].iter_rows():
            for c in row:
                new = ws.cell(c.row, c.column, c.value)
                if c.has_style:
                    new.font, new.fill, new.alignment = c.font.copy(), c.fill.copy(), c.alignment.copy()
        for k, dim in src[name].column_dimensions.items():
            ws.column_dimensions[k].width = dim.width
        ws.freeze_panes = src[name].freeze_panes
    wb.save(out)
    os.remove(tmp)
    print(comp.round(3).to_string(index=False))
