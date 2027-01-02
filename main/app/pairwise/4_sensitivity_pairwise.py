"""感度分析: 行動のみのスコア B の、一致・逆転・全体のペア正解率が、実装の細部でどれだけ動くかを調べる。

  条件(評価セット=6〜10問目、人を1人除くLOUO、スコアは本人の前半5問で中心化、cは使わない):
    線形:    罰則 C ∈ {0.01, 0.05(基準), 0.2, 1.0}、特徴量から問題の平均を引かない
    XGBoost: 順位ラベル {rank min(基準), rank dense, zを整数に丸めた値}、木の深さ {2, 3(基準), 4}、本数 {100, 200(基準), 400}、
             行・列の80%抽出で乱数 {0, 1, 2}
  各条件で、目標ごとに一致・逆転・全体のペア正解率(B)と95%CI・p値を出す。結果は evaluation_pairwise_behavior.xlsx に
  シート『感度分析』『感度分析まとめ』として追記する(同名のシートは置き換える)。
使い方: .venv-ml/bin/python main/app/pairwise/4_sensitivity_pairwise.py
"""
import importlib
import os
import sys

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from scipy.stats import rankdata
from sklearn.linear_model import LogisticRegression
from xgboost import XGBRanker

APP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, APP)
M = importlib.import_module('pairwise_common')

VARIANTS = (
    [('線形', f'C={c}' + ('(基準)' if c == 0.05 else ''), {'kind': 'lin', 'C': c}) for c in [0.01, 0.05, 0.2, 1.0]]
    + [('線形', '特徴量から問題の平均を引かない', {'kind': 'lin', 'C': 0.05, 'noq': True})]
    + [('XGBoost', '基準(rank min, 深さ3, 200本)', {'kind': 'xgb'}),
       ('XGBoost', 'ラベル=rank dense', {'kind': 'xgb', 'label': 'dense'}),
       ('XGBoost', 'ラベル=zを整数に丸めた値', {'kind': 'xgb', 'label': 'zint'}),
       ('XGBoost', '深さ2', {'kind': 'xgb', 'depth': 2}),
       ('XGBoost', '深さ4', {'kind': 'xgb', 'depth': 4}),
       ('XGBoost', '100本', {'kind': 'xgb', 'n': 100}),
       ('XGBoost', '400本', {'kind': 'xgb', 'n': 400})]
    + [('XGBoost', f'80%抽出 乱数{s}', {'kind': 'xgb', 'sub': 0.8, 'seed': s}) for s in (0, 1, 2)])


def make_fit(spec):
    PI, PJ = M.PI, M.PJ
    if spec['kind'] == 'lin':
        def fit(X, Z):
            D = X[:, PI, :] - X[:, PJ, :]
            dz = Z[:, PI] - Z[:, PJ]
            keep = np.abs(dz) > M.TOL
            Dm, lab = D[keep], dz[keep] > 0
            w = LogisticRegression(C=spec['C'], fit_intercept=False, max_iter=10000).fit(
                np.vstack([Dm, -Dm]), np.concatenate([lab, ~lab]).astype(int)).coef_[0]
            return lambda Xn: Xn @ w
        return fit

    def fit(X, Z):
        F = X.shape[-1]
        ok = ~np.isnan(Z)   # 除外した問題は学習に使わない
        if spec.get('label') == 'dense':
            lab = np.concatenate([rankdata(z[o], method='dense') - 1 for z, o in zip(Z, ok)])
        elif spec.get('label') == 'zint':
            lab = np.floor(Z[ok] - Z[ok].min())
        else:
            lab = np.concatenate([rankdata(z[o], method='min') - 1 for z, o in zip(Z, ok)])
        m = XGBRanker(objective='rank:pairwise', n_estimators=spec.get('n', 200), max_depth=spec.get('depth', 3),
                      learning_rate=0.05, tree_method='hist', lambdarank_pair_method='mean',
                      lambdarank_num_pair_per_sample=10, random_state=spec.get('seed', 0), n_jobs=1,
                      subsample=spec.get('sub', 1.0), colsample_bytree=spec.get('sub', 1.0))
        m.fit(X[ok], lab.astype(int), qid=np.repeat(np.arange(len(X)), ok.sum(1)))
        return lambda Xn: m.predict(Xn.reshape(-1, F)).reshape(Xn.shape[:-1])
    return fit


