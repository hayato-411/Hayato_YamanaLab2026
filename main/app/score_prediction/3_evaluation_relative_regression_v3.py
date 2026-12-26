"""被験者内で相対化したアンケート点数を、直接回帰で予測する(v3)。

  - 平均差版(--mode meandiff): 正解 = 点数 - その被験者の(全問題の)平均点
  - z-score版(--mode zscore):  正解 = 点数を被験者ごとにz-score化した値
    (点数の標準偏差が0でz-scoreが定義できない被験者は、そのカテゴリの評価から除外する)

3_evaluation_relative_binary_v3.py は「点数そのものを回帰 → 予測値を相対化 → 2値化」だったのに対し、
こちらは相対値そのものを学習・予測する。基準は「学習データの相対値の平均を常に答える」
(相対値は被験者ごとに平均0なので、実質的には「常に0(=その人の平均どおり)」と答える予測)。
評価指標はMAE(相対値の単位。平均差版は点、z-score版は標準偏差)。

その他(特徴量の被験者ごとの標準化、LOUOのみ、視線のみ/ストロークのみ/両方、RF/XGBoost、
被験者単位のブートストラップ検定)は他のv3評価と同じ(eval_v3_common.py)。

使い方(プロジェクトのルートから):
    .venv-ml/bin/python main/app/score_prediction/3_evaluation_relative_regression_v3.py --mode meandiff
    .venv-ml/bin/python main/app/score_prediction/3_evaluation_relative_regression_v3.py --mode zscore
"""
import argparse
import os
import sys

import joblib
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eval_v3_common as C  # noqa: E402
from features_v2 import TARGETS, target_label  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))


def relative_score(score: pd.Series, user: pd.Series, mode: str) -> pd.Series:
    g = score.groupby(user)
    if mode == 'zscore':
        return (score - g.transform('mean')) / g.transform('std')
    return score - g.transform('mean')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--mode', choices=['meandiff', 'zscore'], required=True)
    parser.add_argument('--features', choices=['64', '70'], default='70',
                        help='64=features_v2.pyのみ、70=手書き特徴量(features_hw.py)6個を含む(既定)')
    parser.add_argument('--data-dir', default=os.path.join(ROOT, 'data'))
    parser.add_argument('--output-dir', default=os.path.join(ROOT, 'main', 'app', 'score_prediction', 'output'))
    args = parser.parse_args()
    n_features = int(args.features)
    feature_sets = C.feature_sets_for(n_features)
    FEATURES = C.features_for(n_features)
    out_dir = os.path.join(args.output_dir, f'{n_features}features')
    os.makedirs(out_dir, exist_ok=True)

    df = C.load_standardized(args.data_dir)
    tables = {m: [] for m in C.MODELS}
    preds, importances = [], {m: {} for m in C.MODELS}
    for target in TARGETS:
        col = f'{target}_rel'
        df[col] = relative_score(df[target], df['user'], args.mode)
        d = df[df[col].notna()].reset_index(drop=True)
        excluded = len(df) - len(d)
        print(f'--- {target_label(target)} [{args.mode}] 相対値 {d[col].min():.2f}〜{d[col].max():.2f}' +
              (f'、標準偏差0のため除外 {excluded}問({df.loc[df[col].isna(), "user"].nunique()}人)' if excluded else ''))
        for model in C.MODELS:
            for fs, feats in feature_sets.items():
                q = C.louo_regress(d, feats, col, model, same_person_mode='zero')
                row = C.regression_row(q, col)
                row['excluded_zero_std'] = excluded
                C.print_row(model, fs, row, 'reg')
                tables[model].append({'target': target, 'feature_set': fs, 'evaluation': C.EVALUATION, **row})
                q = q.rename(columns={col: 'y'})
                q.insert(4, 'score', d[target].values)
                q.insert(0, 'feature_set', fs)
                q.insert(0, 'model', model)
                q.insert(0, 'target', target)
                preds.append(q)
            m, imp = C.fit_importance(d, FEATURES, d[col], model, 'reg')
            importances[model][target] = imp
            joblib.dump({'model': m, 'features': FEATURES, 'standardized_by_user': True, 'label': args.mode},
                        os.path.join(out_dir, f'{model.lower()}_v3_{args.mode}_regression_{target}.joblib'))
        print()

    path = os.path.join(out_dir, f'evaluation_v3_{args.mode}_regression.xlsx')
    C.write_excel(path, {m: pd.DataFrame(t) for m, t in tables.items()}, pd.concat(preds),
                  {m: pd.DataFrame(v) for m, v in importances.items()})
    print(f'出力: {path}')


if __name__ == '__main__':
    main()
