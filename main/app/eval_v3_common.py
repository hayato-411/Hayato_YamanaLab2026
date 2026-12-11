"""v3評価(3_evaluation_*_v3.py)が共通で使う処理。

v2からの変更点:
  1. 特徴量を被験者ごとに標準化(z-score化)する(standardize_features_by_user)。
     その被験者の全問題の平均・標本標準偏差を使う。使うのは特徴量だけで点数(正解)は使わないため、
     LOUOでテスト被験者の特徴量を標準化に使ってもリークにはならない(実運用では、最初に数問解いて
     もらって個人の基準を取るキャリブレーションに相当)。標準偏差が0の場合は0(=その人の平均)にする。
  2. 評価はLOUO(被験者ごとに除く)だけにする(LOQOは行わない)。
  3. 特徴量を「視線のみ」「ストロークのみ」「両方」の3通りで比較する(FEATURE_SETS)。
  4. ランダムフォレストに加えてXGBoostでも予測する(MODELS)。
  5. 基準との差の有意性を、被験者単位のクラスタ・ブートストラップ(対応あり)で検定する
     (3_bootstrap_significance.py と同じ方法)。
"""
import os
import sys
from typing import Dict, List

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.model_selection import LeaveOneGroupOut
from xgboost import XGBClassifier, XGBRegressor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import features_v2 as FV2  # noqa: E402

# 視線(アイトラッカー)から計算した特徴量: 39個
GAZE_FEATURES: List[str] = (FV2._FROM_GAZE_FEATURES + FV2._FROM_GAZE_FEATURES_OLD + FV2._FROM_AOI
                            + FV2._FIXED + FV2._NEW_RIGHT_EYE)
# ストローク(ペン)から計算した特徴量: 25個
STROKE_FEATURES: List[str] = FV2._FROM_STROKE_FEATURES + FV2._FROM_PEN_FEATURES_OLD
assert sorted(GAZE_FEATURES + STROKE_FEATURES) == sorted(FV2.FEATURES)

FEATURE_SETS: Dict[str, List[str]] = {
    '視線のみ': GAZE_FEATURES,
    'ストロークのみ': STROKE_FEATURES,
    '両方': FV2.FEATURES,
}
MODELS = ['RF', 'XGBoost']
EVALUATION = '被験者ごとに除く(LOUO)'
N_BOOT = 10000


def standardize_features_by_user(df: pd.DataFrame, features: List[str]) -> pd.DataFrame:
    """各特徴量を被験者ごとにz-score化する(平均0・標準偏差1)。"""
    df = df.copy()
    g = df.groupby('user')[features]
    z = (df[features] - g.transform('mean')) / g.transform('std')
    df[features] = z.replace([np.inf, -np.inf], np.nan).fillna(0.0)
    return df


def load_standardized(data_dir: str) -> pd.DataFrame:
    df = FV2.extract_all_v2(data_dir)
    print(f'データ: {df["user"].nunique()}人, {df["group"].nunique()}問題, {len(FV2.FEATURES)}特徴量 '
          f'(視線{len(GAZE_FEATURES)}・ストローク{len(STROKE_FEATURES)})。特徴量は被験者ごとにz-score化済み\n')
    return standardize_features_by_user(df, FV2.FEATURES)


# ---- モデル ----
_XGB_PARAMS = dict(n_estimators=300, max_depth=3, learning_rate=0.05, subsample=0.8,
                   colsample_bytree=0.8, random_state=0, n_jobs=-1)


def new_classifier(model: str, y_train: pd.Series):
    if model == 'RF':
        return RandomForestClassifier(n_estimators=500, random_state=0, class_weight='balanced', n_jobs=-1)
    pos = int((y_train == 1).sum())
    neg = int((y_train == 0).sum())
    # RFのclass_weight='balanced'に相当する重み付け
    return XGBClassifier(**_XGB_PARAMS, scale_pos_weight=(neg / pos) if pos else 1.0, eval_metric='logloss')


def new_regressor(model: str):
    if model == 'RF':
        return RandomForestRegressor(n_estimators=500, random_state=0, n_jobs=-1)
    return XGBRegressor(**_XGB_PARAMS)


# ---- LOUO ----
def louo_classify(df: pd.DataFrame, features: List[str], model: str) -> pd.DataFrame:
    """df['y'](0/1)をLOUOで予測する。baseline は学習側の多数派クラス(問題数で数え、同数なら「低」)。"""
    x, y = df[features], df['y']
    out = df[['user', 'q', 'group']].copy()
    out['y'] = y.values
    out['prob'] = np.nan
    out['baseline'] = np.nan
    for train_i, test_i in LeaveOneGroupOut().split(x, y, groups=df['user']):
        y_tr = y.iloc[train_i]
        if y_tr.nunique() < 2:
            prob = np.full(len(test_i), float(y_tr.iloc[0]))
        else:
            m = new_classifier(model, y_tr).fit(x.iloc[train_i], y_tr)
            prob = m.predict_proba(x.iloc[test_i])[:, list(m.classes_).index(1)]
        out.iloc[test_i, out.columns.get_loc('prob')] = prob
        out.iloc[test_i, out.columns.get_loc('baseline')] = float(y_tr.mean() > 0.5)
    out['pred'] = (out['prob'] >= 0.5).astype(int)
    out['baseline'] = out['baseline'].astype(int)
    return out


