"""M3(本人内ペアワイズ学習)の評価。70特徴量、少数解答での個人適応(k=0〜5)、一致・逆転ペア。

【モデル】 ŷ = base_q + b̂ + c·g(x̃)
  base_q  訓練用の人(42人)が、その問題に付けた評定値の平均(問題補正)。
  g(x̃)  本人内ペアワイズ学習のスコア。同じ人の2問で、z = y − base_q(その人を除く問題の平均)が大きいほうに高いスコアを付ける。
          x̃ = 本人の前半5問で標準化(±5)した特徴量 − 訓練用の人の同じ問題の平均。スコアは本人の前半5問の平均を引いて中心化。
          学習器: 線形(同じ人の2問の差へのロジスティック回帰、切片なし、C=0.05)と XGBoost 順位学習(rank:pairwise)。
  c       スコアを点数に直す係数。訓練用42人を7組に分け、学習に使っていない組のスコアで、残差 r(本人の水準を除く)へ
          原点を通る直線を当てはめて求める。負なら0。
  b̂      本人補正。b̂ = Σ_S(y − base_q − c·g) ÷ (k+λ)  (S=解いた順の最初のk問、k=0なら0)、λ=σ²_ε/σ²_b。予測は1〜7に収める。
【評価】 人を1人除くLOUO(43回)。評価セット=6〜10問目(kによらず同じ5問)。ペアは同じ人の2問。
  スコア A=問題の平均の順(行動なし) B=行動のみ(g) C=問題の平均+行動(base_q + c·g)。
  一致ペア=本人の順が問題の平均の順と同じ向き、逆転ペア=逆向き。問題の平均が同じペアは『全体』にだけ入る。
  検定は人を単位としたブートストラップ(10,000回)。多重比較の補正なし(探索的)。
使い方: .venv-ml/bin/python main/app/4_evaluation_pairwise.py → output/evaluation_v4_pairwise.xlsx
"""
import json
import os
import re
import sys
import warnings

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from scipy.stats import kendalltau, rankdata, spearmanr
from sklearn.linear_model import LogisticRegression
from xgboost import XGBRanker

APP = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(APP, '..', '..'))
sys.path.insert(0, APP)
import eval_v3_common as C3  # noqa: E402
import features_hw as HW  # noqa: E402

warnings.filterwarnings('ignore')
FV2 = C3.FV2
FEATURES = list(FV2.FEATURES) + list(HW.HW_FEATURES)
TARGETS = ['ICL', 'ECL', 'GCL', 'ME']
MODELS = ['線形', 'XGBoost']
KS = [0, 1, 2, 3, 4, 5]
FRONT, CLIP_Z, LAMBDA_MAX, N_FOLD_C, LINEAR_C, N_BOOT = 5, 5.0, 50.0, 7, 0.05, 10000
OUT = os.path.join(APP, 'output', 'evaluation_v4_pairwise.xlsx')
PI, PJ = np.triu_indices(10, 1)
TOL = 1e-9


# ---------------------------------------------------------------- データ
def load_dataset(data_dir=os.path.join(ROOT, 'data')):
    raw = FV2.extract_all_v2(data_dir)
    raw['user'] = raw['user'].astype(str)
    hw = HW.extract_hw_all(data_dir)
    hw['user'] = hw['user'].astype(str)
    df = raw.merge(hw, on=['user', 'q'], how='inner', validate='one_to_one')
    st = []
    for d in sorted(os.listdir(data_dir)):
        bdir = os.path.join(data_dir, d, 'basic')
        if not os.path.isdir(bdir):
            continue
        for name in os.listdir(bdir):
            m = re.fullmatch(r'Q(\d+)\.json', name)
            if m:
                b = json.load(open(os.path.join(bdir, name), encoding='utf-8'))
                if b.get('start') is not None:
                    st.append({'user': str(b.get('userNumber', d)), 'q': int(m.group(1)), 'start': b['start']})
    df = df.merge(pd.DataFrame(st), on=['user', 'q'], how='left', validate='one_to_one')
    assert len(df) == len(raw) and df['start'].notna().all()
    df = df.sort_values(['user', 'q']).reset_index(drop=True)
    df['order'] = df.groupby('user')['start'].rank(method='first').astype(int)
    assert (df.groupby('user')['q'].nunique() == 10).all() and len(FEATURES) == 70
    return df


