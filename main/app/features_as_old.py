"""実験アプリのデータ(新データ)から、旧データ(legacy_features.ALL_COLUMNS)と同じ50特徴量+ラベル+識別子の
表を作る。main/first/1_generate_data.py の get_features() 相当の計算を、新データの生の視線・ストロークから
やり直したものである。

瞳孔径(l_p_*, l_p_var_*)とAOI(aoi_a, aoi_q, aoi_d)は、backend/main.py(視線に瞳孔径を追加)と
testapp/pages/question/[number].tsx(画面内の各領域の位置を 'layout' イベントとして記録)の対応後に
記録したデータであれば、このスクリプトが実際に計算する。それより前に記録したデータ(このフォルダの
data/Endo, data/hayadata を含む)には、瞳孔径の列(gaze/*.csvのleft_pupil)や 'layout' イベント
(stroke/*.jsonの中)自体が無いため、その場合はこれらの列が 0.0 になる(値が無いのではなく、
「その記録には計測されていない」という扱い)。

残り41列(視線系・筆記系)は新データから計算できるが、旧データの前処理(modifiedGaze)や
サッケード判定の閾値(1585、単位不明)は分からないため、代わりにこのモジュール独自の閾値
(SACCADE_SPEED、単位はpx/s)を使う。そのため列の「有無」は旧データと揃うが、値を旧データと
数値で比較することはできない。新旧の値を比較したい場合は legacy_features.COMPARABLE_FEATURES
(7列: v_*, t_*, eraser_ratio)を使うこと。

label(解法の状態、3クラス)は新データに対応する記録が無いため、旧データで「ラベル無し」を表す
-1 にする。identifier は旧データと同じ '{user}_{q}_{start}&{end}' の形式にする。

使い方(プロジェクトのルートから):
    .venv-ml/bin/python main/app/features_as_old.py data -o main/app/output/features_new_as_old.csv
"""
import json
import math
import os
import re
import sys
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from features import (  # noqa: E402
    MAX_GAP, MIN_FIXATION, SACCADE_SPEED, SCREEN_H, SCREEN_W, _drop_outliers, _gaze_kinematics, _runs,
    _std_mean_max, blink_valid_features, load_gaze, load_stroke, make_windows, valid_ratio, MIN_VALID_RATIO,
)
from legacy_features import ALL_COLUMNS  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))

# かつては「新データに記録が無く常に0.0」だった9列(瞳孔径・AOI)。
# backend/main.py・testapp側の対応により計算できるようになったため、今は空。
# 対応前に記録したデータでは、結果的にこれらの列は0.0になる(gaze_features_old/aoi_features が
# 記録の有無を見て自動的にそうする)。
UNAVAILABLE: List[str] = []

PUPIL_VAR_MAX_GAP = 0.032   # modifyData.py の l_p_var 計算と同じ、瞳孔拡張速度を計算する上限間隔(秒)


