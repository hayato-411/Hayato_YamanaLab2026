"""本人内ペアワイズ学習の共通部分(データ、前処理、学習、ペアの作成、検定、Excel出力)。

  g(x̃)  本人内ペアワイズ学習のスコア。同じ人の2問で、z = y − (その人を除く問題の平均)が大きいほうに高いスコアを付ける。
  x̃    = (特徴量 − 訓練用の人の同じ問題の平均) ÷ 訓練用の人の標準偏差(±5)。
  評価は人を1人除くLOUO(43回)。ペアは同じ人の2問(全10問から作る45組)。検定は人を単位としたブートストラップ。
評価は 4_evaluation_behavior.py(行動のみ)と 4_evaluation_mean_behavior.py(問題の平均+行動)に分かれる。
"""
import json
import os
import re
import sys
import warnings
import zlib

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from scipy.sparse.csgraph import connected_components
from scipy.stats import binomtest, rankdata, spearmanr
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from xgboost import XGBRanker

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
ROOT = os.path.abspath(os.path.join(APP, '..', '..'))
sys.path.insert(0, APP)
import features_v2 as FV2  # noqa: E402
import features_hw as HW  # noqa: E402

warnings.filterwarnings('ignore')
FEATURES = list(FV2.FEATURES) + list(HW.HW_FEATURES)
TARGETS = ['ICL', 'ECL', 'GCL', 'ME']
MODELS = ['線形', 'XGBoost', 'RF']
FRONT, CLIP_Z, N_FOLD_C, LINEAR_C, N_BOOT = 5, 5.0, 7, 0.05, 10000
OUT_DIR = os.path.join(HERE, 'output')
PI, PJ = np.triu_indices(10, 1)
EXCLUDED_ORDER = 99   # 除外した問題の「解いた順」
TOL = 1e-9
STD_NOTE = '訓練用の人の同じ問題の平均を引き、訓練用の人の標準偏差で割る(±5)。本人の他の問題は使わない。有効データ率50%未満の問題は除外。'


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
    # 有効データ率50%未満で除外された問題は、特徴量と評定をNaNにした行にする(ペアには使わない)
    grid = pd.MultiIndex.from_product([sorted(df['user'].unique()), range(1, 11)], names=['user', 'q']).to_frame(index=False)
    n_used = len(df)
    df = grid.merge(df, on=['user', 'q'], how='left', validate='one_to_one')
    df = df.merge(pd.DataFrame(st), on=['user', 'q'], how='left', validate='one_to_one')
    assert n_used == len(raw) and df['start'].notna().all()
    df = df.sort_values(['user', 'q']).reset_index(drop=True)
    df['valid'] = df['group'].notna()
    df['order'] = df.groupby('user')['start'].rank(method='first').astype(int)
    df.loc[~df['valid'], 'order'] = EXCLUDED_ORDER   # 前半5問の中心化などに入らないようにする
    assert len(FEATURES) == 70
    return df


def loo_mean(A):
    """各要素について、その人(軸0)を除いた平均。NaN(除外した問題)は平均に入れない。"""
    m = ~np.isnan(A)
    return (np.where(m, A, 0.0).sum(0) - np.where(m, A, 0.0)) / (m.sum(0) - m)


def center_and_scale(Xt, Xu):
    """問題の平均を引き、訓練用の人の標準偏差で割って±CLIP_Zで打ち切る。テストする人の統計は使わない。
    Xt: 訓練用の人の特徴量(人, 10問, F)。Xu: テストする人の特徴量(10問, F)。
    訓練用の人には、その人を除く問題の平均を使う。標準偏差は全員・全問をまとめて特徴量ごとに1つ。"""
    mean = np.nanmean(Xt, 0)
    sd = np.nanstd((Xt - mean).reshape(-1, Xt.shape[-1]), axis=0, ddof=1)

    def scale(v):
        with np.errstate(divide='ignore', invalid='ignore'):
            z = v / sd
        z[~np.isfinite(z)] = 0.0
        return np.clip(z, -CLIP_Z, CLIP_Z)

    return scale(Xt - loo_mean(Xt)), scale(Xu - mean)   # 除外した問題の行は0(学習にはzがNaNなので使われない)


