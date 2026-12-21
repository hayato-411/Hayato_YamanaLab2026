"""手書き(ストローク)の追加特徴量6個。既存の64特徴量(features_v2.py)に足して、70特徴量にする。

定義(評価の前に固定した。しきい値はデータから最適化していない):
  ストローク = pointerdown から pointerup(または pointercancel)まで。
  停止       = あるストロークが終わってから、次のストロークが始まるまで。
               最初のストロークの前と、最後のストロークの後は含めない(4分間の固定による待ち時間を避ける)。
  座標       = 画面座標(sx, sy)。キャンバスの位置を足したもの(features.load_stroke と同じ)。
  計算欄 / 解答欄 = canvasId '0' / '1'。

  hw_out_of_range_ratio   停止中にペンが検出範囲外だった時間の割合。
                          hoverleave から、次の hover または次の pointerdown までの時間(0.2秒未満の離脱は
                          ちらつきとして除く)の合計 ÷ 停止時間の合計。
  hw_pause_hover_speed    停止中のペン先の移動速度(px/秒)。停止中に連続する hover 点のうち、同じキャンバスで
                          間隔が0.2秒以下の組の距離の合計 ÷ 時間の合計。
  hw_long_pause_ratio     5秒以上の停止の合計 ÷ (最初のストローク開始から最後のストローク終了まで)。
  hw_burst_mean_len       連続筆記区間の平均の長さ(秒)。停止が2秒以下のストロークを同じ区間にまとめる。
  hw_first_answer_time    解答欄(canvasId '1')でペンの最初のストロークを始めた時刻(秒)。書かなければ解答時間。
  hw_return_rate          前に書いた場所へ戻った回数(回/分)。ペンのストロークの開始点が、30秒以上前に
                          同じキャンバスへ書いた点から30px以内にある場合を「戻り書き」とし、連続する
                          戻り書きは1回と数える。消した線も「書いた場所」に残す。
"""
import json
import os
import re
import sys
from typing import Dict, List

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import features as F  # noqa: E402

HW_FEATURES: List[str] = [
    'hw_out_of_range_ratio', 'hw_pause_hover_speed', 'hw_long_pause_ratio',
    'hw_burst_mean_len', 'hw_first_answer_time', 'hw_return_rate',
]

MIN_LEAVE = 0.2        # これ未満の hoverleave は、ちらつきとして除く(秒)
HOVER_MAX_GAP = 0.2    # 連続する hover 点とみなす最大の間隔(秒)
LONG_PAUSE = 5.0       # 長い停止(秒)
BURST_GAP = 2.0        # 同じ連続筆記区間とみなす最大の停止(秒)
RETURN_AGE = 30.0      # 「前に書いた」とみなす最小の経過時間(秒)
RETURN_DIST = 30.0     # 戻り書きとみなす最大の距離(px)


def _build_strokes(ev: pd.DataFrame) -> List[dict]:
    """pointerdown〜pointerup を1ストロークとして取り出す。点は (t, sx, sy)。"""
    strokes: List[dict] = []
    cur = None
    for typ, t, sx, sy, tool, cid in ev[['type', 't', 'sx', 'sy', 'tool', 'canvasId']].itertuples(index=False):
        if typ == 'pointerdown':
            if cur is not None:                      # 前のストロークの up が来なかった場合
                cur['t1'] = t
                strokes.append(cur)
            cur = {'t0': t, 't1': t, 'canvas': str(cid), 'tool': tool, 'pts': [(t, sx, sy)]}
        elif typ == 'pointermove' and cur is not None:
            cur['pts'].append((t, sx, sy))
        elif typ == 'pointerup' and cur is not None:
            cur['t1'] = t
            strokes.append(cur)
            cur = None
    if cur is not None:
        cur['t1'] = max(cur['t1'], cur['pts'][-1][0])
        strokes.append(cur)
    return strokes


