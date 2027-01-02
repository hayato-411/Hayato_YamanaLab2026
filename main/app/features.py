"""実験アプリ(testapp + backend)のデータから、窓ごとの特徴量と認知負荷ラベルを作る。

入力は data/<被験者>/ の下に置いた次のファイル。Q0 は練習問題でアンケートが無いので使わない。
    basic/Q{n}.json          開始・終了時刻(ms)
    gaze/Q{n}.csv            timestamp,left_x,left_y,right_x,right_y,left_pupil,left_pupil_valid,
                             right_pupil,right_pupil_valid(座標は0〜1に正規化。瞳孔径はmm、
                             backend/main.pyの対応前に記録したデータには列自体が無い)
    stroke/Q{n}.json         ペンのイベント(pointerdown/move/up, hover, ...)と、画面内の各領域の
                             位置を表す'layout'イベント(testapp側の対応前の記録には無い)
    questionnaire/Q{n}.json  認知負荷アンケート。項目は ICL/ECL/GCL に分かれ、1〜9点

旧データ(main/{first,third}/1_generate_data.py)は瞳孔径・AOI・筆圧を含む。実験アプリのデータも
瞳孔径・AOI・筆圧(0〜1の連続値。実際のペン圧力を反映しており、2026年12月に全被験者のデータで
値が十分にばらついていることを確認済み)を記録でき、features_as_old.pyがこれらを計算する。ただし
旧データの前処理(modifiedGaze)やサッケード判定の閾値(legacy_features.py参照)が分からず新旧の
値をそのまま比較できないため、この25特徴量は、実験アプリのデータから作れる視線とストロークの
指標として新しく定義し直している(瞳孔径・AOI・筆圧を使う特徴量はfeatures_as_old.py側にある)。

ラベルは問題ごとに1つ(カテゴリごとの平均点)で、窓はその問題のラベルを引き継ぐ。
"""
import json
import math
import os
import re
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

# 視線座標(0〜1)を画面上のピクセルに直す。Tobiiの表示領域を 1920x1080 と仮定する。
SCREEN_W, SCREEN_H = 1920, 1080
# まばたき・固視・サッケードの条件は、宮﨑ら「眼球運動を用いた解答戦略有無の判定」(DEIM 2023)に合わせる。
# サッケードとみなす視線速度は 30°/s 以上(I-VT)。px/s への換算には、画面幅 1920px が視角約53°に
# 当たると仮定する(実験の画面サイズと視距離を実測した場合は SCREEN_WIDTH_DEG を直す)。
SCREEN_WIDTH_DEG = 53.0
SACCADE_DEG_PER_SEC = 30.0
SACCADE_SPEED = SACCADE_DEG_PER_SEC * SCREEN_W / SCREEN_WIDTH_DEG   # 約1087 px/s
# 有効サンプルの間隔が32ms未満なら欠損なし(連続)とみなす。32〜75msと425ms以上は理由不明の欠損。
MAX_GAP = 0.032
BLINK_RANGE = (0.075, 0.425)   # 有効サンプルの間隔がこの範囲(下限以上・上限未満)ならまばたき(秒)
SAMPLING_HZ = 60             # アイトラッカーのサンプリング周波数(有効データ率の分母に使う)
BLINK_TRIM = 0.05            # まばたきの前後、この時間以内のサンプルは削除する(秒)
MIN_VALID_RATIO = 0.5        # 有効データ率がこれ未満の問題(セクション)は除外する
MIN_FIXATION = 0.2          # これ未満の停留は数えない(秒)

STROKE_FEATURES = [
    'v_std', 'v_mean', 'v_max',             # ペン速度(px/s)
    't_std', 't_mean', 't_max',             # ペンを離してから次に置くまでの時間(s)
    'dist_std', 'dist_mean', 'dist_max',    # 離した位置から次に置いた位置までの距離(px)
    'eraser_ratio',                         # 消しゴム操作の割合
    'stroke_rate',                          # 1秒あたりのストローク数
    'pendown_ratio',                        # ペンを置いている時間の割合
    'hover_rate',                           # 1秒あたりのホバーイベント数
    'path_rate',                            # 1秒あたりに描いた線の長さ(px/s)
]
GAZE_FEATURES = [
    'valid_ratio',                          # 有効データ率: 有効サンプル数 / (区間の秒数×60Hz)
    'gaze_v_mean', 'gaze_v_std', 'gaze_v_p90',  # 視線速度(px/s)
    'sac_rate',                             # 1秒あたりのサッケード数
    'fix_mean', 'fix_std',                  # 停留時間(s)
    'gaze_x_std', 'gaze_y_std',             # 視線位置のばらつき(px)
    'blink_count', 'blink_mean',            # 区間内のまばたき回数、まばたきの継続時間の平均(ms)
]
FEATURES = STROKE_FEATURES + GAZE_FEATURES
TARGETS = ['ICL', 'ECL', 'GCL']