def fit_linear(X, Z):
    D = X[:, PI, :] - X[:, PJ, :]
    dz = Z[:, PI] - Z[:, PJ]
    keep = np.abs(dz) > TOL
    Dm, lab = D[keep], dz[keep] > 0
    w = LogisticRegression(C=LINEAR_C, fit_intercept=False, max_iter=10000).fit(
        np.vstack([Dm, -Dm]), np.concatenate([lab, ~lab]).astype(int)).coef_[0]
    fn = lambda Xn: Xn @ w
    fn.model = w        # 保存用
    return fn, np.abs(w)


def fit_xgb(X, Z):
    F = X.shape[-1]
    ok = ~np.isnan(Z)
    lab = np.concatenate([rankdata(z[o], method='min') - 1 for z, o in zip(Z, ok)]).astype(int)
    m = XGBRanker(objective='rank:pairwise', n_estimators=200, max_depth=3, learning_rate=0.05, tree_method='hist',
                  lambdarank_pair_method='mean', lambdarank_num_pair_per_sample=10, random_state=0, n_jobs=1)
    m.fit(X[ok], lab, qid=np.repeat(np.arange(len(X)), ok.sum(1)))
    fn = lambda Xn: m.predict(Xn.reshape(-1, F)).reshape(Xn.shape[:-1])
    fn.model = m
    return fn, m.feature_importances_


def fit_rf(X, Z):
    """線形(fit_linear)と同じペア差の2値分類の枠組みで、学習器だけRandomForestClassifierに差し替えたもの。"""
    D = X[:, PI, :] - X[:, PJ, :]
    dz = Z[:, PI] - Z[:, PJ]
    keep = np.abs(dz) > TOL
    Dm, lab = D[keep], dz[keep] > 0
    F = D.shape[-1]
    m = RandomForestClassifier(n_estimators=500, random_state=0, n_jobs=1).fit(
        np.vstack([Dm, -Dm]), np.concatenate([lab, ~lab]).astype(int))

    def pair_matrix(Xn):
        """(..., 10, F) → (..., 10, 10)。[i, j] は差 x_i − x_j を直接入力した「iのほうが高い」スコア(−0.5〜0.5)。"""
        Dn = (Xn[..., PI, :] - Xn[..., PJ, :]).reshape(-1, F)
        # 差の向きを逆にした予測と平均して、[i, j] = −[j, i] にする
        v = (m.predict_proba(Dn)[:, 1] - m.predict_proba(-Dn)[:, 1]) / 2
        v = np.round(v, 12).reshape(Xn.shape[:-2] + (len(PI),))
        S = np.zeros(Xn.shape[:-2] + (10, 10))
        S[..., PI, PJ], S[..., PJ, PI] = v, -v
        return S

    pair_matrix.pairwise = True
    pair_matrix.model = m
    return pair_matrix, m.feature_importances_


FIT = {'線形': fit_linear, 'XGBoost': fit_xgb, 'RF': fit_rf}


def center_front(g, order):
    """スコアgを、本人の解いた順の最初の5問の平均で中心化する(g: (...,10)、order: (...,10))。"""
    m = (order <= FRONT)
    return g - (g * m).sum(-1, keepdims=True) / m.sum(-1, keepdims=True)


N_PERM = 20     # 置換重要度の、特徴量グループ1つあたりのシャッフル回数
PERM_SEED = 0
RHO_GROUP = 0.9  # |Spearman相関|がこれ以上の特徴量は、置換重要度で同じグループにする


