"""v3の評価(eval_v3_common.py)が使う、小さな統計処理。"""
import math


def wilson_interval(correct: int, n: int, z: float = 1.96):
    """正解率の95%信頼区間(Wilson)。問題数が少ないので、精度の幅を示すために出す。"""
    p = correct / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return center - half, center + half
