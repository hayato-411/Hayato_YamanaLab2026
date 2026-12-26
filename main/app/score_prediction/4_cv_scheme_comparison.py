"""すべての評価モデル(絶対値・被験者内相対値の平均差版・z-score版 x 回帰・2値分類)について、
LOSO・LOQO・LOSO+LOQO(二重ホールドアウト)のそれぞれで予測し、3種類の基準
(全体平均・本人の平均・同じ問題の平均)すべてと比較する。基準との差は、スキームに応じた単位
(LOSOなら被験者、LOQOなら問題番号、LOSO+LOQOならCVセル)でクラスタ・ブートストラップ検定する。

既存の3_evaluation_*_v3.pyはLOSO(LOUO)のみだが、ここではその出力形式(3基準すべてとの比較)
をそのままLOQO・LOSO+LOQOにも広げている。baseline_same_question・baseline_same_personは
全データ(本人/その問題を除く)から計算するためスキームによらず同じ値になり、baseline_overall
だけがそのfoldの実際の学習データの平均になる(スキームごとに異なる)。詳細はeval_v3_common.py
のgeneral_regress/general_classify/cv_splitsのdocstringを参照。

LOSO+LOQOは計算量の都合で、被験者を--n-user-foldsブロックに分けた近似(詳細はcv_splitsの
docstring参照)。

出力は1つのExcelに、config(絶対値・平均誤差・zscore)×回帰/分類の
組み合わせごとにシートを分ける(計6シート。分類シート名は末尾に「_分類」を付ける)。
同じ評価条件のRFとXGBoostは1シートにまとめ、モデルごとのブロックを左から右へ並べる。各ブロックは
スキームごとの表を上から3つ並べる。分類シートのみ、各表の右側にAUCだけの表を追加で置く。

使い方(プロジェクトのルートから):
    .venv-ml/bin/python main/app/score_prediction/4_cv_scheme_comparison.py
"""
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eval_v3_common as C  # noqa: E402
from features_v2 import TARGETS, target_label  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
SCHEMES = ['LOSO', 'LOQO', 'LOSO+LOQO']
SCHEME_LABELS = {
    'LOSO': '被験者ごとに除く(LOSO)',
    'LOQO': '問題ごとに除く(LOQO)',
    'LOSO+LOQO': '被験者・問題を両方除く(LOSO+LOQO、被験者はブロック近似)',
}
AUC_THRESHOLD = {'absolute': 5.0, 'relative_meandiff': 0.0, 'relative_zscore': 0.0}
CONFIG_LABELS = {'absolute': '絶対値', 'relative_meandiff': '平均誤差', 'relative_zscore': 'zscore'}

ID_COLS = ['target', 'feature_set']
REG_MAIN_COLS = ID_COLS + ['questions', 'mae', 'rmse', 'r2'] + [
    f'{stat}_{key}' for key in C.BASELINE_NAMES
    for stat in ['baseline_mae', 'mae_improvement', 'p_bootstrap', 'significant', 'r2_vs']]

CLF_MAIN_COLS = ID_COLS + ['questions', 'high_questions', 'acc', 'macro_f1'] + [
    f'{stat}_{key}' for key in C.BASELINE_NAMES
    for stat in ['baseline_acc', 'acc_diff', 'p_bootstrap', 'significant']]
CLF_AUC_COLS = ID_COLS + ['auc', 'auc_ci_low', 'auc_ci_high', 'auc_p_vs_0.5', 'auc_significant']


def relative_score(score: pd.Series, user: pd.Series, mode: str) -> pd.Series:
    g = score.groupby(user)
    if mode == 'zscore':
        return (score - g.transform('mean')) / g.transform('std')
    return score - g.transform('mean')


def build_absolute(df: pd.DataFrame, target: str):
    return df, target


def make_relative_builder(mode: str):
    def build(df: pd.DataFrame, target: str):
        col = f'{target}_rel_{mode}'
        d = df.copy()
        d[col] = relative_score(d[target], d['user'], mode)
        d = d[d[col].notna()].reset_index(drop=True)
        return d, col
    return build