def feature_groups(Xs):
    """相関の強い特徴量のグループ(特徴量の番号の配列のリスト)。
    問題の平均を引いて標準化した全員の特徴量で|Spearman ρ|を求め、ρ≥RHO_GROUPでつながる特徴量を1つにまとめる。
    評定は使わない。置換重要度の集計だけに使い、学習と予測は70特徴量のまま。"""
    X = center_and_scale(Xs, Xs[0])[0].reshape(-1, Xs.shape[-1])
    X = X[~np.isnan(Xs).all(-1).reshape(-1)]            # 除外した問題の行は使わない
    rho = np.nan_to_num(np.abs(spearmanr(X).statistic))  # 値が一定の特徴量はどこともつなげない
    _, lab = connected_components(rho >= RHO_GROUP, directed=False)
    groups = [np.flatnonzero(lab == k) for k in range(lab.max() + 1)]
    return sorted(groups, key=lambda g: g[0])


def group_name(members):
    return ' + '.join(FEATURES[i] for i in members)


def predict(fn, Xn, order):
    """問題ごとのスコアg(本人の前半5問で中心化)と、ペアのスコアS(..., 10, 10)を返す。
    線形・XGBoostは S = g_i − g_j。RFは2問の差から直接Sを出し、gはSの行平均(人ごとの順位指標だけに使う)。"""
    if getattr(fn, 'pairwise', False):
        S = fn(Xn)
        return center_front(S.mean(-1), order), S
    g = center_front(fn(Xn), order)
    return g, g[..., :, None] - g[..., None, :]


def scale_c(model, G, S_pairs, Z):
    """係数c。除外した問題(zがNaN)と、それを含むペアは使わない。"""
    ok = ~np.isnan(Z)
    if model == 'RF':   # ペアのスコアを、zの差へ直接当てはめる
        dz = Z[:, PI] - Z[:, PJ]
        S_pairs = np.where(np.isnan(dz), 0.0, S_pairs)
        num, den = (S_pairs * np.nan_to_num(dz)).sum(), (S_pairs ** 2).sum()
    else:
        G = np.where(ok, G, 0.0)
        num, den = (G * np.nan_to_num(Z - np.nanmean(Z, 1, keepdims=True))).sum(), (G ** 2).sum()
    return max(float(num / max(den, 1e-12)), 0.0)


def run_fold(u, target, model, users, Xs, Y, ORD, need_c=True, need_perm=True, groups=None):
    n = len(users)
    T = np.array([i for i in range(n) if i != u])
    Yt, Xt, n_t = Y[target][T], Xs[T], len(T)
    base = np.nanmean(Yt, 0)
    Z = Yt - loo_mean(Yt)                                # 訓練用の人の z(その人を除く問題の平均)
    Xc, Xu = center_and_scale(Xt, Xs[u])
    ORDt = ORD[T]
    c = 0.0   # 行動のみの評価では使わない
    if need_c:
        # 係数 c: 訓練用の人を7組に分け、学習に使っていない組のスコアで決める
        grp = np.arange(n_t) % N_FOLD_C
        G = np.zeros_like(Z)
        P = np.zeros((n_t, len(PI)))
        for f in range(N_FOLD_C):
            fn, _ = FIT[model](Xc[grp != f], Z[grp != f])
            G[grp == f], S = predict(fn, Xc[grp == f], ORDt[grp == f])
            P[grp == f] = S[..., PI, PJ]
        c = scale_c(model, G, P, Z)
    fn, imp = FIT[model](Xc, Z)
    od, y = ORD[u], Y[target][u]
    g, S = predict(fn, Xu, od)
    d = pd.DataFrame({'target': target, 'model': model, 'user': users[u], 'q': np.arange(1, 11), 'order': od, 'y': y,
                      'base': base, 'g': g, 'c': c})
    d.loc[od == EXCLUDED_ORDER, 'g'] = np.nan
    d['_s'] = list(S)   # ペアのスコア(行 = 問題iと各問題jの比較)
    imp_d = pd.DataFrame({'target': target, 'model': model, 'user': users[u], 'feature': FEATURES, 'importance': imp})
    perm_d = permutation_importance(target, model, users[u], fn, Xu, base, y, od, groups) if need_perm else None
    return d, imp_d, perm_d


