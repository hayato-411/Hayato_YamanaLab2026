"""実験アプリのデータ(data/<被験者>/)から、64特徴量を抽出する(第2版)。

features.py(新データ専用25特徴量)・features_as_old.py(旧データ形式へ近似計算した43特徴量)が
すでに計算している値を再利用し、そこに次の4つを新しく追加したうえで、一部の特徴量を除外したもの。

追加した特徴量(9列。右目のデータ・両目の瞳孔径を使う)
    r_var_ave・r_var_sd・r_var_max       … 右目の視線の移動速度(px/秒)の平均・標準偏差・最大値
    r_p_ave・r_p_sd・r_p_max             … 右目の瞳孔径(mm)の平均・標準偏差・最大値
    r_p_var_ave・r_p_var_sd・r_p_var_max … 右目の瞳孔径が変化する速さ(mm/秒)の平均・標準偏差・最大値

あわせて、l_var_*(視線の移動速度)を左目だけの値に、l_r_diff_*(左右の瞳孔径の差)を
本来の定義(左右の瞳孔径の差の比率。modifyData.pyと同じ)に直した。どちらも以前は、
右目の瞳孔径が記録されていなかったため、別の量(両目の平均座標の速度、左右の視線点の距離)で
近似していたもの。

除外した特徴量(13列。features.py・features_as_old.py の出力からは、この64列には含めない)
    sac_num, fix_ave, fix_sd, blink_num, blink_ave, pover_num, pos_var,
    dist_jump_std, dist_jump_mean, dist_jump_max, gaze_v_mean, gaze_v_std, gaze_v_p90

ラベルは questionnaire の値で、カテゴリごとの平均(ICL/ECL/GCL/ME、TARGETS)と、設問1問ごとの点数
(item1〜item7。ME(精神的努力)は設問が1つだけでカテゴリ平均と同じ値になるため対象外、ITEM_TARGETS)
の両方を列に持つ。v3の評価スクリプト(3_evaluation_*_v3.py、共通処理は eval_v3_common.py)が使う。

1問題につき特徴量は1行(窓に分割する機能は廃止した。以前は問題の時間を5秒ごとに分割し、
窓ごとに1行作っていた)。

使い方(プロジェクトのルートから):
    .venv-ml/bin/python main/app/features_v2.py
"""
import os
import re
import sys
from typing import Dict, List

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import features as F  # noqa: E402
import features_as_old as FAO  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))

# 共通7 + 下記の新規9を除く、features.py の stroke_features()/gaze_features() から再利用する列
_FROM_STROKE_FEATURES = ['v_std', 'v_mean', 'v_max', 't_std', 't_mean', 't_max', 'eraser_ratio',
                          'stroke_rate', 'pendown_ratio', 'hover_rate', 'path_rate']
_FROM_GAZE_FEATURES = ['valid_ratio', 'sac_rate', 'fix_mean', 'fix_std',
                        'gaze_x_std', 'gaze_y_std', 'blink_count', 'blink_mean']
# features_as_old.py の gaze_features_old()/pen_features_old()/aoi_features() から再利用する列
# (l_var_*・l_r_diff_* は、この後で正しい定義に差し替える)
_FROM_GAZE_FEATURES_OLD = ['sac_ave', 'sac_sd', 'sac_max', 'fix_num', 'fix_max', 'blink_sd', 'blink_max',
                           'l_p_ave', 'l_p_sd', 'l_p_max', 'l_p_var_ave', 'l_p_var_sd', 'l_p_var_max']
_FROM_PEN_FEATURES_OLD = ['p_std', 'p_mean', 'p_max', 'pv_std', 'pv_mean', 'pv_max',
                          'a_std', 'a_mean', 'a_max', 'dist_std', 'dist_std_mean', 'dist_std_max',
                          'var_0', 'var_1']
_FROM_AOI = ['aoi_a', 'aoi_q', 'aoi_d']

# このモジュールで新しく追加・再定義する列
_NEW_RIGHT_EYE = ['r_var_ave', 'r_var_sd', 'r_var_max',
                  'r_p_ave', 'r_p_sd', 'r_p_max',
                  'r_p_var_ave', 'r_p_var_sd', 'r_p_var_max']
_FIXED = ['l_var_ave', 'l_var_sd', 'l_var_max', 'l_r_diff_ave', 'l_r_diff_sd', 'l_r_diff_max']

FEATURES: List[str] = (
    _FROM_STROKE_FEATURES + _FROM_GAZE_FEATURES + _FROM_GAZE_FEATURES_OLD + _FROM_PEN_FEATURES_OLD
    + _FROM_AOI + _FIXED + _NEW_RIGHT_EYE
)
assert len(FEATURES) == 64, len(FEATURES)