def gaze_features_old(gaze: pd.DataFrame, start: float, end: float) -> Dict[str, float]:
    """[start, end) 秒から、旧データ形式の視線系22列(l_var, l_p, l_p_var, l_r_diff, sac, fix,
    blink, pos_var)を作る。aoi_a/aoi_q/aoi_d は別関数(aoi_features)で計算する。

    l_var は旧データの視線速度に相当する量として、新データの視線速度(px/s)をそのまま使う。
    l_p・l_p_var は左目の瞳孔径(mm)とその変化速度(mm/s)。modifyData.py と同じく左目のみを使う。
    l_r_diff は左右の目の視線点の距離(px)。新データにしか無い、左右別の座標から計算する。
    """
    length = end - start
    w = gaze[(gaze['t'] >= start) & (gaze['t'] < end)]
    f = dict.fromkeys(
        ['l_var_ave', 'l_var_sd', 'l_var_max',
         'l_p_ave', 'l_p_sd', 'l_p_max', 'l_p_var_ave', 'l_p_var_sd', 'l_p_var_max',
         'l_r_diff_ave', 'l_r_diff_sd', 'l_r_diff_max',
         'sac_num', 'sac_ave', 'sac_sd', 'sac_max', 'fix_num', 'fix_ave', 'fix_sd', 'fix_max',
         'blink_num', 'blink_ave', 'blink_sd', 'blink_max', 'pos_var'], 0.0)

    both = w.dropna(subset=['l_x', 'l_y', 'r_x', 'r_y'])
    if len(both) >= 2:
        l_r_diff = np.hypot(both['l_x'] - both['r_x'], both['l_y'] - both['r_y'])
        f['l_r_diff_sd'], f['l_r_diff_ave'], f['l_r_diff_max'] = _std_mean_max(l_r_diff.values)
        # pos_var: 旧データと同じ定義(両目の中点の、原点からの距離の分散 / サンプル数)
        mid_x, mid_y = (both['l_x'] + both['r_x']) / 2, (both['l_y'] + both['r_y']) / 2
        f['pos_var'] = float(np.hypot(mid_x, mid_y).var() / len(both))

    l_p = w['l_p'].dropna()
    if len(l_p) >= 1:
        f['l_p_sd'], f['l_p_ave'], f['l_p_max'] = _std_mean_max(l_p.values)
    l_p_valid = w.dropna(subset=['l_p'])
    if len(l_p_valid) >= 2:
        t = l_p_valid['t'].values
        p = l_p_valid['l_p'].values
        dt = np.diff(t)
        ok = (dt > 0) & (dt < PUPIL_VAR_MAX_GAP)
        l_p_var = np.abs(np.diff(p))[ok] / dt[ok]
        if len(l_p_var):
            f['l_p_var_sd'], f['l_p_var_ave'], f['l_p_var_max'] = _std_mean_max(l_p_var)

    # まばたきは features.py と同じ定義(blink_num は回数、他は継続時間(ms))
    bv = blink_valid_features(w, length)
    f['blink_num'], f['blink_ave'] = bv['blink_count'], bv['blink_mean']
    f['blink_sd'], f['blink_max'] = bv['blink_sd'], bv['blink_max']

    k = _gaze_kinematics(w)
    if k is None:
        return f

    speed, t_speed = k['speed'], k['t_speed']
    if len(speed) == 0:
        return f
    f['l_var_sd'], f['l_var_ave'], f['l_var_max'] = _std_mean_max(speed)

    fast = speed >= SACCADE_SPEED
    sac_durations = _runs(fast, t_speed, k['dt'])
    if sac_durations:
        f['sac_num'] = len(sac_durations) / length
        f['sac_sd'], f['sac_ave'], _ = _std_mean_max(sac_durations)
        f['sac_max'] = float(np.max(sac_durations))

    fix_durations = [d for d in _runs(~fast, t_speed, k['dt']) if d >= MIN_FIXATION]
    if fix_durations:
        f['fix_num'] = float(len(fix_durations))   # 区間内の固視の回数
        f['fix_sd'], f['fix_ave'], _ = _std_mean_max(fix_durations)
        f['fix_max'] = float(np.max(fix_durations))
    return f


def load_gaze_normalized(path: str, t0_ms: float) -> pd.DataFrame:
    """視線CSVを、AOI判定用に正規化座標(0〜1、Tobiiの生の値)のまま読む。

    load_gaze()は画面解像度を1920x1080と仮定してピクセルに直すが、AOI判定は
    'layout'イベントが記録した実際のビューポートサイズに合わせて自前でピクセル化するため、
    こちらは正規化座標のまま返す。
    """
    g = load_gaze(path, t0_ms)   # 欠損の扱いとまばたき前後の削除は、他の視線特徴量と同じ
    return pd.DataFrame({'t': g['t'], 'nx': g['x'] / SCREEN_W, 'ny': g['y'] / SCREEN_H})


