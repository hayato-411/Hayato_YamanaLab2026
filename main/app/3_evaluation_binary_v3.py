"""2値分類(v3): 認知負荷の平均点が threshold(既定5)点以上を「高」、未満を「低」として分類する。

2_evaluation_binary_v2.py からの変更点(詳細は eval_v3_common.py):
  - 特徴量を被験者ごとにz-score化する
  - LOUO(被験者ごとに除く)だけで評価する
  - 特徴量「視線のみ」「ストロークのみ」「両方」を比較する
  - ランダムフォレストとXGBoostの結果を別シートに出す
  - 基準(学習側の多数派)との正解率の差を、被験者単位のブートストラップで検定する

使い方(プロジェクトのルートから):
    .venv-ml/bin/python main/app/3_evaluation_binary_v3.py
"""
import argparse
import os
import sys

import joblib
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eval_v3_common as C  # noqa: E402
from features_v2 import FEATURES, TARGETS, target_label  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--data-dir', default=os.path.join(ROOT, 'data'))
    parser.add_argument('--threshold', type=float, default=5)
    parser.add_argument('--output-dir', default=os.path.join(ROOT, 'main', 'app', 'output'))
    args = parser.parse_args()
    os.makedirs(args.output_dir, exist_ok=True)

    df = C.load_standardized(args.data_dir)
    tables = {m: [] for m in C.MODELS}
    preds, importances = [], {m: {} for m in C.MODELS}
    for target in TARGETS:
        df['y'] = (df[target] >= args.threshold).astype(int)
        print(f'--- {target_label(target)}: 高={int(df["y"].sum())}, 低={int((1 - df["y"]).sum())}')
        for model in C.MODELS:
            for fs, feats in C.FEATURE_SETS.items():
                q = C.louo_classify(df, feats, model)
                row = C.classification_row(q, 'y', 'pred', 'baseline', score_col='prob')
                C.print_row(model, fs, row, 'clf')
                tables[model].append({'target': target, 'feature_set': fs, 'evaluation': C.EVALUATION, **row})
                q.insert(0, 'feature_set', fs)
                q.insert(0, 'model', model)
                q.insert(0, 'target', target)
                preds.append(q)
            m, imp = C.fit_importance(df, FEATURES, df['y'], model, 'clf')
            importances[model][target] = imp
            joblib.dump({'model': m, 'features': FEATURES, 'threshold': args.threshold, 'standardized_by_user': True},
                        os.path.join(args.output_dir, f'{model.lower()}_v3_binary_{target}.joblib'))
        print()

    path = os.path.join(args.output_dir, 'evaluation_v3_binary.xlsx')
    C.write_excel(path, {m: pd.DataFrame(t) for m, t in tables.items()}, pd.concat(preds),
                  {m: pd.DataFrame(v) for m, v in importances.items()})
    print(f'出力: {path}')


if __name__ == '__main__':
    main()