def fold(u, target, name, spec, users, Xs, Y, ORD):
    T = np.array([i for i in range(len(users)) if i != u])
    Yt, Xt, n_t = Y[target][T], Xs[T], len(T)
    base = np.nanmean(Yt, 0)
    Z = Yt - M.loo_mean(Yt)
    if spec.get('noq'):
        # 問題の平均の代わりに、全問まとめた平均を引く
        flat = Xt.reshape(-1, Xt.shape[-1])
        mean, sd = np.nanmean(flat, 0), np.nanstd(flat, axis=0, ddof=1)
        sd = np.where(sd > 0, sd, np.inf)
        Xc, Xte = (np.nan_to_num(np.clip((v - mean) / sd, -M.CLIP_Z, M.CLIP_Z)) for v in (Xt, Xs[u]))
    else:
        Xc, Xte = M.center_and_scale(Xt, Xs[u])
    g = M.center_front(make_fit(spec)(Xc, Z)(Xte), ORD[u])
    return pd.DataFrame({'target': target, 'model': name, 'user': users[u], 'q': np.arange(1, 11), 'order': ORD[u],
                         'y': Y[target][u], 'base': base, 'g': g, 'c': 0.0})


def main():
    df = M.load_dataset()
    users = list(df['user'].drop_duplicates())
    U = len(users)
    Xs = df[M.FEATURES].to_numpy(float).reshape(U, 10, -1)
    Y = {t: df[t].to_numpy(float).reshape(U, 10) for t in M.TARGETS}
    ORD = df['order'].to_numpy().reshape(U, 10)
    boot = M.Boot(users)
    rows = []
    for fam, name, spec in VARIANTS:
        res = pd.concat(Parallel(n_jobs=-1)(delayed(fold)(u, t, f'{fam}|{name}', spec, users, Xs, Y, ORD)
                                            for t in M.TARGETS for u in range(U)), ignore_index=True)
        pairs = M.build_pairs(res)
        pairs = pairs[pairs['ev']]
        for t in M.TARGETS:
            p = pairs[pairs['target'] == t]
            for cls in ['一致', '逆転', '全体']:
                pc = p if cls == '全体' else p[p['cls'] == cls]
                pt, lo, hi, pv, n = boot.ratio(M.counts(pc, 'dB'))
                rows.append({'モデル': fam, '条件': name, '目標': t, 'ペアの種類': cls, 'ペア正解率(B)': pt, '95%CI下限': lo,
                             '95%CI上限': hi, 'p値(0.5に対して)': pv, '判定': M.sig(lo, hi), '組数': n})
        print(fam, name, 'done', flush=True)
    sens = pd.DataFrame(rows)
    summ = sens.groupby(['モデル', '目標', 'ペアの種類']).agg(
        条件数=('ペア正解率(B)', 'size'), 最小=('ペア正解率(B)', 'min'), 中央値=('ペア正解率(B)', 'median'), 最大=('ペア正解率(B)', 'max'),
        有意に高い条件数=('判定', lambda v: int((v == '0.5より有意に高い').sum()))).reset_index()
    summ['有意に高い条件の割合'] = summ['有意に高い条件数'] / summ['条件数']
    path = os.path.join(M.OUT_DIR, 'evaluation_pairwise_behavior.xlsx')
    with pd.ExcelWriter(path, engine='openpyxl', mode='a', if_sheet_exists='replace') as xw:
        for nm, d in [('感度分析', sens), ('感度分析まとめ', summ)]:
            d.to_excel(xw, sheet_name=nm, index=False)
            ws = xw.sheets[nm]
            ws.freeze_panes = 'A2'
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = min(max(10, max(len(str(c.value or '')) for c in col[:200]) + 2), 50)
    print('->', path, len(sens), len(summ))


if __name__ == '__main__':
    main()