TARGETS = ['ICL', 'ECL', 'GCL', 'ME']   # カテゴリ(問題内容の難しさ/問題文の設計の分かりにくさ/問題を理解しようとする取り組み/精神的努力)ごとの平均点
CATEGORY_LABEL = {'ICL': '問題内容の難しさ', 'ECL': '問題文の設計の分かりにくさ',
                   'GCL': '問題を理解しようとする取り組み', 'ME': '精神的努力'}
# 設問(itemNumber)ごとのカテゴリ。testapp/util/cognitiveLoad.ts の surveyItems と同じ順番・対応。
ITEM_CATEGORY: Dict[int, str] = {1: 'ICL', 2: 'ICL', 3: 'ECL', 4: 'ECL', 5: 'ECL', 6: 'GCL', 7: 'GCL', 8: 'ME'}
# 設問1問ごとの点数をラベルにする場合の列名。ME(精神的努力)は設問が1つしか無く、
# カテゴリごとの平均点(TARGETSのME)と同じ値になるため、ここでは対象外にする。
ITEM_TARGETS: List[str] = [f'item{n}' for n, c in ITEM_CATEGORY.items() if c != 'ME']
ALL_TARGETS: List[str] = TARGETS + ITEM_TARGETS


def target_label(target: str) -> str:
    """target列名(カテゴリ名 or item{n})を表示用の文字列にする。"""
    if target in TARGETS:
        return f'{target}({CATEGORY_LABEL[target]})'
    n = int(target[len('item'):])
    return f'設問{n}({ITEM_CATEGORY[n]})'


def _eye_var(w: pd.DataFrame, x_col: str, y_col: str) -> Dict[str, float]:
    """片目だけの視線移動速度(px/秒)の std・mean・max。"""
    k = F._gaze_kinematics(w, x_col, y_col)
    if k is None or len(k['speed']) == 0:
        return {'sd': 0.0, 'ave': 0.0, 'max': 0.0}
    sd, ave, mx = F._std_mean_max(k['speed'])
    return {'sd': sd, 'ave': ave, 'max': mx}


def _pupil(w: pd.DataFrame, col: str) -> Dict[str, float]:
    """片目の瞳孔径(mm)の std・mean・max と、その変化速度(mm/秒)の std・mean・max。"""
    out = {'ave': 0.0, 'sd': 0.0, 'max': 0.0, 'var_ave': 0.0, 'var_sd': 0.0, 'var_max': 0.0}
    p = w[col].dropna()
    if len(p) >= 1:
        sd, ave, mx = F._std_mean_max(p.values)
        out['sd'], out['ave'], out['max'] = sd, ave, mx
    valid = w.dropna(subset=[col])
    if len(valid) >= 2:
        t, p = valid['t'].values, valid[col].values
        dt = np.diff(t)
        ok = (dt > 0) & (dt < FAO.PUPIL_VAR_MAX_GAP)
        var = np.abs(np.diff(p))[ok] / dt[ok]
        if len(var):
            sd, ave, mx = F._std_mean_max(var)
            out['var_sd'], out['var_ave'], out['var_max'] = sd, ave, mx
    return out


def gaze_features_v2(gaze: pd.DataFrame, start: float, end: float) -> Dict[str, float]:
    """[start, end) 秒の視線系の特徴量(再利用する13列 + 左目速度3 + 右目速度3 +
    右目瞳孔径3 + 右目瞳孔変化速度3 + 左右瞳孔径差3 = 28列)。"""
    w = gaze[(gaze['t'] >= start) & (gaze['t'] < end)]

    old = FAO.gaze_features_old(gaze, start, end)
    f = {k: old[k] for k in _FROM_GAZE_FEATURES_OLD}

    l_var = _eye_var(w, 'l_x', 'l_y')
    f['l_var_ave'], f['l_var_sd'], f['l_var_max'] = l_var['ave'], l_var['sd'], l_var['max']
    r_var = _eye_var(w, 'r_x', 'r_y')
    f['r_var_ave'], f['r_var_sd'], f['r_var_max'] = r_var['ave'], r_var['sd'], r_var['max']

    r_pupil = _pupil(w, 'r_p')
    f['r_p_ave'], f['r_p_sd'], f['r_p_max'] = r_pupil['ave'], r_pupil['sd'], r_pupil['max']
    f['r_p_var_ave'], f['r_p_var_sd'], f['r_p_var_max'] = r_pupil['var_ave'], r_pupil['var_sd'], r_pupil['var_max']

    # l_r_diff: 左右の瞳孔径の差 / 小さいほうの瞳孔径(modifyData.pyと同じ定義)
    both_p = w.dropna(subset=['l_p', 'r_p'])
    if len(both_p) >= 1:
        diff = (both_p['l_p'] - both_p['r_p']).abs() / both_p[['l_p', 'r_p']].min(axis=1)
        sd, ave, mx = F._std_mean_max(diff.values)
        f['l_r_diff_sd'], f['l_r_diff_ave'], f['l_r_diff_max'] = sd, ave, mx
    else:
        f['l_r_diff_ave'] = f['l_r_diff_sd'] = f['l_r_diff_max'] = 0.0
    return f


