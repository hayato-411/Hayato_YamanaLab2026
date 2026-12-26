"""回帰(v3): 認知負荷の平均点をそのまま予測する。

2_evaluation_regression_v2.py からの変更点(詳細は eval_v3_common.py):
  - 特徴量を被験者ごとにz-score化する
  - LOUO(被験者ごとに除く)だけで評価する
  - 特徴量「視線のみ」「ストロークのみ」「両方」を比較する
  - ランダムフォレストとXGBoostの結果を別シートに出す
  - 基準(学習データの平均点)とのMAEの差を、被験者単位のブートストラップで検定する

使い方(プロジェクトのルートから):
    .venv-ml/bin/python main/app/score_prediction/3_evaluation_regression_v3.py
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


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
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
        print(f'--- {target_label(target)} ({df[target].min():.1f}〜{df[target].max():.1f}点)')
        for model in C.MODELS:
            for fs, feats in feature_sets.items():
                q = C.louo_regress(df, feats, target, model)
                row = C.regression_row(q, target)
                C.print_row(model, fs, row, 'reg')
                tables[model].append({'target': target, 'feature_set': fs, 'evaluation': C.EVALUATION, **row})
                q = q.rename(columns={target: 'y'})
                q.insert(0, 'feature_set', fs)
                q.insert(0, 'model', model)
                q.insert(0, 'target', target)
                preds.append(q)
            m, imp = C.fit_importance(df, FEATURES, df[target], model, 'reg')
            importances[model][target] = imp
            joblib.dump({'model': m, 'features': FEATURES, 'standardized_by_user': True},
                        os.path.join(out_dir, f'{model.lower()}_v3_regression_{target}.joblib'))
        print()

    path = os.path.join(out_dir, 'evaluation_v3_regression.xlsx')
    C.write_excel(path, {m: pd.DataFrame(t) for m, t in tables.items()}, pd.concat(preds),
                  {m: pd.DataFrame(v) for m, v in importances.items()})
    print(f'出力: {path}')


if __name__ == '__main__':
    main()