def load_layout_events(stroke_path: str, t0_ms: float) -> List[dict]:
    """ストロークJSONから 'layout' イベント(画面内の各領域の位置とビューポートサイズ)だけを、
    時刻順(開始時刻からの秒数)で取り出す。無ければ空リスト(このアプリの対応前に記録したデータ)。
    """
    with open(stroke_path, 'r', encoding='utf-8') as f:
        raw = json.load(f)
    events = [e for e in raw if e.get('type') == 'layout' and e.get('viewport') and e.get('regions')]
    for e in events:
        e['t'] = (e['time'] - t0_ms) / 1000
    events.sort(key=lambda e: e['t'])
    return events


def classify_aoi(x: float, y: float, regions: dict) -> str:
    """ビューポート座標(px)の1点が、'a'(解答欄) / 'q'(問題文) / 'd'(計算欄・図) / 'else' のどれかを判定する。"""
    def inside(rect: Optional[dict]) -> bool:
        if not rect:
            return False
        return rect['x'] <= x <= rect['x'] + rect['width'] and rect['y'] <= y <= rect['y'] + rect['height']

    if inside(regions.get('canvas1')):
        return 'a'
    if inside(regions.get('question')):
        return 'q'
    if inside(regions.get('calc')):   # 計算欄(下書き欄キャンバス・図を含む)
        return 'd'
    return 'else'


def aoi_features(gaze01: pd.DataFrame, layout_events: List[dict], start: float, end: float) -> Dict[str, float]:
    """[start, end) 秒の視線が、a/q/d のどの領域にあった時間の割合か('layout'イベントが無ければ全て0.0)。

    Tobiiの正規化座標(nx, ny)は物理ディスプレイ(SCREEN_W x SCREEN_H、1920x1080)基準。実験は
    Chromeのウィンドウ最大化表示(完全フルスクリーンではない)で行っており、'layout'イベントが記録した
    viewport(window.innerWidth/innerHeight)はタブ・アドレスバーなどのブラウザUIの高さの分だけ
    画面より低い(実測で958px/902px、1080pxに対して約120〜178px不足)。ブラウザUIは常に画面上端に
    あるため、その高さをオフセットとして引いてからviewport座標に直す。オフセットより上(ブラウザUIに
    かかる部分)の視線はAOI判定の対象外として数えない(分母にも入れない)。
    """
    f = {'aoi_a': 0.0, 'aoi_q': 0.0, 'aoi_d': 0.0}
    if not layout_events:
        return f
    w = gaze01[(gaze01['t'] >= start) & (gaze01['t'] < end)].dropna(subset=['nx', 'ny'])
    if len(w) == 0:
        return f

    counts = {'a': 0, 'q': 0, 'd': 0, 'else': 0}
    li = 0
    for t, nx, ny in zip(w['t'].values, w['nx'].values, w['ny'].values):
        while li + 1 < len(layout_events) and layout_events[li + 1]['t'] <= t:
            li += 1
        layout = layout_events[li]
        if t < layout['t']:
            continue   # 最初の'layout'イベントより前は、まだ領域の位置が分からないため判定しない
        vw = layout['viewport']
        offset_x, offset_y = max(0.0, SCREEN_W - vw['width']), max(0.0, SCREEN_H - vw['height'])
        phys_x, phys_y = nx * SCREEN_W, ny * SCREEN_H
        if phys_x < offset_x or phys_y < offset_y:
            continue   # ブラウザUI(タブ・アドレスバー等)にかかる視線。AOI判定の対象外
        x, y = phys_x - offset_x, phys_y - offset_y
        counts[classify_aoi(x, y, layout['regions'])] += 1

    total = sum(counts.values())   # 判定対象外にしたサンプル(layoutイベント前・ブラウザUI上)は含めない
    if total == 0:
        return f
    f['aoi_a'], f['aoi_q'], f['aoi_d'] = counts['a'] / total, counts['q'] / total, counts['d'] / total
    return f


