"""被験者内で相対化した2値分類(v3)。z-score版と平均差版の2つの評価を、このスクリプトで行う。

  - z-score版(--mode zscore):  実際の点数・回帰の予測値を被験者ごとにz-score化し、0以上を「高」。
    標準偏差が0(z-scoreが定義できない)の被験者は、その評価から除外する。
  - 平均差版(--mode meandiff): 被験者自身の平均点との差(平均を引くだけ)が0以上を「高」。
どちらも、まずLOUOの回帰で点数を予測し、その予測値を同じ方法で2値化してモデルの予測とする
(2_evaluation_zscore_binary_v2.py・2_evaluation_meandiff_binary_v2.py と同じ考え方)。
基準は全体の多数派(v2と同じ)。

2_evaluation_*_binary_v2.py からの変更点(詳細は eval_v3_common.py):
  - 特徴量を被験者ごとにz-score化する
  - LOUO(被験者ごとに除く)だけで評価する
  - 特徴量「視線のみ」「ストロークのみ」「両方」を比較する
  - ランダムフォレストとXGBoostの結果を別シートに出す
  - 基準との正解率の差を、被験者単位のブートストラップで検定する

使い方(プロジェクトのルートから):
    .venv-ml/bin/python main/app/score_prediction/3_evaluation_relative_binary_v3.py --mode zscore
    .venv-ml/bin/python main/app/score_prediction/3_evaluation_relative_binary_v3.py --mode meandiff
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


def relative(series: pd.Series, user: pd.Series, mode: str) -> pd.Series:
    g = series.groupby(user)
    if mode == 'zscore':
        return (series - g.transform('mean')) / g.transform('std')
    return series - g.transform('mean')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--mode', choices=['zscore', 'meandiff'], required=True)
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
        print(f'--- {target_label(target)} [{args.mode}]')
        for model in C.MODELS:
            for fs, feats in feature_sets.items():
                q = C.louo_regress(df, feats, target, model)
                r_actual = relative(q[target], q['user'], args.mode)
                r_pred = relative(q['pred'], q['user'], args.mode)
                valid = r_actual.notna() & r_pred.notna()
                excluded = int((~valid).sum())
                q = q[valid].drop(columns=['baseline_overall', 'baseline_same_question', 'baseline_same_person']).copy()
                q['rel_actual'], q['rel_pred'] = r_actual[valid], r_pred[valid]
                q['y'] = (q['rel_actual'] >= 0).astype(int)
                q['pred_class'] = (q['rel_pred'] >= 0).astype(int)
                q['majority'] = int(q['y'].mean() >= 0.5)
                row = C.classification_row(q, 'y', 'pred_class', 'majority', score_col='rel_pred')
                row['excluded_zero_std'] = excluded
                C.print_row(model, fs, row, 'clf')
                tables[model].append({'target': target, 'feature_set': fs, 'evaluation': C.EVALUATION, **row})
                q.insert(0, 'feature_set', fs)
                q.insert(0, 'model', model)
                q.insert(0, 'target', target)
                preds.append(q)
            m, imp = C.fit_importance(df, FEATURES, df[target], model, 'reg')
            importances[model][target] = imp
            joblib.dump({'model': m, 'features': FEATURES, 'standardized_by_user': True},
                        os.path.join(out_dir, f'{model.lower()}_v3_{args.mode}_binary_{target}.joblib'))
        print()

    path = os.path.join(out_dir, f'evaluation_v3_{args.mode}_binary.xlsx')
    C.write_excel(path, {m: pd.DataFrame(t) for m, t in tables.items()}, pd.concat(preds),
                  {m: pd.DataFrame(v) for m, v in importances.items()})
    print(f'出力: {path}')


if __name__ == '__main__':
    main()