def hw_features(stroke_path: str, t0_ms: float, duration: float) -> Dict[str, float]:
    """1問分の手書き特徴量。ストロークが2本未満のとき、停止に関する特徴量は0にする。"""
    ev = F.load_stroke(stroke_path, t0_ms)
    with open(stroke_path, 'r', encoding='utf-8') as fh:
        raw = json.load(fh)
    leaves = np.sort(np.array([(e['time'] - t0_ms) / 1000 for e in raw if e.get('type') == 'hoverleave'], float))

    strokes = _build_strokes(ev)
    out = dict.fromkeys(HW_FEATURES, 0.0)

    # 5. 解答欄で最初にペンで書き始めた時刻
    first = [s['t0'] for s in strokes if s['canvas'] == '1' and s['tool'] == 'pen']
    out['hw_first_answer_time'] = float(min(first)) if first else float(duration)

    # 6. 戻り書き
    pen = [s for s in strokes if s['tool'] == 'pen']
    ink: Dict[str, tuple] = {}
    for cid in {s['canvas'] for s in pen}:
        pts = np.array([p for s in pen if s['canvas'] == cid for p in s['pts']], float)
        pts = pts[np.argsort(pts[:, 0], kind='stable')]
        ink[cid] = (pts[:, 0], pts[:, 1:3])
    flags = []
    for s in pen:
        times, xy = ink[s['canvas']]
        n = int(np.searchsorted(times, s['t0'] - RETURN_AGE, side='right'))
        if n == 0:
            flags.append(False)
            continue
        _, sx, sy = s['pts'][0]
        flags.append(bool((np.hypot(xy[:n, 0] - sx, xy[:n, 1] - sy)).min() <= RETURN_DIST))
    flags_arr = np.array(flags, bool)
    episodes = int(flags_arr[0]) + int((flags_arr[1:] & ~flags_arr[:-1]).sum()) if len(flags_arr) else 0
    out['hw_return_rate'] = episodes / (duration / 60) if duration > 0 else 0.0

    if len(strokes) < 2:
        return out

    pauses = [(strokes[i]['t1'], strokes[i + 1]['t0']) for i in range(len(strokes) - 1)
              if strokes[i + 1]['t0'] > strokes[i]['t1']]
    total_pause = sum(b - a for a, b in pauses)

    # 1. 停止中に検出範囲外だった時間の割合 / 2. 停止中のペン先の移動速度
    hov = ev[ev['type'] == 'hover']
    ht, hx, hy, hc = hov['t'].to_numpy(float), hov['sx'].to_numpy(float), hov['sy'].to_numpy(float), \
        hov['canvasId'].astype(str).to_numpy()
    out_time, dist_sum, dt_sum = 0.0, 0.0, 0.0
    for a, b in pauses:
        covered = a   # 既に範囲外として数えた区間の終わり(hoverleave が続けて来ても二重に数えない)
        for l in leaves[(leaves > a) & (leaves < b)]:
            if l < covered:
                continue
            j = int(np.searchsorted(ht, l, side='right'))
            nxt = min(ht[j] if j < len(ht) else b, b)
            if nxt - l >= MIN_LEAVE:
                out_time += nxt - l
                covered = nxt
        i0, i1 = int(np.searchsorted(ht, a, side='left')), int(np.searchsorted(ht, b, side='left'))
        if i1 - i0 >= 2:
            dt = np.diff(ht[i0:i1])
            ok = (dt > 0) & (dt <= HOVER_MAX_GAP) & (hc[i0 + 1:i1] == hc[i0:i1 - 1])
            d = np.hypot(np.diff(hx[i0:i1]), np.diff(hy[i0:i1]))
            dist_sum += float(d[ok].sum())
            dt_sum += float(dt[ok].sum())
    out['hw_out_of_range_ratio'] = out_time / total_pause if total_pause > 0 else 0.0
    out['hw_pause_hover_speed'] = dist_sum / dt_sum if dt_sum > 0 else 0.0

    # 3. 長い停止の割合(分母は、最初の筆記開始から最後の筆記終了まで)
    span = strokes[-1]['t1'] - strokes[0]['t0']
    out['hw_long_pause_ratio'] = sum(b - a for a, b in pauses if b - a >= LONG_PAUSE) / span if span > 0 else 0.0

    # 4. 連続筆記区間の平均の長さ
    bursts, start = [], strokes[0]['t0']
    for i in range(len(strokes) - 1):
        if strokes[i + 1]['t0'] - strokes[i]['t1'] > BURST_GAP:
            bursts.append(strokes[i]['t1'] - start)
            start = strokes[i + 1]['t0']
    bursts.append(strokes[-1]['t1'] - start)
    out['hw_burst_mean_len'] = float(np.mean(bursts))
    return out


def extract_hw_all(data_dir: str) -> pd.DataFrame:
    """features_v2.extract_user_v2 と同じ条件の問題(Q1〜、アンケートと終了時刻あり)について、6特徴量を作る。"""
    rows = []
    users = sorted(d for d in os.listdir(data_dir) if os.path.isdir(os.path.join(data_dir, d, 'basic')))
    for u in users:
        base = os.path.join(data_dir, u)
        for name in sorted(os.listdir(os.path.join(base, 'basic')), key=lambda n: int(re.sub(r'\D', '', n) or 0)):
            m = re.fullmatch(r'Q(\d+)\.json', name)
            if not m:
                continue
            q = int(m.group(1))
            paths = {k: os.path.join(base, k, f'Q{q}.{ext}')
                     for k, ext in [('stroke', 'json'), ('gaze', 'csv'), ('questionnaire', 'json')]}
            if not all(os.path.exists(p) for p in paths.values()):
                continue
            with open(os.path.join(base, 'basic', name), 'r', encoding='utf-8') as fh:
                basic = json.load(fh)
            if basic.get('end') is None:
                continue
            user = str(basic.get('userNumber', u))
            duration = (basic['end'] - basic['start']) / 1000
            row = {'user': user, 'q': q}
            row.update(hw_features(paths['stroke'], basic['start'], duration))
            rows.append(row)
    return pd.DataFrame(rows)


if __name__ == '__main__':
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
    df = extract_hw_all(os.path.join(root, 'data'))
    out = os.path.join(root, 'main', 'app', 'output', 'features_hw.csv')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    df.to_csv(out, index=False)
    print(f'{len(df)}件 -> {out}')
    print(df[HW_FEATURES].describe().T.round(3).to_string())