def standardize_front(df):
    ref = df[df['order'] <= FRONT].groupby('user')[FEATURES]
    mean, sd = ref.mean().reindex(df['user']).to_numpy(), ref.std().reindex(df['user']).to_numpy()
    with np.errstate(divide='ignore', invalid='ignore'):
        z = (df[FEATURES].to_numpy(float) - mean) / sd
    z[~np.isfinite(z)] = 0.0
    return np.clip(z, -CLIP_Z, CLIP_Z)


# ---------------------------------------------------------------- 学習器
def fit_linear(X, Z):
    D = X[:, PI, :] - X[:, PJ, :]
    dz = Z[:, PI] - Z[:, PJ]
    keep = np.abs(dz) > TOL
    Dm, lab = D[keep], dz[keep] > 0
    w = LogisticRegression(C=LINEAR_C, fit_intercept=False, max_iter=10000).fit(
        np.vstack([Dm, -Dm]), np.concatenate([lab, ~lab]).astype(int)).coef_[0]
    return lambda Xn: Xn @ w


def fit_xgb(X, Z):
    U, _, F = X.shape
    lab = np.vstack([rankdata(z, method='min') - 1 for z in Z]).astype(int).reshape(-1)
    m = XGBRanker(objective='rank:pairwise', n_estimators=200, max_depth=3, learning_rate=0.05, tree_method='hist',
                  lambdarank_pair_method='mean', lambdarank_num_pair_per_sample=10, random_state=0, n_jobs=1)
    m.fit(X.reshape(-1, F), lab, qid=np.repeat(np.arange(U), 10))
    return lambda Xn: m.predict(Xn.reshape(-1, F)).reshape(Xn.shape[:-1])


FIT = {'線形': fit_linear, 'XGBoost': fit_xgb}


def center_front(g, order):
    """スコアgを、本人の解いた順の最初の5問の平均で中心化する(g: (...,10)、order: (...,10))。"""
    m = (order <= FRONT)
    return g - (g * m).sum(-1, keepdims=True) / m.sum(-1, keepdims=True)


def var_comp(Y):
    n = Y.shape[0]
    dev = Y - Y.mean(0)
    b = dev.mean(1)
    s2e = float(((dev - b[:, None]) ** 2).sum()) / ((n - 1) * 9)
    s2b = float(b.var(ddof=1)) - s2e / 10
    return min(s2e / max(s2b, 1e-3), LAMBDA_MAX), s2e, s2b


def run_fold(u, target, model, users, Xs, Y, ORD):
    n = len(users)
    T = np.array([i for i in range(n) if i != u])
    Yt, Xt, n_t = Y[target][T], Xs[T], len(T)
    base = Yt.mean(0)
    Z = Yt - (Yt.sum(0) - Yt) / (n_t - 1)                # 訓練用の人の z(その人を除く問題の平均)
    Xc = Xt - (Xt.sum(0) - Xt) / (n_t - 1)
    ORDt = ORD[T]
    # 係数 c: 訓練用の人を7組に分け、学習に使っていない組のスコアで決める
    grp = np.arange(n_t) % N_FOLD_C
    G = np.zeros_like(Z)
    for f in range(N_FOLD_C):
        fn = FIT[model](Xc[grp != f], Z[grp != f])
        G[grp == f] = center_front(fn(Xc[grp == f]), ORDt[grp == f])
    Rr = Z - Z.mean(1, keepdims=True)
    c = max(float((G * Rr).sum() / max((G ** 2).sum(), 1e-12)), 0.0)
    lam, s2e, s2b = var_comp(Yt)
    fn = FIT[model](Xc, Z)
    od, y = ORD[u], Y[target][u]
    g = center_front(fn(Xs[u] - Xt.mean(0)), od)
    d = pd.DataFrame({'target': target, 'model': model, 'user': users[u], 'q': np.arange(1, 11), 'order': od, 'y': y,
                      'base': base, 'g': g, 'c': c, 'lambda': lam})
    for k in KS:
        s = od <= k
        d[f'B1_k{k}'] = np.clip(base + (y - base)[s].sum() / (k + lam), 1, 7)
        d[f'M3_k{k}'] = np.clip(base + (y - base - c * g)[s].sum() / (k + lam) + c * g, 1, 7)
        if k >= 1:
            d[f'B0_k{k}'] = y[s].mean()
    return d


