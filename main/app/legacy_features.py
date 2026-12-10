"""旧データ形式(main/{first,third}/1_generate_data.py が作る特徴量)を読み込む。

旧データの生データ(視線CSV・ストロークJSON)はこのフォルダに無く、あるのは
1_generate_data.py が事前に作った特徴量JSONだけである。
    modified_data/first_annotation_features.json  ラベル=本人アンケートによる解法の状態
    modified_data/third_annotation_features.json  ラベル=第三者アノテーションによる解法の状態

ラベルは3クラス(0=明確な解法に基づく解答, 1=積極的な解法の探索, 2=非積極的な解法の探索)で、
features.py が扱う認知負荷(ICL/ECL/GCL)とは種類が違う。そのため、この2つの学習・評価は分けて行う。

旧データの列のうち、実験アプリの新データ(features.py)と同じ定義で比較できるのは
COMPARABLE_FEATURES の7個だけである(理由は main/app/README.md を参照)。
それ以外の視線・筆圧の列は、旧スクリプトの前処理(modifiedGaze)やWacom筆圧に依存しており、
その前処理コードがこのフォルダに無いため再現できない。
"""
import os
from typing import List

import pandas as pd

# modified_data/*_annotation_features.json の列。main/first/2_evaluation.py の data_columns と同じ順序。
ALL_COLUMNS = [
    'l_var_ave', 'l_var_sd', 'l_var_max',
    'l_p_ave', 'l_p_sd', 'l_p_max',
    'l_p_var_ave', 'l_p_var_sd', 'l_p_var_max',
    'l_r_diff_ave', 'l_r_diff_sd', 'l_r_diff_max',
    'sac_num', 'sac_ave', 'sac_sd', 'sac_max',
    'fix_num', 'fix_ave', 'fix_sd', 'fix_max',
    'blink_num', 'blink_ave', 'blink_sd', 'blink_max',
    'aoi_a', 'aoi_q', 'aoi_d',
    'p_std', 'p_mean', 'p_max',
    'v_std', 'v_mean', 'v_max',
    't_std', 't_mean', 't_max',
    'pv_std', 'pv_mean', 'pv_max',
    'a_std', 'a_mean', 'a_max',
    'dist_std', 'dist_std_mean', 'dist_std_max',
    'pover_num', 'pos_var', 'eraser_ratio',
    'var_0', 'var_1',
    'label', 'identifier',
]

# 新データ(features.py の STROKE_FEATURES)と同じ定義で比較できる列。
# a_* と dist_std_mean/dist_std_max は名前どおりの値ではなく(下記参照)、pover_num・var_0/1・視線系の列は
# 新データの取得方法(hoverの頻度やキャンバス構成)が違うため比較できない。
COMPARABLE_FEATURES: List[str] = [
    'v_std', 'v_mean', 'v_max',
    't_std', 't_mean', 't_max',
    'eraser_ratio',
]

STATE_NAMES = {0: '明確な解法に基づく解答', 1: '積極的な解法の探索', 2: '非積極的な解法の探索'}


def load(labels: str, root: str) -> pd.DataFrame:
    """modified_data/{labels}_annotation_features.json を読み、ラベル無し(-1)を除いて返す。

    identifier は '{userNumber}_{qNumber}_{start}&{end}' の形式なので、そこから user を取り出す。
    """
    path = os.path.join(root, 'modified_data', f'{labels}_annotation_features.json')
    df = pd.read_json(path)
    df.columns = ALL_COLUMNS
    df = df[df['label'] != -1].copy()
    df['label'] = df['label'].astype(int)
    df['user'] = df['identifier'].str.split('_').str[0]
    return df.reset_index(drop=True)