def pen_features_old(events: pd.DataFrame, start: float, end: float) -> Dict[str, float]:
    """[start, end) 秒から、旧データ形式の筆記系17列(p, v, t, pv, a, dist_std*, pover_num, eraser_ratio,
    var_0, var_1)を作る。定義は main/first/1_generate_data.py の get_features() と同じにしている。
    """
    length = end - start
    w = events[(events['t'] >= start) & (events['t'] < end)]
    rows = w[['type', 'sx', 'sy', 't', 'pressure', 'tool', 'canvasId']].values   # 欄をまたぐので画面座標

    v, pv, vandt, jumps = [], [], [], []
    pen_down = False
    pre_coords = None
    for i in range(1, len(rows)):
        typ, x, y, t, p, _tool, _cid = rows[i]
        if typ == 'pointerdown':
            pen_down = True
            vandt.append([0, 0])
            if pre_coords is not None:
                jumps.append(math.hypot(pre_coords[0] - x, pre_coords[1] - y))
        elif pen_down:
            # pointerdown自身の行はここで計算しない(rows[i-1]が前のストローク・hoverなど
            # 無関係な行になり、v・pv・a に筆記と無関係な値が混ざるため)。
            _ptyp, px, py, pt, pp, _pt2, _pc = rows[i - 1]
            if t != pt:
                velo = math.hypot(x - px, y - py) / (t - pt)
                v.append(velo)
                pv.append(((p if p == p else 0) - (pp if pp == pp else 0)) / (t - pt))  # x!=x は NaN 判定
                vandt.append([velo, (t + pt) / 2])
        if typ == 'pointerup':
            pen_down = False
            vandt.append([0, 0])
            pre_coords = (x, y)

    a = []
    for i in range(1, len(vandt)):
        vnow, tnow = vandt[i]
        vprev, tprev = vandt[i - 1]
        if tnow != 0 and tprev != 0:
            a.append((vnow - vprev) / (tnow - tprev))

    pauses = []
    waiting_up = None
    for i in range(1, len(rows)):
        typ, _x, _y, t, _p, _tool, _cid = rows[i]
        if typ == 'pointerup':
            waiting_up = t
        elif typ == 'pointerdown' and waiting_up is not None:
            pauses.append(t - waiting_up)
            waiting_up = None

    pressures = w.loc[w['type'].isin(['pointerdown', 'pointermove', 'pointerup']), 'pressure'].dropna().values
    pen = int((w['tool'] == 'pen').sum())
    eraser = int((w['tool'] == 'eraser').sum())

    # canvasId ごとの、ペン位置の原点からの距離の分散(旧データの var_0, var_1 と同じ定義)
    pen_rows = w[w['tool'] == 'pen']
    variances = {}
    for cid, g in pen_rows.groupby(pen_rows['canvasId'].astype(str)):
        variances[cid] = float(np.var(np.hypot(g['x'], g['y'])) / length)

    f = {}
    f['p_std'], f['p_mean'], f['p_max'] = _std_mean_max(pressures)
    f['v_std'], f['v_mean'], f['v_max'] = _std_mean_max(_drop_outliers(v)) if v else (0.0, 0.0, 0.0)
    f['t_std'], f['t_mean'], f['t_max'] = _std_mean_max(pauses)
    f['pv_std'], f['pv_mean'], f['pv_max'] = _std_mean_max(_drop_outliers(pv)) if pv else (0.0, 0.0, 0.0)
    f['a_std'], f['a_mean'], f['a_max'] = _std_mean_max(_drop_outliers(a)) if a else (0.0, 0.0, 0.0)
    f['dist_std'], f['dist_std_mean'], f['dist_std_max'] = _std_mean_max(jumps)
    f['pover_num'] = int((w['type'] == 'hover').sum()) / length   # 旧: pointerover。新データは hover
    f['eraser_ratio'] = eraser / (pen + eraser) if pen + eraser else 0.0
    f['var_0'] = variances.get('0', 0.0)
    f['var_1'] = variances.get('1', 0.0)
    return f