def permutation_importance(target, model, user, fn, Xu, base, y, od, groups):
    """本人の10問のうち、特徴量グループを1つだけ(グループ内は同じ並べ替えで)シャッフルしてB(行動のみ)スコアのペア正解率が
    どれだけ落ちるかを、全体・一致・逆転ペア別に求める(N_PERM回のシャッフルの平均)。"""
    F = len(groups)
    dA, dy = base[PI] - base[PJ], y[PI] - y[PJ]
    valid = np.abs(dy) > TOL
    cls = np.where(np.abs(dA) <= TOL, '平均が同じ', np.where(np.sign(dy) * np.sign(dA) > 0, '一致', '逆転'))
    correct_base = np.sign(predict(fn, Xu, od)[1][PI, PJ]) == np.sign(dy)

    rng = np.random.default_rng(PERM_SEED + zlib.crc32(f'{target}|{model}|{user}'.encode()))
    used = np.flatnonzero(~np.isnan(y))
    perm_idx = np.tile(np.arange(10), (F, N_PERM, 1))                   # (グループ数,n_perm,10): 使う問題の中での並べ替え
    perm_idx[..., used] = used[np.argsort(rng.random((F, N_PERM, len(used))), axis=-1)]
    Xp = np.tile(Xu, (F, N_PERM, 1, 1))                                 # (グループ数,n_perm,10,特徴量)
    for gi, members in enumerate(groups):
        Xp[gi][:, :, members] = Xu[perm_idx[gi]][:, :, members]
    Sp = predict(fn, Xp, od)[1]                                         # (グループ数,n_perm,10,10)
    correct_perm = np.sign(Sp[..., PI, PJ]) == np.sign(dy)[None, None, :]   # (グループ数,n_perm,45)

    rows = []
    for cl in ['全体', '一致', '逆転']:
        m_ = valid if cl == '全体' else (valid & (cls == cl))
        if not m_.any():
            continue
        base_acc = correct_base[m_].mean()
        perm_acc = correct_perm[:, :, m_].mean(axis=(1, 2))
        for fi in range(F):
            rows.append({'target': target, 'model': model, 'user': user, 'cls': cl,
                         'feature': group_name(groups[fi]), 'size': len(groups[fi]), 'drop': base_acc - perm_acc[fi]})
    return pd.DataFrame(rows)


def build_pairs(res):
    out = []
    for (t, m, u), x in res.groupby(['target', 'model', 'user'], sort=False):
        y, b, g, o, c = x['y'].to_numpy(), x['base'].to_numpy(), x['g'].to_numpy(), x['order'].to_numpy(), x['c'].iloc[0]
        # _s が無い入力(感度分析)は、問題ごとのスコアの差を使う
        s = np.stack(x['_s'].to_numpy())[PI, PJ] if '_s' in x else g[PI] - g[PJ]
        out.append(pd.DataFrame({'target': t, 'model': m, 'user': u, 'ev': (o[PI] > FRONT) & (o[PJ] > FRONT),
                                 'dy': y[PI] - y[PJ], 'dA': b[PI] - b[PJ], 'dB': s,
                                 'dC': (b[PI] - b[PJ]) + c * s}))
    p = pd.concat(out, ignore_index=True)
    p = p[p['dy'].notna()].reset_index(drop=True)   # 除外した問題を含むペアは使わない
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
        if cnt['n'].sum() == 0:                      # 該当するペアがない層は、正解率を出さない
            return np.nan, np.nan, np.nan, np.nan, 0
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


def sig(lo, hi):
    return '0.5より有意に高い' if lo > .5 else ('0.5より有意に低い' if hi < .5 else '差なし')