POINTER_TYPES = ('pointerdown', 'pointermove', 'pointerup')


def _drop_outliers(values: List[float]) -> np.ndarray:
    """四分位範囲(IQR)の1.5倍を超える外れ値を除く。"""
    values = np.asarray(values, dtype=float)
    q1, q3 = np.percentile(values, [25, 75])
    iqr = q3 - q1
    return values[(q1 - iqr * 1.5 <= values) & (values <= q3 + iqr * 1.5)]


def _std_mean_max(values) -> List[float]:
    if len(values) == 0:
        return [0.0, 0.0, 0.0]
    return [float(np.std(values)), float(np.mean(values)), float(np.max(values))]


def load_stroke(path: str, t0_ms: float) -> pd.DataFrame:
    """ストロークJSONを読み、開始時刻からの秒数 t と、画面(ビューポート)座標 sx・sy を付ける。

    x・y はキャンバス(計算欄・解答欄)ごとの座標なので、欄をまたぐ距離や速度には sx・sy を使う。
    ペンを離したときに pointerup ではなく pointercancel が届くことが多いため、どちらもペンを離した
    イベント(pointerup)として扱う。

    pressure・canvasId も残す(旧データ形式の再現(legacy_features_as_old.py)で使う。
    通常のストローク特徴量(stroke_features)は type, x, y, t, tool しか使わない)。
    """
    with open(path, 'r', encoding='utf-8') as f:
        raw = json.load(f)
    df = pd.DataFrame(raw)
    df.loc[df['type'] == 'pointercancel', 'type'] = 'pointerup'
    df = df[df['type'].isin(POINTER_TYPES + ('hover',))].copy()
    df['t'] = (df['time'] - t0_ms) / 1000
    if 'tool' not in df:
        df['tool'] = None
    if 'pressure' not in df:
        df['pressure'] = np.nan
    if 'canvasId' not in df:
        df['canvasId'] = None
    df = df.sort_values('t', kind='stable').reset_index(drop=True)
    return _add_screen_coords(df, raw)


def _add_screen_coords(df: pd.DataFrame, raw: list) -> pd.DataFrame:
    """キャンバス内の座標に、キャンバスの画面上の位置を足して sx・sy を作る。

    位置は pointerdown に付く canvasRect を使う(次の pointerdown まで同じ値。最初の pointerdown より
    前の hover には最初の値)。pointerdown が一度も無いキャンバスは 'layout' イベントの領域を使う。
    """
    for axis in ('x', 'y'):
        origin = pd.Series(np.nan, index=df.index)
        if 'canvasRect' in df:
            origin = df['canvasRect'].map(lambda r: r[axis] if isinstance(r, dict) else np.nan).astype(float)
        origin = origin.groupby(df['canvasId']).transform(lambda s: s.ffill().bfill())
        for cid in df.loc[origin.isna(), 'canvasId'].unique():
            rects = [e['regions'].get(f'canvas{cid}') for e in raw if e.get('type') == 'layout' and e.get('regions')]
            rects = [r for r in rects if r]   # 描画前で大きさが1x1でも、位置は正しい
            if not rects:
                raise ValueError(f'キャンバス{cid}の画面上の位置が記録されていません')
            origin[(df['canvasId'] == cid) & origin.isna()] = rects[-1][axis]
        df['s' + axis] = df[axis] + origin
    return df