def louo_regress(df: pd.DataFrame, features: List[str], target: str, model: str) -> pd.DataFrame:
    """点数をLOUOで予測する。baseline は学習データの平均点。"""
    x, y = df[features], df[target]
    out = df[['user', 'q', 'group', target]].copy()
    out['pred'] = np.nan
    out['baseline'] = np.nan
    for train_i, test_i in LeaveOneGroupOut().split(x, y, groups=df['user']):
        m = new_regressor(model).fit(x.iloc[train_i], y.iloc[train_i])
        out.iloc[test_i, out.columns.get_loc('pred')] = m.predict(x.iloc[test_i])
        out.iloc[test_i, out.columns.get_loc('baseline')] = y.iloc[train_i].mean()
    return out


def fit_importance(df: pd.DataFrame, features: List[str], y: pd.Series, model: str, kind: str):
    """全データで学習したモデルと特徴量重要度を返す(kind='clf' or 'reg')。"""
    m = new_classifier(model, y) if kind == 'clf' else new_regressor(model)
    m.fit(df[features], y)
    return m, pd.Series(m.feature_importances_, index=features)


# ---- 被験者単位のクラスタ・ブートストラップ ----
def cluster_bootstrap_diff(user: pd.Series, a: np.ndarray, b: np.ndarray, n_boot: int = N_BOOT, seed: int = 0):
    """mean(a) - mean(b) を、被験者をまるごと復元抽出するブートストラップで検定する。
    戻り値: (差, 95%CI下限, 95%CI上限, 両側p値)。"""
    g = pd.DataFrame({'u': user.values, 'a': a, 'b': b, 'n': 1.0}).groupby('u')[['a', 'b', 'n']].sum().to_numpy()
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(g), size=(n_boot, len(g)))
    w = np.zeros((n_boot, len(g)))
    np.add.at(w, (np.repeat(np.arange(n_boot), len(g)), idx.ravel()), 1)
    s = w @ g
    diffs = s[:, 0] / s[:, 2] - s[:, 1] / s[:, 2]
    diff = g[:, 0].sum() / g[:, 2].sum() - g[:, 1].sum() / g[:, 2].sum()
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    p = 2 * min((diffs <= 0).mean(), (diffs >= 0).mean())
    return diff, lo, hi, min(max(p, 1 / n_boot), 1.0)


def cluster_bootstrap_auc(user: pd.Series, y: np.ndarray, score: np.ndarray, n_boot: int = N_BOOT, seed: int = 0):
    """AUC と、被験者単位のクラスタ・ブートストラップによる95%CI・「AUC=0.5」に対する両側p値。
    リサンプルは cluster_bootstrap_diff と同じ乱数(seed)で作るので、正解率の検定と同じ被験者の組を使う。
    重み付きのMann-Whitney統計量(同点は0.5)で、各リサンプルのAUCをまとめて計算する。"""
    y = np.asarray(y).astype(int)
    score = np.asarray(score, dtype=float)
    if len(np.unique(y)) < 2:
        return (np.nan,) * 4
    users, user_idx = np.unique(user.to_numpy(), return_inverse=True)
    levels, level_idx = np.unique(score, return_inverse=True)

    def auc_from_row_weights(wr: np.ndarray) -> np.ndarray:   # wr: (B, n)
        k = len(levels)
        pos = np.zeros((wr.shape[0], k))
        neg = np.zeros((wr.shape[0], k))
        for lvl_w, mask in ((pos, y == 1), (neg, y == 0)):
            np.add.at(lvl_w.T, level_idx[mask], wr[:, mask].T)
        below = np.cumsum(neg, axis=1) - neg
        num = (pos * (below + 0.5 * neg)).sum(axis=1)
        return num / (pos.sum(axis=1) * neg.sum(axis=1))

    auc = float(auc_from_row_weights(np.ones((1, len(y))))[0])
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(users), size=(n_boot, len(users)))
    w = np.zeros((n_boot, len(users)))
    np.add.at(w, (np.repeat(np.arange(n_boot), len(users)), idx.ravel()), 1)
    with np.errstate(invalid='ignore', divide='ignore'):
        aucs = auc_from_row_weights(w[:, user_idx])
    aucs = aucs[~np.isnan(aucs)]   # 片方のクラスしか選ばれなかったリサンプルは除く
    lo, hi = np.percentile(aucs, [2.5, 97.5])
    p = 2 * min((aucs <= 0.5).mean(), (aucs >= 0.5).mean())
    return auc, lo, hi, min(max(p, 1 / len(aucs)), 1.0)