def person_stats(boot, cnt, base_cnt=None):
    """人ごとの正解率の平均と、基準を上回った人の割合。該当ペアがない人は除く。
    基準はbase_cnt(問題の平均のみの人ごとの正解数)があればその人の値、なければ偶然の0.5。"""
    c = cnt[cnt['n'] > 0]
    acc = c['c'] / c['n']
    base = 0.5 if base_cnt is None else base_cnt.loc[c.index, 'c'] / base_cnt.loc[c.index, 'n']
    d = acc - base
    n = len(acc)
    nan = (np.nan, np.nan, np.nan, 0)
    m, lo, hi, _ = boot.mean(acc) if n else nan
    above, below = int((d > TOL).sum()), int((d < -TOL).sum())
    out = {'人ごと平均正解率': m, '人ごと平均_95%CI下限': lo, '人ごと平均_95%CI上限': hi,
           '人ごと_標準偏差': acc.std(), '人ごと_中央値': acc.median(), '対象人数': n}
    if base_cnt is not None:
        dm, dlo, dhi, _ = boot.mean(d) if n else nan
        out.update({'基準の人ごと平均': base.mean(), '人ごと差の平均': dm, '人ごと差_95%CI下限': dlo, '人ごと差_95%CI上限': dhi})
    out.update({'基準を上回った人数': above, '基準と同じ人数': n - above - below, '基準を下回った人数': below,
                '基準を上回った人の割合': above / n if n else np.nan,
                '符号検定p': binomtest(above, above + below).pvalue if above + below else np.nan})
    return out


def importance_sheet(imp_all):
    """モデルがネイティブに持つ特徴量重要度(線形=|係数|、XGBoost/RF=feature_importances_)を、
    LOUOの43人分の最終モデルで平均したもの。"""
    s = (imp_all.groupby(['target', 'model', 'feature'])['importance']
         .agg(重要度_平均='mean', 重要度_標準偏差='std').reset_index()
         .rename(columns={'target': '目標', 'model': 'モデル', 'feature': '特徴量'}))
    return s.sort_values(['目標', 'モデル', '重要度_平均'], ascending=[True, True, False]).reset_index(drop=True)


def permutation_sheet(perm_all, boot):
    """特徴量グループを1つシャッフルしたときのB(行動のみ)ペア正解率の低下量(=重要度)を、
    人を単位としたブートストラップで集計したもの。全体・一致・逆転ペア別。"""
    rows = []
    for (t, m, cl, feat), grp in perm_all.groupby(['target', 'model', 'cls', 'feature'], sort=False):
        mean, lo, hi, n = boot.mean(grp.set_index('user')['drop'])
        rows.append({'目標': t, 'モデル': m, 'ペアの種類': cl, '特徴量': feat, '特徴量の数': int(grp['size'].iloc[0]),
                      '正解率の低下(重要度)': mean, '95%CI下限': lo, '95%CI上限': hi, '人数': n})
    s = pd.DataFrame(rows)
    return s.sort_values(['目標', 'モデル', 'ペアの種類', '正解率の低下(重要度)'],
                         ascending=[True, True, True, False]).reset_index(drop=True)


def _autosize(ws):
    for column_cells in ws.columns:
        vals = [c.value for c in column_cells[:200] if c.value is not None]
        width = min(max(10, (max(len(str(v)) for v in vals) if vals else 8) + 2), 60)
        ws.column_dimensions[column_cells[0].column_letter].width = width