# ---------------------------------------------------------------- ペアの評価
def build_pairs(res):
    out = []
    for (t, m, u), x in res.groupby(['target', 'model', 'user'], sort=False):
        y, b, g, o, c = x['y'].to_numpy(), x['base'].to_numpy(), x['g'].to_numpy(), x['order'].to_numpy(), x['c'].iloc[0]
        out.append(pd.DataFrame({'target': t, 'model': m, 'user': u, 'ev': (o[PI] > FRONT) & (o[PJ] > FRONT),
                                 'dy': y[PI] - y[PJ], 'dA': b[PI] - b[PJ], 'dB': g[PI] - g[PJ],
                                 'dC': (b[PI] - b[PJ]) + c * (g[PI] - g[PJ])}))
    p = pd.concat(out, ignore_index=True)
    p['dz'] = p['dy'] - p['dA']
    sg = np.sign(p['dy']) * np.sign(p['dA'])
    p['cls'] = np.where(np.abs(p['dA']) <= TOL, '平均が同じ', np.where(sg > 0, '一致', np.where(sg < 0, '逆転', '')))
    return p


def corr(s, d):
    return 0.5 * (1 + np.sign(s) * np.sign(d))


def counts(p, score, truth='dy', weight=None):
    """人ごとの (正解数, 組数)。真の値が同点のペアは除く。weight='abs' なら |真の差| で重み付け。"""
    q = p[np.abs(p[truth]) > TOL]
    w = np.abs(q[truth]) if weight == 'abs' else 1.0
    cc = pd.DataFrame({'user': q['user'], 'c': corr(q[score], q[truth]) * w, 'n': w * np.ones(len(q))})
    return cc.groupby('user')[['c', 'n']].sum()


class Boot:
    def __init__(self, users):
        self.users = list(users)
        self.idx = np.random.default_rng(0).integers(0, len(self.users), size=(N_BOOT, len(self.users)))

    def ratio(self, cnt):
        cnt = cnt.reindex(self.users).fillna(0)
        c, n = cnt['c'].to_numpy(), cnt['n'].to_numpy()
        r = c[self.idx].sum(1) / np.maximum(n[self.idx].sum(1), 1e-12)
        pt = c.sum() / max(n.sum(), 1e-12)
        lo, hi = np.percentile(r, [2.5, 97.5])
        return pt, lo, hi, max(min(2 * min((r <= .5).mean(), (r >= .5).mean()), 1.0), 1 / N_BOOT), int(round(n.sum()))

    def ratio_diff(self, a, b):
        a, b = a.reindex(self.users).fillna(0), b.reindex(self.users).fillna(0)
        ra = a['c'].to_numpy()[self.idx].sum(1) / np.maximum(a['n'].to_numpy()[self.idx].sum(1), 1e-12)
        rb = b['c'].to_numpy()[self.idx].sum(1) / np.maximum(b['n'].to_numpy()[self.idx].sum(1), 1e-12)
        d = ra - rb
        pt = a['c'].sum() / a['n'].sum() - b['c'].sum() / b['n'].sum()
        lo, hi = np.percentile(d, [2.5, 97.5])
        return pt, lo, hi, max(min(2 * min((d <= 0).mean(), (d >= 0).mean()), 1.0), 1 / N_BOOT)

    def mean(self, v, ref=None):
        v = pd.Series(v).reindex(self.users).dropna()
        ix = np.random.default_rng(1).integers(0, len(v), size=(N_BOOT, len(v)))
        m = v.to_numpy()[ix].mean(1)
        lo, hi = np.percentile(m, [2.5, 97.5])
        return v.mean(), lo, hi, len(v)