def auc_fields(user: pd.Series, y, score) -> dict:
    auc, lo, hi, p = cluster_bootstrap_auc(user, y, score)
    return {'auc': auc, 'auc_ci_low': lo, 'auc_ci_high': hi, 'auc_p_vs_0.5': p,
            'auc_significant': _sig_label(lo - 0.5, hi - 0.5) if not np.isnan(auc) else ''}


def classification_row(q: pd.DataFrame, y_col: str, pred_col: str, base_col: str, score_col: str) -> dict:
    """正解率・マクロF1と、基準との正解率の差のブートストラップ検定。
    あわせて、score_col(「高」らしさの連続値)を使ったAUCと、AUC=0.5に対する検定を出す。"""
    from sklearn.metrics import f1_score
    from stats_utils import wilson_interval

    y, p, b = q[y_col].astype(int), q[pred_col].astype(int), q[base_col].astype(int)
    correct = int((y == p).sum())
    lo, hi = wilson_interval(correct, len(q))
    diff, dlo, dhi, pval = cluster_bootstrap_diff(q['user'], (y == p).to_numpy(float), (y == b).to_numpy(float))
    return {
        'questions': len(q), 'high_questions': int(y.sum()),
        'acc': correct / len(q), 'acc_ci_low': lo, 'acc_ci_high': hi,
        'macro_f1': f1_score(y, p, average='macro', zero_division=0),
        'baseline_acc': float((y == b).mean()),
        'acc_diff': diff, 'diff_ci_low': dlo, 'diff_ci_high': dhi, 'p_bootstrap': pval,
        'significant': _sig_label(dlo, dhi),
        **auc_fields(q['user'], y, q[score_col]),
    }


def _sig_label(lo: float, hi: float) -> str:
    if lo > 0:
        return '有意に良い'
    if hi < 0:
        return '有意に悪い'
    return '差なし'


def regression_row(q: pd.DataFrame, target: str, auc_label: pd.Series) -> dict:
    """MAE・RMSE・R2と、基準とのMAEの差のブートストラップ検定。
    あわせて、予測値(pred)で auc_label(0/1、「高」=1)をどれだけ並べ分けられるかのAUCを出す。"""
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

    y = q[target]
    em, eb = (y - q['pred']).abs().to_numpy(), (y - q['baseline']).abs().to_numpy()
    # MAEの改善量 = 基準MAE - モデルMAE(正ならモデルが良い)
    diff, dlo, dhi, pval = cluster_bootstrap_diff(q['user'], eb, em)
    return {
        'questions': len(q),
        'mae': mean_absolute_error(y, q['pred']),
        'rmse': float(np.sqrt(mean_squared_error(y, q['pred']))),
        'r2': r2_score(y, q['pred']),
        'baseline_mae': mean_absolute_error(y, q['baseline']),
        'mae_improvement': diff, 'diff_ci_low': dlo, 'diff_ci_high': dhi, 'p_bootstrap': pval,
        'significant': _sig_label(dlo, dhi),
        'auc_high_questions': int(np.asarray(auc_label).sum()),
        **auc_fields(q['user'], auc_label, q['pred']),
    }


def write_excel(path: str, tables: Dict[str, pd.DataFrame], predictions: pd.DataFrame,
                importances: Dict[str, pd.DataFrame]):
    """モデルごとの結果表(別シート)・問題ごとの予測・モデルごとの特徴量重要度を1つのExcelに書く。"""
    from importance_chart_utils import add_feature_importance_charts

    with pd.ExcelWriter(path, engine='openpyxl') as writer:
        for model, table in tables.items():
            table.to_excel(writer, sheet_name=f'結果_{model}', index=False)
        predictions.to_excel(writer, sheet_name='question_predictions', index=False)
        for model, imp in importances.items():
            sheet = f'importance_{model}'
            imp.to_excel(writer, sheet_name=sheet)
            add_feature_importance_charts(writer.sheets[sheet], imp, ['ICL', 'ECL', 'GCL'],
                                          anchor_start_col=imp.shape[1] + 3)


def print_row(model: str, fs: str, row: dict, kind: str):
    if kind == 'clf':
        print(f'  [{model:7s}] {fs:8s}: 正解率 {row["acc"]:.1%} (基準 {row["baseline_acc"]:.1%}, '
              f'差 {row["acc_diff"]*100:+.1f}pt, p={row["p_bootstrap"]:.3f}, {row["significant"]}) '
              f'マクロF1 {row["macro_f1"]:.3f} | ' + _auc_text(row))
    else:
        print(f'  [{model:7s}] {fs:8s}: MAE {row["mae"]:.3f} (基準 {row["baseline_mae"]:.3f}, '
              f'改善 {row["mae_improvement"]:+.3f}, p={row["p_bootstrap"]:.3f}, {row["significant"]}) '
              f'R2 {row["r2"]:.3f} | ' + _auc_text(row))


def _auc_text(row: dict) -> str:
    return (f'AUC {row["auc"]:.3f} (95%CI {row["auc_ci_low"]:.3f}〜{row["auc_ci_high"]:.3f}, '
            f'p={row["auc_p_vs_0.5"]:.3f}, {row["auc_significant"]})')