def extract_user_as_old(user_dir: str, window: float = 30, include_practice: bool = False) -> pd.DataFrame:
    """1人分のディレクトリから、旧データと同じ列の表を作る(窓は features.py と同じ切り方)。"""
    rows = []
    for name in sorted(os.listdir(os.path.join(user_dir, 'basic')), key=lambda n: int(re.sub(r'\D', '', n) or 0)):
        m = re.fullmatch(r'Q(\d+)\.json', name)
        if not m:
            continue
        q = int(m.group(1))
        if q == 0 and not include_practice:
            continue
        stroke_path = os.path.join(user_dir, 'stroke', f'Q{q}.json')
        gaze_path = os.path.join(user_dir, 'gaze', f'Q{q}.csv')
        if not (os.path.exists(stroke_path) and os.path.exists(gaze_path)):
            continue

        with open(os.path.join(user_dir, 'basic', name), 'r', encoding='utf-8') as fh:
            basic = json.load(fh)
        if basic.get('end') is None:
            continue

        events = load_stroke(stroke_path, basic['start'])
        gaze = load_gaze(gaze_path, basic['start'])
        gaze01 = load_gaze_normalized(gaze_path, basic['start'])
        layout_events = load_layout_events(stroke_path, basic['start'])
        duration = (basic['end'] - basic['start']) / 1000
        if valid_ratio(gaze, 0.0, duration) < MIN_VALID_RATIO:
            continue   # 有効データ率が50%未満の問題は除外
        user = str(basic.get('userNumber', os.path.basename(os.path.normpath(user_dir))))

        for i, (start, end) in enumerate(make_windows(duration, window)):
            row = {}
            row.update(gaze_features_old(gaze, start, end))
            row.update(aoi_features(gaze01, layout_events, start, end))
            row.update(pen_features_old(events, start, end))
            row['label'] = -1   # 新データに解法の状態のラベルは無い(旧データの「ラベル無し」と同じ値)
            row['identifier'] = f'{user}_{q}_{round(start, 1)}&{round(end, 1)}'
            # features.py の extract_user() と窓を突き合わせるためのキー(merge_features.py が使う)
            row['user'], row['q'], row['window_index'] = user, q, i
            rows.append(row)

    extra = ['user', 'q', 'window_index']
    columns = ALL_COLUMNS + extra
    return pd.DataFrame(rows, columns=columns) if rows else pd.DataFrame(columns=columns)


def extract_all_as_old(data_dir: str, window: float = 30) -> pd.DataFrame:
    users = sorted(d for d in os.listdir(data_dir) if os.path.isdir(os.path.join(data_dir, d, 'basic')))
    frames = [extract_user_as_old(os.path.join(data_dir, u), window) for u in users]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=ALL_COLUMNS)


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('data_dir', nargs='?', default=os.path.join(ROOT, 'data'))
    parser.add_argument('-o', '--output', default=os.path.join(ROOT, 'main', 'app', 'output', 'features_new_as_old.csv'))
    parser.add_argument('--window', type=float, default=30)
    args = parser.parse_args()

    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    df = extract_all_as_old(args.data_dir, args.window)
    df.to_csv(args.output, index=False)
    pupil_aoi_cols = ['l_p_ave', 'l_p_var_ave', 'aoi_a', 'aoi_q', 'aoi_d']
    recorded = (df[pupil_aoi_cols] != 0).any(axis=1).sum() if len(df) else 0
    print(f'{len(df)}行 x {len(df.columns)}列(旧データと同じ{len(ALL_COLUMNS)}列) -> {args.output}')
    print(f'瞳孔径・AOIが記録されていた窓: {recorded}/{len(df)}'
          f'(0行なら、このデータは瞳孔径・layoutイベントの記録に対応する前に取得したもの)')


if __name__ == '__main__':
    main()
