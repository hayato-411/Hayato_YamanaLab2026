"""問題の平均+行動の評価(相関の強い特徴量を置換重要度で削減した版)。70特徴量版は ../pairwise/4_evaluation_mean_behavior.py。
使い方: .venv-ml/bin/python main/app/pairwise_reduced/4_evaluation_mean_behavior.py
        → pairwise_reduced/output/evaluation_pairwise_ave_behavior.xlsx
"""
import reduced_common as R

if __name__ == '__main__':
    R.main('4_evaluation_mean_behavior', 'evaluation_pairwise_ave_behavior.xlsx', 'dC')