def load_gaze(path: str, t0_ms: float) -> pd.DataFrame:
    """視線CSVを読み、欠損の扱いとまばたき前後の削除をしたうえで(remove_missing)、
    開始時刻からの秒数 t、左右それぞれのピクセル座標(l_x,l_y,r_x,r_y)、
    両目の平均座標(x, y)、左右それぞれの瞳孔径(l_p・r_p、有効なサンプルのみ。単位はミリメートル)
    を持つ表にする。

    欠損した行・削除した行は、値をNaNにして残す。列 acquired は、4値がそろって取得できた行。瞳孔径の列(left_pupil・
    right_pupil と、それぞれの *_valid)が無いCSV(backend/main.pyの対応前に記録した古いデータ)は
    l_p・r_p を全行NaNにする。
    """
    df = pd.read_csv(path)
    out = pd.DataFrame({'t': df['timestamp'] - t0_ms / 1000})
    out['l_x'], out['l_y'] = df['left_x'] * SCREEN_W, df['left_y'] * SCREEN_H
    out['r_x'], out['r_y'] = df['right_x'] * SCREEN_W, df['right_y'] * SCREEN_H
    out['x'] = df[['left_x', 'right_x']].mean(axis=1, skipna=True) * SCREEN_W
    out['y'] = df[['left_y', 'right_y']].mean(axis=1, skipna=True) * SCREEN_H
    for eye, col in [('l_p', 'left_pupil'), ('r_p', 'right_pupil')]:
        if col in df.columns and f'{col}_valid' in df.columns:
            out[eye] = df[col].where(df[f'{col}_valid'] == 1)
        else:
            out[eye] = np.nan
    return remove_missing(out.sort_values('t').reset_index(drop=True))


def remove_missing(g: pd.DataFrame) -> pd.DataFrame:
    """欠損の扱い(宮﨑ら DEIM 2023)。g は時刻順の視線サンプル。
    ・左右の注視点と左右の瞳孔径のうち1つでも欠けた行は、すべて欠損にする
    ・まばたき(有効サンプルの間隔が75ms以上425ms未満)の直前・直後50ms以内のサンプルも削除する
    acquired は削除前に4値がそろっていた行(まばたきの判定と有効データ率に使う)。
    """
    cols = ['l_x', 'l_y', 'r_x', 'r_y', 'l_p', 'r_p']
    acquired = g[cols].notna().all(axis=1).values
    t = g['t'].values
    ta = t[acquired]
    keep = acquired.copy()
    gaps = np.diff(ta)
    for i in np.flatnonzero((gaps >= BLINK_RANGE[0]) & (gaps < BLINK_RANGE[1])):
        keep &= ~((t >= ta[i] - BLINK_TRIM) & (t <= ta[i]))
        keep &= ~((t >= ta[i + 1]) & (t <= ta[i + 1] + BLINK_TRIM))
    g = g.copy()
    g.loc[~keep, cols + ['x', 'y']] = np.nan
    g['acquired'] = acquired
    return g


def valid_ratio(gaze: pd.DataFrame, start: float, end: float) -> float:
    """有効データ率(サンプル充足率): 4値がそろったサンプル数 / (区間の秒数×60Hz)。"""
    w = gaze[(gaze['t'] >= start) & (gaze['t'] < end)]
    return float(w['acquired'].sum() / ((end - start) * SAMPLING_HZ))


def stroke_features(events: pd.DataFrame, start: float, end: float) -> Dict[str, float]:
    """[start, end) 秒のストローク特徴量。ストロークが無い窓は0で埋める(何も描かない時間も情報になる)。"""
    length = end - start
    w = events[(events['t'] >= start) & (events['t'] < end)]
    rows = w[['type', 'sx', 'sy', 't']].values

    v: List[float] = []
    pauses: List[float] = []
    jumps: List[float] = []
    strokes = 0
    pen_down_time = 0.0
    path = 0.0
    down_t = None
    last_up = None   # (t, x, y)

    for i, (typ, x, y, t) in enumerate(rows):
        if typ == 'pointerdown':
            strokes += 1
            down_t = t
            if last_up is not None:
                pauses.append(t - last_up[0])
                jumps.append(math.hypot(x - last_up[1], y - last_up[2]))
        elif typ == 'pointermove' and down_t is not None and i > 0:
            _, px, py, pt = rows[i - 1]
            step = math.hypot(x - px, y - py)
            path += step
            if t != pt:
                v.append(step / (t - pt))
        elif typ == 'pointerup':
            if down_t is not None:
                pen_down_time += t - down_t
            down_t = None
            last_up = (t, x, y)

    tools = w['tool']
    pen, eraser = int((tools == 'pen').sum()), int((tools == 'eraser').sum())

    f = dict.fromkeys(STROKE_FEATURES, 0.0)
    if v:
        f.update(zip(['v_std', 'v_mean', 'v_max'], _std_mean_max(_drop_outliers(v))))
    f.update(zip(['t_std', 't_mean', 't_max'], _std_mean_max(pauses)))
    f.update(zip(['dist_std', 'dist_mean', 'dist_max'], _std_mean_max(jumps)))
    f['eraser_ratio'] = eraser / (pen + eraser) if pen + eraser else 0.0
    f['stroke_rate'] = strokes / length
    f['pendown_ratio'] = min(pen_down_time / length, 1.0)
    f['hover_rate'] = int((w['type'] == 'hover').sum()) / length
    f['path_rate'] = path / length
    return f