def extract_user_v2(user_dir: str) -> pd.DataFrame:
    """1人分のディレクトリから、64特徴量+アンケートの表を作る(1問題につき1行)。"""
    rows = []
    for name in sorted(os.listdir(os.path.join(user_dir, 'basic')), key=lambda n: int(re.sub(r'\D', '', n) or 0)):
        m = re.fullmatch(r'Q(\d+)\.json', name)
        if not m:
            continue
        q = int(m.group(1))
        paths = {k: os.path.join(user_dir, k, f'Q{q}.{ext}')
                 for k, ext in [('stroke', 'json'), ('gaze', 'csv'), ('questionnaire', 'json')]}
        if not all(os.path.exists(p) for p in paths.values()):
            continue   # 練習問題(Q0)などアンケートが無い問題は使わない

        import json
        with open(os.path.join(user_dir, 'basic', name), 'r', encoding='utf-8') as fh:
            basic = json.load(fh)
        if basic.get('end') is None:
            continue

        events = F.load_stroke(paths['stroke'], basic['start'])
        gaze = F.load_gaze(paths['gaze'], basic['start'])
        gaze01 = FAO.load_gaze_normalized(paths['gaze'], basic['start'])
        layout_events = FAO.load_layout_events(paths['stroke'], basic['start'])
        scores = F.questionnaire_scores(paths['questionnaire'])
        item_scores = F.questionnaire_item_scores(paths['questionnaire'])
        duration = (basic['end'] - basic['start']) / 1000
        user = str(basic.get('userNumber', os.path.basename(os.path.normpath(user_dir))))

        start, end = 0.0, duration
        if F.valid_ratio(gaze, start, end) < F.MIN_VALID_RATIO:
            continue   # 有効データ率が50%未満の問題は除外
        stroke_f = F.stroke_features(events, start, end)
        gaze_f = F.gaze_features(gaze, start, end)
        pen_old = FAO.pen_features_old(events, start, end)
        aoi = FAO.aoi_features(gaze01, layout_events, start, end)
        v2 = gaze_features_v2(gaze, start, end)

        row = {'user': user, 'q': q, 'group': f'{user}_Q{q}'}
        row.update({k: stroke_f[k] for k in _FROM_STROKE_FEATURES})
        row.update({k: gaze_f[k] for k in _FROM_GAZE_FEATURES})
        row.update({k: pen_old[k] for k in _FROM_PEN_FEATURES_OLD})
        row.update({k: aoi[k] for k in _FROM_AOI})
        row.update(v2)
        row.update(scores)
        row.update(item_scores)
        rows.append(row)
    return pd.DataFrame(rows)


def extract_all_v2(data_dir: str) -> pd.DataFrame:
    users = sorted(d for d in os.listdir(data_dir) if os.path.isdir(os.path.join(data_dir, d, 'basic')))
    frames = [extract_user_v2(os.path.join(data_dir, u)) for u in users]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=['user', 'q', 'group'] + FEATURES)


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--data-dir', default=os.path.join(ROOT, 'data'))
    parser.add_argument('-o', '--output', default=os.path.join(ROOT, 'main', 'app', 'output', 'features_v2.csv'))
    args = parser.parse_args()

    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    df = extract_all_v2(args.data_dir)
    df.to_csv(args.output, index=False)

    print(f'{df["user"].nunique()}人, {df["group"].nunique()}問題, {len(FEATURES)}特徴量 -> {args.output}')
    if len(df):
        # r_var_*(右目の視線速度)は座標データなので昔から記録されている。
        # r_p_*・l_r_diff_*(瞳孔径が必要)は、backend/main.pyの対応後に記録したデータでないと0のままになる。
        n_pupil = (df[['r_p_ave', 'l_r_diff_ave']] != 0).any(axis=1).sum()
        print(f'右目の瞳孔径(r_p_*)・左右瞳孔径差(l_r_diff_*)が実際に記録されていた問題: {n_pupil}/{len(df)}'
              f'(0ならbackend/main.pyの瞳孔径対応より前に記録したデータ。r_var_*は座標データなので常に計算できる)')


if __name__ == '__main__':
    main()
