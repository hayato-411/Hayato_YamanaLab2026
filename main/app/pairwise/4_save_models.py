"""43人全員のデータで本人内ペアワイズ学習のモデルを学習し、前処理の値と一緒に保存する(4つの負荷 × 線形・XGBoost・RF)。

全員で学習するので、このモデルの精度は評価できない(精度は 4_evaluation_*.py のLOUOの値を使う)。
保存する内容:
  model         線形=重みw(70)、XGBoost=XGBRanker、RF=RandomForestClassifier(2問の特徴量の差を入力する)
  problem_mean  問題ごとの特徴量の平均(10問×70)    sd  特徴量の標準偏差(70)    clip  打ち切り
  base_q        問題ごとの評定値の平均(10)          c   スコアを点数に直す係数
使い方: .venv-ml/bin/python main/app/pairwise/4_save_models.py → pairwise/output/pairwise_{model}_{target}.joblib
"""
import os

import joblib
import numpy as np

import pairwise_common as P

NAMES = {'線形': 'linear', 'XGBoost': 'xgboost', 'RF': 'rf'}


def pair_scores(bundle, X):
    """1人の10問の特徴量X(問題番号順の10×70、bundle['features']の順)から、行動のみのペアのスコアS(10×10)を返す。
    S[i, j] > 0 なら、問題iのほうが負荷が高いと予測する。"""
    v = (X - bundle['problem_mean']) / np.where(bundle['sd'] > 0, bundle['sd'], np.inf)
    v = np.clip(v, -bundle['clip'], bundle['clip'])
    m = bundle['model']
    if bundle['model_type'] == 'RF':
        d = (v[:, None, :] - v[None, :, :]).reshape(100, -1)
        S = ((m.predict_proba(d)[:, 1] - m.predict_proba(-d)[:, 1]) / 2).reshape(10, 10)
        return np.round(S, 12)
    g = v @ m if bundle['model_type'] == '線形' else m.predict(v)
    return g[:, None] - g[None, :]


def main():
    df = P.load_dataset()
    users = list(df['user'].drop_duplicates())
    n = len(users)
    Xs = df[P.FEATURES].to_numpy(float).reshape(n, 10, -1)
    ORD = df['order'].to_numpy().reshape(n, 10)
    Xc = P.center_and_scale(Xs, Xs[0])[0]
    mean = np.nanmean(Xs, 0)
    sd = np.nanstd((Xs - mean).reshape(n * 10, -1), axis=0, ddof=1)
    full = int(np.flatnonzero(~np.isnan(Xs).any((1, 2)))[0])   # 除外の無い人(再読み込みの確認用)
    grp = np.arange(n) % P.N_FOLD_C
    for t in P.TARGETS:
        Y = df[t].to_numpy(float).reshape(n, 10)
        Z = Y - P.loo_mean(Y)
        for name, fit in P.FIT.items():
            G, S_cv = np.zeros_like(Z), np.zeros((n, len(P.PI)))
            for f in range(P.N_FOLD_C):   # c は評価のときと同じく、学習に使っていない組のスコアで決める
                fn, _ = fit(Xc[grp != f], Z[grp != f])
                G[grp == f], S = P.predict(fn, Xc[grp == f], ORD[grp == f])
                S_cv[grp == f] = S[..., P.PI, P.PJ]
            fn, _ = fit(Xc, Z)
            bundle = {'model_type': name, 'target': t, 'model': fn.model, 'features': P.FEATURES, 'problem_mean': mean,
                      'sd': sd, 'clip': P.CLIP_Z, 'base_q': np.nanmean(Y, 0), 'c': P.scale_c(name, G, S_cv, Z),
                      'n_users': n}
            path = os.path.join(P.OUT_DIR, f'pairwise_{NAMES[name]}_{t}.joblib')
            joblib.dump(bundle, path, compress=3)
            # 読み込み直したモデルが、保存前と同じ予測になることを確かめる
            X0 = Xs[full]
            v = np.clip((X0 - mean) / np.where(sd > 0, sd, np.inf), -P.CLIP_Z, P.CLIP_Z)
            S_mem = P.predict(fn, v, ORD[full])[1]
            diff = np.abs(pair_scores(joblib.load(path), X0) - S_mem).max()
            assert diff < 1e-5, (path, diff)
            print(os.path.basename(path), 'c=%.3f' % bundle['c'], '再読み込みの差=%.1e' % diff, flush=True)


if __name__ == '__main__':
    main()