def _runs(flags: np.ndarray, times: np.ndarray, dt: float) -> List[float]:
    """flags が True の連続区間の長さ(秒)。times が MAX_GAP を超えて飛んだら区間を切る。"""
    durations, run_start, prev = [], None, None
    for flag, t in zip(flags, times):
        if prev is not None and t - prev >= MAX_GAP and run_start is not None:
            durations.append(prev - run_start + dt)
            run_start = None
        if flag and run_start is None:
            run_start = t
        elif not flag and run_start is not None:
            durations.append(prev - run_start + dt)
            run_start = None
        prev = t
    if run_start is not None:
        durations.append(prev - run_start + dt)
    return durations


def blink_valid_features(w: pd.DataFrame, length: float) -> Dict[str, float]:
    """まばたきと有効データ率(宮﨑ら DEIM 2023 の定義)。w は区間内の視線サンプル、length は区間の秒数。

    ・左右の注視点と左右の瞳孔径の4つのうち1つでも欠損した時刻は、全体を欠損とする(3.3.1節)
    ・欠損を除いた隣り合うサンプルの時間間隔が75ms以上425ms未満なら、まばたき1回(継続時間=その間隔)
      (32〜75msと425ms以上は理由不明の欠損で、まばたきに数えない)
    ・回数は区間内の合計、継続時間の平均・標準偏差(1/n)・最大はミリ秒
    ・有効データ率は、有効サンプル数 / 本来得られるサンプル数(区間の秒数×60Hz)(5.1節)
    論文の区間(セクション)は解答状態ごとだが、このプロジェクトでは状態ラベルが無いので問題1問を区間とする。
    """
    ok = w['acquired'].values.astype(bool)
    gaps = np.diff(w['t'].values[ok])
    blinks = gaps[(gaps >= BLINK_RANGE[0]) & (gaps < BLINK_RANGE[1])] * 1000
    sd, ave, mx = _std_mean_max(blinks)
    return {'valid_ratio': float(ok.sum() / (length * SAMPLING_HZ)), 'blink_count': float(len(blinks)),
            'blink_mean': ave, 'blink_sd': sd, 'blink_max': mx}


def _gaze_kinematics(w: pd.DataFrame, x_col: str = 'x', y_col: str = 'y') -> Optional[dict]:
    """視線の窓から、有効サンプルの時刻・座標・速度を取り出す。

    gaze_features と features_as_old.py の両方が、同じ定義で使う共通処理。
    x_col・y_col を指定すると、両目の平均(既定)ではなく片目(l_x/l_y・r_x/r_y)だけで計算できる
    (features_v2.py が右目単独の速度を計算するのに使う)。
    3サンプル未満、または有効サンプルが3未満なら None。
    """
    if len(w) < 3:
        return None
    dt = float(np.median(np.diff(w['t'].values)))
    valid = w[x_col].notna().values
    g = w[valid]
    if len(g) < 3:
        return {'g': g, 'speed': np.array([]), 't_speed': np.array([])}

    t, x, y = g['t'].values, g[x_col].values, g[y_col].values
    gap = np.diff(t)
    ok = (gap > 0) & (gap < MAX_GAP)
    speed = np.hypot(np.diff(x), np.diff(y))[ok] / gap[ok]
    t_speed = t[1:][ok]
    return {'g': g, 'dt': dt, 'speed': speed, 't_speed': t_speed}