SCORES = {'A:問題の平均の順': 'dA', 'B:行動のみ': 'dB', 'C:問題の平均+行動': 'dC'}


def sig(lo, hi):
    return '0.5より有意に高い' if lo > .5 else ('0.5より有意に低い' if hi < .5 else '差なし')


def pair_sheets(pairs, boot):
    main, cd, cmpA, gap, wconf = [], [], [], [], []
    for t in TARGETS:
        for m in MODELS:
            p = pairs[(pairs['target'] == t) & (pairs['model'] == m)]
            for scope, pp in [('評価セット(6〜10問目)', p[p['ev']]), ('全10問', p)]:
                for sn, sc in SCORES.items():
                    pt, lo, hi, pv, n = boot.ratio(counts(pp, sc))
                    main.append({'目標': t, 'モデル': m, '範囲': scope, 'スコア': sn, '正解とする順位': 'y(評定値)', 'ペア正解率': pt,
                                 '95%CI下限': lo, '95%CI上限': hi, 'p値(0.5に対して)': pv, '判定': sig(lo, hi), '組数': n})
                pt, lo, hi, pv, n = boot.ratio(counts(pp, 'dB', 'dz'))
                main.append({'目標': t, 'モデル': m, '範囲': scope, 'スコア': 'B:行動のみ', '正解とする順位': 'z(問題補正後)',
                             'ペア正解率': pt, '95%CI下限': lo, '95%CI上限': hi, 'p値(0.5に対して)': pv, '判定': sig(lo, hi), '組数': n})
            e = p[p['ev']]
            for cls in ['一致', '逆転', '全体']:
                pc = e if cls == '全体' else e[e['cls'] == cls]
                for sn, sc in SCORES.items():
                    pt, lo, hi, pv, n = boot.ratio(counts(pc, sc))
                    cd.append({'目標': t, 'モデル': m, 'ペアの種類': cls, 'スコア': sn, 'ペア正解率': pt, '95%CI下限': lo, '95%CI上限': hi,
                               'p値(0.5に対して)': pv, '判定': sig(lo, hi), '組数': n})
            ca, cc = counts(e, 'dC'), counts(e, 'dA')
            d, lo, hi, pv = boot.ratio_diff(ca, cc)
            cmpA.append({'目標': t, 'モデル': m, 'C−A(全体の正解率の差)': d, '95%CI下限': lo, '95%CI上限': hi, 'p値': pv,
                         '判定': 'Cが有意に良い' if lo > 0 else ('Cが有意に悪い' if hi < 0 else '差なし')})
            # 難易度差(|問題の平均の差|)による層別
            bins = [(0, 0.25), (0.25, 0.5), (0.5, 1.0), (1.0, 99)]
            for lo_b, hi_b in bins:
                pb = e[(np.abs(e['dA']) >= lo_b) & (np.abs(e['dA']) < hi_b) & (e['cls'] != '平均が同じ')]
                for sn, sc in [('A:問題の平均の順', 'dA'), ('B:行動のみ', 'dB'), ('C:問題の平均+行動', 'dC')]:
                    pt, lo, hi, pv, n = boot.ratio(counts(pb, sc))
                    gap.append({'目標': t, 'モデル': m, '問題の平均の差の範囲': f'{lo_b}以上{hi_b}未満' if hi_b < 99 else f'{lo_b}以上',
                                'スコア': sn, 'ペア正解率': pt, '95%CI下限': lo, '95%CI上限': hi, '組数': n})
            # 重み付き・自信度
            for sn, sc in [('B:行動のみ', 'dB'), ('C:問題の平均+行動', 'dC')]:
                pt, lo, hi, pv, n = boot.ratio(counts(e, sc, weight='abs'))
                wconf.append({'目標': t, 'モデル': m, 'スコア': sn, '指標': '評定値の差で重み付けした正解率', '値': pt, '95%CI下限': lo, '95%CI上限': hi,
                              '組数(重みの和)': n})
                thr = np.abs(e[sc]).quantile
                for frac in [1.0, 0.5, 0.25]:
                    keep = e[np.abs(e[sc]) >= np.abs(e[sc]).quantile(1 - frac)] if frac < 1 else e
                    pt, lo, hi, pv, n = boot.ratio(counts(keep, sc))
                    wconf.append({'目標': t, 'モデル': m, 'スコア': sn, '指標': f'スコア差が大きい上位{int(frac * 100)}%のペアだけ', '値': pt,
                                  '95%CI下限': lo, '95%CI上限': hi, '組数(重みの和)': n})
    return (pd.DataFrame(main), pd.DataFrame(cd), pd.DataFrame(cmpA), pd.DataFrame(gap), pd.DataFrame(wconf))