def write_excel(path, sheets, importance=None):
    """sheetsの各表を書く。モデル(モデル/model)列を持つ表は、同じシート内でモデル(線形/XGBoost/RF)ごとに
    横に並べる(シートは分けない)。importanceは {シート名: 特徴量重要度の表} で、モデルごとに表+負荷(目標)別の
    横棒グラフを、こちらも同じシート内に横に並べて出す。"""
    from openpyxl.styles import Alignment, Font, PatternFill
    header_fill = PatternFill('solid', fgColor='DDE6F0')
    title_fill = PatternFill('solid', fgColor='C9D9E8')
    with pd.ExcelWriter(path, engine='openpyxl') as xw:
        for name, df in sheets.items():
            sheet_name = name[:31]
            col = 'モデル' if 'モデル' in df.columns else ('model' if 'model' in df.columns else None)
            if col is None:
                df.to_excel(xw, sheet_name=sheet_name, index=False)
                ws = xw.sheets[sheet_name]
                ws.freeze_panes = 'A2'
                for c in ws[1]:
                    c.font, c.fill, c.alignment = Font(bold=True), header_fill, Alignment(wrap_text=True)
            else:
                startcol = 0
                for m in MODELS:
                    sub = df[df[col] == m].drop(columns=[col]).reset_index(drop=True)
                    pd.DataFrame({m: []}).to_excel(xw, sheet_name=sheet_name, startrow=0, startcol=startcol, index=False)
                    sub.to_excel(xw, sheet_name=sheet_name, startrow=1, startcol=startcol, index=False)
                    startcol += max(len(sub.columns), 1) + 2
                ws = xw.sheets[sheet_name]
                ws.freeze_panes = 'A3'
                for c in ws[1]:
                    if c.value is not None:
                        c.font, c.fill = Font(bold=True), title_fill
                for c in ws[2]:
                    if c.value is not None:
                        c.font, c.fill, c.alignment = Font(bold=True), header_fill, Alignment(wrap_text=True)
            _autosize(ws)
        if importance:
            from importance_chart_utils import CHART_GAP_COLUMNS, add_feature_importance_charts
            for name, imp_s in importance.items():
                sheet_name = name[:31]
                offset = 0
                for m in MODELS:
                    wide = imp_s[imp_s['モデル'] == m].pivot(index='特徴量', columns='目標', values='重要度_平均')[TARGETS]
                    pd.DataFrame({m: []}).to_excel(xw, sheet_name=sheet_name, startrow=0, startcol=offset, index=False)
                    wide.to_excel(xw, sheet_name=sheet_name, startrow=1, startcol=offset)
                    ws = xw.sheets[sheet_name]
                    add_feature_importance_charts(ws, wide, TARGETS, anchor_start_col=offset + wide.shape[1] + 1 + 3)
                    offset += (wide.shape[1] + 1) + 3 + len(TARGETS) * CHART_GAP_COLUMNS + 3
                for c in ws[1]:
                    if c.value is not None:
                        c.font, c.fill = Font(bold=True), title_fill
                _autosize(ws)


SCORE_GAPS = [('全ペア', 0.0), ('本人の評定差1点以上', 1.0), ('本人の評定差2点以上', 2.0)]


def gap_pairs(p, gap):
    """本人の2問の評定差(の絶対値)がgap点以上のペア。"""
    return p[np.abs(p['dy']) >= gap - TOL]


def run_all(need_c, need_perm, limit=None):
    """全員分のLOUOを実行する。limitは動作確認用(先頭の数人だけをテストする)。"""
    df = load_dataset()
    users = list(df['user'].drop_duplicates())
    U = len(users)
    Xs = df[FEATURES].to_numpy(float).reshape(U, 10, -1)
    Y = {t: df[t].to_numpy(float).reshape(U, 10) for t in TARGETS}
    ORD = df['order'].to_numpy().reshape(U, 10)
    groups = feature_groups(Xs) if need_perm else None
    results = Parallel(n_jobs=-1, verbose=3)(
        delayed(run_fold)(u, t, m, users, Xs, Y, ORD, need_c, need_perm, groups)
        for t in TARGETS for m in MODELS for u in range(limit or U))
    res = pd.concat([r[0] for r in results], ignore_index=True)
    imp = pd.concat([r[1] for r in results], ignore_index=True)
    perm = pd.concat([r[2] for r in results], ignore_index=True) if need_perm else None
    return users[:limit] if limit else users, res, imp, perm


def split_detail(res):
    """予測値明細と、RFのペア予測明細に分ける。"""
    rf = res[res['model'] == 'RF']
    rf_pairs = pd.concat([pd.DataFrame({'target': t, 'user': u, 'q_i': PI + 1, 'q_j': PJ + 1,
                                        'score': np.stack(x['_s'].to_numpy())[PI, PJ]})
                          for (t, u), x in rf.groupby(['target', 'user'], sort=False)], ignore_index=True)
    return res.drop(columns='_s'), rf_pairs