def gaze_features(gaze: pd.DataFrame, start: float, end: float) -> Dict[str, float]:
    """[start, end) 秒の視線特徴量。"""
    length = end - start
    w = gaze[(gaze['t'] >= start) & (gaze['t'] < end)]
    f = dict.fromkeys(GAZE_FEATURES, 0.0)
    bv = blink_valid_features(w, length)
    f.update({k: bv[k] for k in ('valid_ratio', 'blink_count', 'blink_mean')})
    k = _gaze_kinematics(w)
    if k is None:
        return f
    speed, t_speed, g = k['speed'], k['t_speed'], k['g']
    if len(speed) == 0:
        return f
    f['gaze_v_mean'], f['gaze_v_std'] = float(speed.mean()), float(speed.std())
    f['gaze_v_p90'] = float(np.percentile(speed, 90))
    f['gaze_x_std'], f['gaze_y_std'] = float(g['x'].std()), float(g['y'].std())

    fast = speed >= SACCADE_SPEED
    f['sac_rate'] = len(_runs(fast, t_speed, k['dt'])) / length
    fixations = [d for d in _runs(~fast, t_speed, k['dt']) if d >= MIN_FIXATION]
    f['fix_mean'] = float(np.mean(fixations)) if fixations else 0.0
    f['fix_std'] = float(np.std(fixations)) if fixations else 0.0
    return f


def make_windows(duration: float, length: float) -> List[List[float]]:
    """0〜duration を length 秒ごとに区切る。最後の端数が length の半分未満なら、直前の窓に含める。"""
    windows = [[s, min(s + length, duration)] for s in np.arange(0, duration, length)]
    if len(windows) > 1 and windows[-1][1] - windows[-1][0] < length / 2:
        windows[-2][1] = windows[-1][1]
        windows.pop()
    return windows


def questionnaire_scores(path: str) -> Dict[str, float]:
    """認知負荷アンケートのカテゴリ(ICL/ECL/GCL)ごとの平均点。"""
    with open(path, 'r', encoding='utf-8') as f:
        df = pd.DataFrame(json.load(f))
    return {c: float(s.mean()) for c, s in df.groupby('category')['score']}


def questionnaire_item_scores(path: str) -> Dict[str, float]:
    """認知負荷アンケートの設問(itemNumber)ごとの点数(1〜7点)。列名は item{itemNumber}。"""
    with open(path, 'r', encoding='utf-8') as f:
        items = json.load(f)
    return {f'item{item["itemNumber"]}': float(item['score']) for item in items}


def extract_user(user_dir: str, window: float = 30) -> pd.DataFrame:
    """1人分のディレクトリから、窓ごとの特徴量とラベル(問題ごとのICL/ECL/GCL平均点)の表を作る。"""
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

        with open(os.path.join(user_dir, 'basic', name), 'r', encoding='utf-8') as f:
            basic = json.load(f)
        if basic.get('end') is None:
            continue

        events = load_stroke(paths['stroke'], basic['start'])
        gaze = load_gaze(paths['gaze'], basic['start'])
        scores = questionnaire_scores(paths['questionnaire'])
        duration = (basic['end'] - basic['start']) / 1000
        if valid_ratio(gaze, 0.0, duration) < MIN_VALID_RATIO:
            continue   # 有効データ率が50%未満の問題は除外
        user = str(basic.get('userNumber', os.path.basename(os.path.normpath(user_dir))))

        for i, (start, end) in enumerate(make_windows(duration, window)):
            rows.append({
                'user': user, 'q': q, 'group': f'{user}_Q{q}', 'window_index': i,
                'start': round(start, 1), 'end': round(end, 1),
                **stroke_features(events, start, end),
                **gaze_features(gaze, start, end),
                **scores,
            })
    return pd.DataFrame(rows)


def extract_all(data_dir: str, window: float = 30) -> pd.DataFrame:
    """data_dir の下の被験者ディレクトリすべてから特徴量表を作る。"""
    users = sorted(d for d in os.listdir(data_dir) if os.path.isdir(os.path.join(data_dir, d, 'basic')))
    return pd.concat([extract_user(os.path.join(data_dir, u), window) for u in users], ignore_index=True)