def rank_sheet(res, boot):
    rows = []
    r = res[res['order'] > FRONT]
    for t in TARGETS:
        for m in MODELS:
            x = r[(r['target'] == t) & (r['model'] == m)]
            per = {s: {'tau': {}, 'rho': {}, 'top1': {}, 'chance': {}} for s in SCORES}
            for u, d in x.groupby('user'):
                y = d['y'].to_numpy()
                sc = {'A:問題の平均の順': d['base'].to_numpy(), 'B:行動のみ': d['g'].to_numpy(),
                      'C:問題の平均+行動': (d['base'] + d['c'] * d['g']).to_numpy()}
                for sn, s in sc.items():
                    if np.ptp(y) > 0 and np.ptp(s) > 0:
                        per[sn]['tau'][u] = kendalltau(s, y)[0]
                        per[sn]['rho'][u] = spearmanr(s, y)[0]
                    per[sn]['top1'][u] = float(y[int(np.argmax(s))] == y.max())
                    per[sn]['chance'][u] = (y == y.max()).sum() / len(y)
            for sn in SCORES:
                for key, nm in [('tau', '人ごとのKendall τ-b'), ('rho', '人ごとのSpearman ρ'), ('top1', 'Top-1命中率')]:
                    mean, lo, hi, n = boot.mean(per[sn][key])
                    row = {'目標': t, 'モデル': m, 'スコア': sn, '指標': nm, '平均': mean, '95%CI下限': lo, '95%CI上限': hi, '人数': n}
                    if key == 'top1':
                        row['偶然の水準'] = float(np.mean(list(per[sn]['chance'].values())))
                    rows.append(row)
    return pd.DataFrame(rows)


def mae_sheet(res):
    rows = []
    r = res[res['order'] > FRONT]
    for t in TARGETS:
        for m in MODELS:
            x = r[(r['target'] == t) & (r['model'] == m)].sort_values(['user', 'q']).reset_index(drop=True)
            y, user = x['y'].to_numpy(), x['user']
            for k in KS:
                e3, e1 = np.abs(y - x[f'M3_k{k}']).to_numpy(), np.abs(y - x[f'B1_k{k}']).to_numpy()
                d, lo, hi, p = C3.cluster_bootstrap_diff(user, e1, e3)
                pu = pd.DataFrame({'u': user, 'a': e3, 'b': e1}).groupby('u').mean()
                row = {'目標': t, 'モデル': m, 'k': k, 'MAE M3': e3.mean(), 'MAE B1(行動なし)': e1.mean(),
                       'MAE B0(本人のk問の平均)': np.abs(y - x[f'B0_k{k}']).mean() if k >= 1 else np.nan,
                       '改善量(B1−M3)': d, '改善率(%)': 100 * d / e1.mean(), '95%CI下限': lo, '95%CI上限': hi, 'p値': p,
                       '判定': 'M3が有意に良い' if lo > 0 else ('M3が有意に悪い' if hi < 0 else '差なし'),
                       'M3が良かった人数': int((pu['a'] < pu['b']).sum()), '人数': len(pu)}
                rows.append(row)
    return pd.DataFrame(rows)