CONFIG_BUILDERS = {
    'absolute': build_absolute,
    'relative_meandiff': make_relative_builder('meandiff'),
    'relative_zscore': make_relative_builder('zscore'),
}


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--features', choices=['64', '70'], default='70',
                        help='64=features_v2.pyのみ、70=手書き特徴量(features_hw.py)6個を含む(既定)')
    parser.add_argument('--data-dir', default=os.path.join(ROOT, 'data'))
    parser.add_argument('--output-dir', default=os.path.join(ROOT, 'main', 'app', 'score_prediction', 'output'))
    parser.add_argument('--n-user-folds', type=int, default=5, help='LOSO+LOQOで被験者を分けるブロック数')
    args = parser.parse_args()
    n_user_folds = args.n_user_folds
    n_features = int(args.features)
    feature_sets = C.feature_sets_for(n_features)
    out_dir = os.path.join(args.output_dir, f'{n_features}features')
    os.makedirs(out_dir, exist_ok=True)

    df = C.load_standardized(args.data_dir)
    reg_rows = {s: [] for s in SCHEMES}
    clf_rows = {s: [] for s in SCHEMES}
    clf_auc_rows = {s: [] for s in SCHEMES}

    for config_name, build in CONFIG_BUILDERS.items():
        threshold = AUC_THRESHOLD[config_name]
        same_person_mode = 'loo_mean' if config_name == 'absolute' else 'zero'
        for target in TARGETS:
            d, col = build(df, target)
            d = d.copy()
            d['y'] = (d[col] >= threshold).astype(int)
            for model in C.MODELS:
                for fs, feats in feature_sets.items():
                    print(f'{config_name} / {target_label(target)} / {model} / {fs}')
                    for scheme in SCHEMES:
                        bootstrap_group = C.bootstrap_group_for_scheme(d, scheme, n_user_folds)
                        base_row = {'config': config_name, 'target': target, 'model': model, 'feature_set': fs}

                        res = C.general_regress(d, feats, col, model, scheme, n_user_folds,
                                                 same_person_mode=same_person_mode)
                        rrow = C.regression_row_multi(res, col, bootstrap_group)
                        reg_rows[scheme].append({**base_row, **rrow})

                        cres = C.general_classify(d, feats, model, scheme, n_user_folds)
                        crow = C.classification_row_multi(cres, 'y', 'pred', 'prob', bootstrap_group)
                        clf_rows[scheme].append({**base_row, **crow})
                        clf_auc_rows[scheme].append({**base_row, **crow})

    def write_block(writer, sheet, startcol, block_title, config_name, model, main_rows,
                     main_cols, auc_rows=None, auc_cols=None):
        """1モデル分のブロックを、sheet の startcol 列から書く(スキームごとの表を上から3つ並べる)。"""
        gap_col = startcol + len(main_cols) + 2
        startrow = 0
        pd.DataFrame({f'{block_title} / {model}': []}).to_excel(
            writer, sheet_name=sheet, startrow=startrow, startcol=startcol, index=False)
        startrow += 1
        for scheme in SCHEMES:
            rows = [r for r in main_rows[scheme] if r['config'] == config_name and r['model'] == model]
            main_df = pd.DataFrame(rows)[main_cols]
            pd.DataFrame({SCHEME_LABELS[scheme]: []}).to_excel(
                writer, sheet_name=sheet, startrow=startrow, startcol=startcol, index=False)
            main_df.to_excel(writer, sheet_name=sheet, startrow=startrow + 1, startcol=startcol, index=False)
            if auc_rows is not None:
                auc_src = [r for r in auc_rows[scheme] if r['config'] == config_name and r['model'] == model]
                auc_df = pd.DataFrame(auc_src)
                for c in auc_cols:
                    if c not in auc_df.columns:
                        auc_df[c] = pd.NA
                auc_df[auc_cols].to_excel(writer, sheet_name=sheet, startrow=startrow + 1, startcol=gap_col, index=False)
            startrow += len(main_df) + 4

    path = os.path.join(out_dir, 'evaluation_v3_cv_scheme_comparison.xlsx')
    reg_width = len(REG_MAIN_COLS) + 2
    clf_width = len(CLF_MAIN_COLS) + 2 + len(CLF_AUC_COLS) + 2
    with pd.ExcelWriter(path, engine='openpyxl') as writer:
        # 同じ評価条件(config)の RF・XGBoost は1シートにまとめ、モデルごとのブロックを右へ並べる
        for config_name in CONFIG_BUILDERS:
            sheet = CONFIG_LABELS[config_name]
            for i, model in enumerate(C.MODELS):
                write_block(writer, sheet, i * reg_width, '回帰', config_name, model, reg_rows, REG_MAIN_COLS)
                write_block(writer, f'{sheet}_分類', i * clf_width, '分類', config_name, model,
                            clf_rows, CLF_MAIN_COLS, clf_auc_rows, CLF_AUC_COLS)

    print(f'出力: {path}')


if __name__ == '__main__':
    main()
