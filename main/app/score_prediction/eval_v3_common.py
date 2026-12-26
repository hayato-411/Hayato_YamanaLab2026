"""v3評価(3_evaluation_*_v3.py)が共通で使う処理。

v2からの変更点:
  1. 特徴量を被験者ごとに標準化(z-score化)する(standardize_features_by_user)。
     その被験者の全問題の平均・標本標準偏差を使う。使うのは特徴量だけで点数(正解)は使わないため、
     LOUOでテスト被験者の特徴量を標準化に使ってもリークにはならない(実運用では、最初に数問解いて
     もらって個人の基準を取るキャリブレーションに相当)。標準偏差が0の場合は0(=その人の平均)にする。
  2. 評価はLOUO(被験者ごとに除く)だけにする(LOQOは行わない)。
  3. 特徴量を「視線のみ」「ストロークのみ」「両方」の3通りで比較する(FEATURE_SETS)。
  4. ランダムフォレストに加えてXGBoost・線形SVMでも予測する(MODELS)。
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
from sklearn.calibration import CalibratedClassifierCV
from sklearn.svm import SVC, LinearSVR
from xgboost import XGBClassifier, XGBRegressor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# 特徴量の抽出などの共通コードは、1つ上の main/app にある
sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import features_v2 as FV2  # noqa: E402
import features_hw as FHW  # noqa: E402

# 視線(アイトラッカー)から計算した特徴量: 39個
GAZE_FEATURES: List[str] = (FV2._FROM_GAZE_FEATURES + FV2._FROM_GAZE_FEATURES_OLD + FV2._FROM_AOI
                            + FV2._FIXED + FV2._NEW_RIGHT_EYE)
# ストローク(ペン)から計算した特徴量: 70特徴量版は25+6=31個(features_v2.pyの25個 + features_hw.pyの6個)、
# 64特徴量版はfeatures_hw.pyの6個(手書き特徴量)を含まない25個
STROKE_FEATURES: List[str] = FV2._FROM_STROKE_FEATURES + FV2._FROM_PEN_FEATURES_OLD + FHW.HW_FEATURES
STROKE_FEATURES_64: List[str] = FV2._FROM_STROKE_FEATURES + FV2._FROM_PEN_FEATURES_OLD
FEATURES: List[str] = FV2.FEATURES + FHW.HW_FEATURES           # 70特徴量(手書き6個を含む)
FEATURES_64: List[str] = FV2.FEATURES                          # 64特徴量(手書き6個を含まない、features_v2.py単独)
assert sorted(GAZE_FEATURES + STROKE_FEATURES) == sorted(FEATURES)
assert sorted(GAZE_FEATURES + STROKE_FEATURES_64) == sorted(FEATURES_64)
assert len(FEATURES) == 70 and len(FEATURES_64) == 64

FEATURE_SETS: Dict[str, List[str]] = {
    '視線のみ': GAZE_FEATURES,
    'ストロークのみ': STROKE_FEATURES,
    '両方': FEATURES,
}
FEATURE_SETS_64: Dict[str, List[str]] = {
    '視線のみ': GAZE_FEATURES,
    'ストロークのみ': STROKE_FEATURES_64,
    '両方': FEATURES_64,
}


def feature_sets_for(n_features: int) -> Dict[str, List[str]]:
    """n_features(64 or 70)に応じたFEATURE_SETSを返す。"""
    return FEATURE_SETS_64 if n_features == 64 else FEATURE_SETS


def features_for(n_features: int) -> List[str]:
    """n_features(64 or 70)に応じた全特徴量のリストを返す(fit_importance用)。"""
    return FEATURES_64 if n_features == 64 else FEATURES


MODELS = ['RF', 'XGBoost', 'SVM']   # SVMは線形カーネル(LinearSVR/SVC(kernel='linear'))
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
    hw = FHW.extract_hw_all(data_dir)
    n_before = len(df)
    df = df.merge(hw, on=['user', 'q'], how='inner', validate='one_to_one')
    assert len(df) == n_before, (len(df), n_before)  # features_hwはfeatures_v2と同じ条件の問題を対象にしている
    print(f'データ: {df["user"].nunique()}人, {df["group"].nunique()}問題, {len(FEATURES)}特徴量 '
          f'(視線{len(GAZE_FEATURES)}・ストローク{len(STROKE_FEATURES)})。特徴量は被験者ごとにz-score化済み\n')
    return standardize_features_by_user(df, FEATURES)


# ---- モデル ----
_XGB_PARAMS = dict(n_estimators=300, max_depth=3, learning_rate=0.05, subsample=0.8,
                   colsample_bytree=0.8, random_state=0, n_jobs=-1)


def new_classifier(model: str, y_train: pd.Series):
    if model == 'RF':
        return RandomForestClassifier(n_estimators=500, random_state=0, class_weight='balanced', n_jobs=-1)
    if model == 'SVM':
        # 線形カーネルのSVM。CalibratedClassifierCV(Platt scaling相当)でpredict_probaを使えるようにする
        # (SVC(probability=True)は非推奨のため)。
        base = SVC(kernel='linear', class_weight='balanced', random_state=0)
        return CalibratedClassifierCV(base, cv=5, ensemble=False)
    pos = int((y_train == 1).sum())
    neg = int((y_train == 0).sum())
    # RFのclass_weight='balanced'に相当する重み付け
    return XGBClassifier(**_XGB_PARAMS, scale_pos_weight=(neg / pos) if pos else 1.0, eval_metric='logloss')


def new_regressor(model: str):
    if model == 'RF':
        return RandomForestRegressor(n_estimators=500, random_state=0, n_jobs=-1)
    if model == 'SVM':
        return LinearSVR(max_iter=20000, random_state=0)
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


BASELINE_NAMES = {'overall': '全体平均', 'same_person': '本人の平均', 'same_question': '同じ問題の平均'}


def louo_regress(df: pd.DataFrame, features: List[str], target: str, model: str,
                  same_person_mode: str = 'loo_mean') -> pd.DataFrame:
    """点数をLOUOで予測する。あわせて3種類の基準を計算する:
      baseline_overall:       学習データ(自分以外の被験者全員・全問題)の平均を常に答える。
      baseline_same_question: 学習データのうち、同じ問題番号(q)の行だけの平均を常に答える
                               (「他の人はこの問題に平均いくつ付けたか」をテスト対象の被験者にも当てはめる)。
      baseline_same_person:   same_person_mode='loo_mean'(既定, 絶対値向け)なら、本人の
                               このテスト問題を除いた他の問題の平均点を答える(本人の別解答のみを
                               使い、モデル学習には使わない)。same_person_mode='zero'(相対値向け)
                               なら常に0を答える — 相対値は本人の平均を引いた値なので、
                               「本人の平均どおり」という予測はそのまま0になる。loo_mean式を相対値に
                               そのまま使うと、本人の相対値の合計が定義上0になるため、他の問題の
                               平均がテスト問題自身の値と算術的に結びついてしまう(リークになる)。
    """
    x, y = df[features], df[target]
    out = df[['user', 'q', 'group', target]].copy()
    out['pred'] = np.nan
    out['baseline_overall'] = np.nan
    out['baseline_same_question'] = np.nan
    for train_i, test_i in LeaveOneGroupOut().split(x, y, groups=df['user']):
        m = new_regressor(model).fit(x.iloc[train_i], y.iloc[train_i])
        out.iloc[test_i, out.columns.get_loc('pred')] = m.predict(x.iloc[test_i])
        out.iloc[test_i, out.columns.get_loc('baseline_overall')] = y.iloc[train_i].mean()
        q_mean = y.iloc[train_i].groupby(df['q'].iloc[train_i]).mean()
        out.iloc[test_i, out.columns.get_loc('baseline_same_question')] = (
            df['q'].iloc[test_i].map(q_mean).to_numpy())

    if same_person_mode == 'zero':
        out['baseline_same_person'] = 0.0
    else:
        n = df.groupby('user')[target].transform('size')
        total = df.groupby('user')[target].transform('sum')
        out['baseline_same_person'] = ((total - y) / (n - 1)).to_numpy()
    return out


# ---- LOQO / LOSO+LOQO(二重ホールドアウト) ----
def _user_fold_assignment(users: np.ndarray, n_folds: int, seed: int = 0) -> Dict[str, int]:
    rng = np.random.default_rng(seed)
    shuffled = rng.permutation(np.sort(users))
    return {u: i % n_folds for i, u in enumerate(shuffled)}


def _loo_group_mean(df: pd.DataFrame, col: str, group_col: str) -> pd.Series:
    """group_col(例: 'q'や'user')でグループ化し、各行についてそのグループの「自分以外」の
    col平均を返す(leave-one-out)。同じグループ内で自分の行を使わずに計算するため、
    LOUO・LOQO・LOSO+LOQOのどのスキームでも(モデルが学習に使うデータとは独立に)
    常に同じ値になる = 「本人の平均」「同じ問題の平均」はスキームに依存しない基準。"""
    n = df.groupby(group_col)[col].transform('size')
    total = df.groupby(group_col)[col].transform('sum')
    return (total - df[col]) / (n - 1)


def _loso_loqo_fold_info(df: pd.DataFrame, n_user_folds: int, seed: int = 0):
    """被験者をn_user_folds個のブロックに分けたfold番号(行ごと)と、問題番号×ブロックの
    CVセルのラベル(行ごと)を返す。loso_loqo_splitsとcv_cellラベル付けで共有して使う。"""
    users = df['user'].unique()
    fold_of_user = _user_fold_assignment(users, n_user_folds, seed)
    user_fold = df['user'].map(fold_of_user)
    cv_cell = 'q' + df['q'].astype(str) + '_f' + user_fold.astype(str)
    return user_fold, cv_cell


def cv_splits(df: pd.DataFrame, scheme: str, n_user_folds: int = 5, seed: int = 0):
    """scheme('LOSO'|'LOQO'|'LOSO+LOQO')に応じた(train_idx, test_idx)の位置インデックスの列を返す。

    LOSO: 被験者ごとに除く(43分割)。LOQO: 問題番号ごとに除く(10分割)。
    LOSO+LOQO: 被験者・問題を両方除く二重ホールドアウト。真の意味での「1行だけ除く」二重
    ホールドアウトは43人×10問=430通りの組み合わせごとに別モデルの学習が必要で計算時間が
    現実的でないため、被験者をn_user_folds個のブロックに分け、問題番号×被験者ブロックの
    組み合わせ(10 x n_user_folds通り)ごとに、その問題・そのブロックの被験者を両方学習データ
    から除く近似を使う(「新しい被験者のグループが、新しい問題を解く」場面に相当)。
    """
    if scheme == 'LOSO':
        yield from LeaveOneGroupOut().split(df, groups=df['user'])
        return
    if scheme == 'LOQO':
        yield from LeaveOneGroupOut().split(df, groups=df['q'])
        return
    if scheme != 'LOSO+LOQO':
        raise ValueError(f'unknown scheme: {scheme}')
    user_fold, _ = _loso_loqo_fold_info(df, n_user_folds, seed)
    user_fold = user_fold.to_numpy()
    qs = df['q'].to_numpy()
    idx = np.arange(len(df))
    for qv in sorted(df['q'].unique()):
        for f in range(n_user_folds):
            test_mask = (qs == qv) & (user_fold == f)
            if not test_mask.any():
                continue
            train_mask = (qs != qv) & (user_fold != f)
            yield idx[train_mask], idx[test_mask]


def bootstrap_group_for_scheme(df: pd.DataFrame, scheme: str, n_user_folds: int = 5,
                                seed: int = 0) -> pd.Series:
    """スキームに応じた、クラスタ・ブートストラップの再抽出単位を返す。
    LOSO(新しい被験者への汎化)は被験者単位、LOQO(新しい問題への汎化)は問題単位、
    LOSO+LOQO(両方新しい場合への汎化)はCVセル(問題×被験者ブロック)単位で再抽出する。"""
    if scheme == 'LOSO':
        return df['user']
    if scheme == 'LOQO':
        return df['q']
    _, cv_cell = _loso_loqo_fold_info(df, n_user_folds, seed)
    return cv_cell


def general_regress(df: pd.DataFrame, features: List[str], target: str, model: str, scheme: str,
                     n_user_folds: int = 5, seed: int = 0,
                     same_person_mode: str = 'loo_mean') -> pd.DataFrame:
    """点数をscheme('LOSO'|'LOQO'|'LOSO+LOQO')で予測し、3種類の基準をすべて計算する
    (louo_regressのLOSO専用版を、任意のスキームに一般化したもの)。
    baseline_same_question・baseline_same_personは全データ(本人/その問題を除く)から
    計算するため、スキームによらず常に同じ値になる(LOSOの場合は既存のlouo_regressと一致)。
    baseline_overallだけは、そのfoldで実際にモデルが学習したデータの平均になるため、
    スキームごとに異なる(「学習データ全体の平均」という定義は変えず、学習データの中身が
    スキームごとに変わる)。same_person_mode='zero'は相対値向け(louo_regress参照)。
    """
    x, y = df[features], df[target]
    out = df[['user', 'q', 'group', target]].copy()
    out['pred'] = np.nan
    out['baseline_overall'] = np.nan
    out['baseline_same_question'] = _loo_group_mean(df, target, 'q').to_numpy()
    out['baseline_same_person'] = (
        np.zeros(len(df)) if same_person_mode == 'zero'
        else _loo_group_mean(df, target, 'user').to_numpy())

    for train_i, test_i in cv_splits(df, scheme, n_user_folds, seed):
        m = new_regressor(model).fit(x.iloc[train_i], y.iloc[train_i])
        out.iloc[test_i, out.columns.get_loc('pred')] = m.predict(x.iloc[test_i])
        out.iloc[test_i, out.columns.get_loc('baseline_overall')] = y.iloc[train_i].mean()
    return out


def general_classify(df: pd.DataFrame, features: List[str], model: str, scheme: str,
                      n_user_folds: int = 5, seed: int = 0) -> pd.DataFrame:
    """df['y'](0/1)をscheme('LOSO'|'LOQO'|'LOSO+LOQO')で予測し、3種類の基準をすべて計算する
    (louo_classifyを任意のスキームに一般化したもの)。基準の作り方はgeneral_regressと同じ
    (same_question・same_personは全データから、overallは実際の学習データの多数派から)。"""
    x, y = df[features], df['y']
    out = df[['user', 'q', 'group']].copy()
    out['y'] = y.values
    out['prob'] = np.nan
    out['baseline_overall'] = np.nan
    out['baseline_same_question'] = (_loo_group_mean(df, 'y', 'q') > 0.5).astype(int).to_numpy()
    out['baseline_same_person'] = (_loo_group_mean(df, 'y', 'user') > 0.5).astype(int).to_numpy()

    for train_i, test_i in cv_splits(df, scheme, n_user_folds, seed):
        y_tr = y.iloc[train_i]
        if y_tr.nunique() < 2:
            prob = np.full(len(test_i), float(y_tr.iloc[0]))
        else:
            m = new_classifier(model, y_tr).fit(x.iloc[train_i], y_tr)
            prob = m.predict_proba(x.iloc[test_i])[:, list(m.classes_).index(1)]
        out.iloc[test_i, out.columns.get_loc('prob')] = prob
        out.iloc[test_i, out.columns.get_loc('baseline_overall')] = float(y_tr.mean() > 0.5)
    out['pred'] = (out['prob'] >= 0.5).astype(int)
    out['baseline_overall'] = out['baseline_overall'].astype(int)
    return out


def regression_row_multi(q: pd.DataFrame, target: str, bootstrap_group: pd.Series) -> dict:
    """regression_row(常に被験者単位でブートストラップするLOSO専用版)を一般化し、
    bootstrap_group(LOSOなら被験者、LOQOなら問題番号、LOSO+LOQOならCVセル)を
    外から指定できるようにしたもの。3種類の基準すべてとの差を検定する点は同じ。
    r2(sklearnの通常のR2、全体平均を分母に使う)に加えて、r2_vs_overall/same_person/
    same_questionとして、分母の平均を3種類の基準それぞれに置き換えたR2も出す(_r2_vs_baseline)。
    0ならその基準と同等、負ならその基準より悪いことを意味する。"""
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

    y = q[target]
    em = (y - q['pred']).abs().to_numpy()
    row = {
        'questions': len(q),
        'mae': mean_absolute_error(y, q['pred']),
        'rmse': float(np.sqrt(mean_squared_error(y, q['pred']))),
        'r2': r2_score(y, q['pred']),
    }
    for key in BASELINE_NAMES:
        eb = (y - q[f'baseline_{key}']).abs().to_numpy()
        diff, dlo, dhi, pval = cluster_bootstrap_diff(bootstrap_group, eb, em)
        row[f'baseline_mae_{key}'] = mean_absolute_error(y, q[f'baseline_{key}'])
        row[f'mae_improvement_{key}'] = diff
        row[f'diff_ci_low_{key}'] = dlo
        row[f'diff_ci_high_{key}'] = dhi
        row[f'p_bootstrap_{key}'] = pval
        row[f'significant_{key}'] = _sig_label(dlo, dhi)
        row[f'r2_vs_{key}'] = _r2_vs_baseline(y, q['pred'], q[f'baseline_{key}'])
    return row


def classification_row_multi(q: pd.DataFrame, y_col: str, pred_col: str, score_col: str,
                              bootstrap_group: pd.Series) -> dict:
    """classification_row(常に被験者単位・基準1種類のLOSO専用版)を一般化し、
    bootstrap_groupを外から指定できるようにしたうえ、3種類の基準すべて
    (baseline_overall/baseline_same_person/baseline_same_question)との正解率の差を検定する。"""
    from sklearn.metrics import f1_score
    from stats_utils import wilson_interval

    y, p = q[y_col].astype(int), q[pred_col].astype(int)
    correct = int((y == p).sum())
    lo, hi = wilson_interval(correct, len(q))
    row = {
        'questions': len(q), 'high_questions': int(y.sum()),
        'acc': correct / len(q), 'acc_ci_low': lo, 'acc_ci_high': hi,
        'macro_f1': f1_score(y, p, average='macro', zero_division=0),
    }
    for key in BASELINE_NAMES:
        b = q[f'baseline_{key}'].astype(int)
        diff, dlo, dhi, pval = cluster_bootstrap_diff(
            bootstrap_group, (y == p).to_numpy(float), (y == b).to_numpy(float))
        row[f'baseline_acc_{key}'] = float((y == b).mean())
        row[f'acc_diff_{key}'] = diff
        row[f'diff_ci_low_{key}'] = dlo
        row[f'diff_ci_high_{key}'] = dhi
        row[f'p_bootstrap_{key}'] = pval
        row[f'significant_{key}'] = _sig_label(dlo, dhi)
    row.update(auc_fields(bootstrap_group, y, q[score_col]))
    return row


def fit_importance(df: pd.DataFrame, features: List[str], y: pd.Series, model: str, kind: str):
    """全データで学習したモデルと特徴量重要度を返す(kind='clf' or 'reg')。
    線形SVM(RF/XGBoostのfeature_importances_を持たない)は、係数の絶対値を重要度として使う
    (分類はCalibratedClassifierCVで包んでいるため、内部の各foldのSVMの係数を平均する)。"""
    m = new_classifier(model, y) if kind == 'clf' else new_regressor(model)
    m.fit(df[features], y)
    if hasattr(m, 'feature_importances_'):
        imp = m.feature_importances_
    elif hasattr(m, 'coef_'):
        imp = np.abs(np.ravel(m.coef_))
    else:
        coefs = np.mean([np.ravel(c.estimator.coef_) for c in m.calibrated_classifiers_], axis=0)
        imp = np.abs(coefs)
    return m, pd.Series(imp, index=features)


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


def _r2_vs_baseline(y: pd.Series, pred: pd.Series, baseline: pd.Series) -> float:
    """通常のR2(1 - 残差平方和/全体平均からの偏差平方和)を、分母の「平均」を任意の基準列
    (baseline_overall/same_person/same_questionのいずれか)に置き換えた版。0ならモデルは
    その基準と同じ、負ならその基準より悪い、1に近いほどその基準を大きく上回ることを意味する。"""
    ss_res = float(np.sum((y.to_numpy() - pred.to_numpy()) ** 2))
    ss_baseline = float(np.sum((y.to_numpy() - baseline.to_numpy()) ** 2))
    return 1 - ss_res / ss_baseline if ss_baseline > 0 else np.nan


def regression_row(q: pd.DataFrame, target: str) -> dict:
    """MAE・RMSE・R2と、3種類の基準(全体平均・本人の平均・同じ問題の平均)それぞれとのMAEの差の
    ブートストラップ検定。あわせてr2_vs_overall/same_person/same_questionとして、3種類の
    基準それぞれを分母に使ったR2も出す(_r2_vs_baseline、0ならその基準と同等)。"""
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

    y = q[target]
    em = (y - q['pred']).abs().to_numpy()
    row = {
        'questions': len(q),
        'mae': mean_absolute_error(y, q['pred']),
        'rmse': float(np.sqrt(mean_squared_error(y, q['pred']))),
        'r2': r2_score(y, q['pred']),
    }
    for key in BASELINE_NAMES:
        eb = (y - q[f'baseline_{key}']).abs().to_numpy()
        # MAEの改善量 = 基準MAE - モデルMAE(正ならモデルが良い)
        diff, dlo, dhi, pval = cluster_bootstrap_diff(q['user'], eb, em)
        row[f'baseline_mae_{key}'] = mean_absolute_error(y, q[f'baseline_{key}'])
        row[f'mae_improvement_{key}'] = diff
        row[f'diff_ci_low_{key}'] = dlo
        row[f'diff_ci_high_{key}'] = dhi
        row[f'p_bootstrap_{key}'] = pval
        row[f'significant_{key}'] = _sig_label(dlo, dhi)
        row[f'r2_vs_{key}'] = _r2_vs_baseline(y, q['pred'], q[f'baseline_{key}'])
    return row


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
        base_txt = ' / '.join(
            f'{label} {row[f"baseline_mae_{key}"]:.3f}(改善{row[f"mae_improvement_{key}"]:+.3f}, '
            f'p={row[f"p_bootstrap_{key}"]:.3f}, {row[f"significant_{key}"]}, '
            f'R2対{label} {row[f"r2_vs_{key}"]:.3f})'
            for key, label in BASELINE_NAMES.items())
        print(f'  [{model:7s}] {fs:8s}: MAE {row["mae"]:.3f} | 基準: {base_txt} | '
              f'R2(全体平均基準) {row["r2"]:.3f}')


def _auc_text(row: dict) -> str:
    return (f'AUC {row["auc"]:.3f} (95%CI {row["auc_ci_low"]:.3f}〜{row["auc_ci_high"]:.3f}, '
            f'p={row["auc_p_vs_0.5"]:.3f}, {row["auc_significant"]})')