def write_excel(path, sheets):
    from openpyxl.styles import Alignment, Font, PatternFill
    with pd.ExcelWriter(path, engine='openpyxl') as xw:
        for name, df in sheets.items():
            df.to_excel(xw, sheet_name=name[:31], index=False)
            ws = xw.sheets[name[:31]]
            ws.freeze_panes = 'A2'
            for c in ws[1]:
                c.font, c.fill, c.alignment = Font(bold=True), PatternFill('solid', fgColor='DDE6F0'), Alignment(wrap_text=True)
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = min(max(10, max(len(str(c.value or '')) for c in col[:200]) + 2), 60)


def main():
    df = load_dataset()
    users = list(df['user'].drop_duplicates())
    U = len(users)
    Xs = standardize_front(df).reshape(U, 10, -1)
    Y = {t: df[t].to_numpy(float).reshape(U, 10) for t in TARGETS}
    ORD = df['order'].to_numpy().reshape(U, 10)
    res = pd.concat(Parallel(n_jobs=-1, verbose=3)(
        delayed(run_fold)(u, t, m, users, Xs, Y, ORD) for t in TARGETS for m in MODELS for u in range(U)), ignore_index=True)
    boot = Boot(users)
    pairs = build_pairs(res)
    main_s, cd_s, cmp_s, gap_s, wc_s = pair_sheets(pairs, boot)
    cfg = res.groupby(['target', 'model', 'user'])[['c', 'lambda']].first().reset_index().groupby(['target', 'model']).agg(
        平均c=('c', 'mean'), c_0の人数=('c', lambda v: int((v <= 0).sum())), 平均lambda=('lambda', 'mean')).reset_index()
    over = pd.DataFrame([
        ('目的', 'M3(本人内ペアワイズ学習)を軸に、70特徴量で、同じ人の2問のどちらが高負荷かの予測と、少数解答での個人適応を評価する。'),
        ('モデル', 'ŷ=base_q+b̂+c·g。g=ペアワイズ学習のスコア(線形・XGBoost)、c=点数への換算係数、b̂=本人補正(k問の回答から、λで縮小)。'),
        ('評価', '人を1人除くLOUO(43回)。評価セット=解いた順の6〜10問目(kによらず同じ5問)。ペアは同じ人の2問。'),
        ('スコア', 'A=問題の平均の順(行動なし)、B=行動のみ(g)、C=問題の平均+行動。'),
        ('一致・逆転', '一致=本人の順が問題の平均の順と同じ向き、逆転=逆向き。問題の平均が同じペアは『全体』にだけ入る。'),
        ('ペア順位とk', 'b̂は同じ人の全問に同じ値を足すので、ペアの順位はkに依存しない。kはMAEにだけ効く。'),
        ('検定', '人を単位としたブートストラップ10,000回。多重比較の補正なし(探索的)。'),
        ('シート', 'ペア正解率 / 一致・逆転ペア / C−A / 難易度差別 / 重み付き・自信度 / 人ごとの順位指標 / MAE(k別) / 設定 / 予測値明細'),
        ('制約', '問題の平均 base_q は同じ10問から作るので、新しい問題には使えない。人数は42人。')], columns=['項目', '内容'])
    sheets = {'概要': over, 'ペア正解率': main_s, '一致・逆転ペア': cd_s, 'C−A': cmp_s, '難易度差別': gap_s,
              '重み付き・自信度': wc_s, '人ごとの順位指標': rank_sheet(res, boot), 'MAE(k別)': mae_sheet(res),
              '設定(cとλ)': cfg, '予測値明細': res}
    write_excel(OUT, sheets)
    print('->', OUT, {k: len(v) for k, v in sheets.items()})


if __name__ == '__main__':
    main()
