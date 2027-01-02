"""認知的負荷アンケート(ICL/ECL/GCL/ME)の信頼性検証.

questionnaire_summary.xlsx の Q1〜Q10 シートから設問ごとの生スコアを集約し、
- Cronbach's alpha (サブスケールごと。研究1と同様に、被験者を分析単位とするため解いた10問で集約してから算出)
- 確認的因子分析(CFA): ICL/ECL/GCL の3因子モデルを、課題(Q1〜10)ごとに別々に当てはめる多群分析
  (MEは単一項目のため対象外)。適合度は10課題分を合算し、「全課題を同時に扱う」場合の値として報告する。
を算出して questionnaire_reliability.xlsx に出力する。
"""
import sys

import numpy as np
import openpyxl
import pandas as pd
import semopy
from scipy.stats import chi2 as chi2_dist
from semopy import calc_stats

SOURCE_XLSX = 'questionnaire_summary.xlsx'
OUTPUT_XLSX = 'questionnaire_reliability.xlsx'
Q_SHEETS = [f'Q{i}' for i in range(1, 11)]
ID_HEADER = '被験者ID'
DATE_HEADER = '記録日時'
MODEL_DESC = """
ICL =~ item1 + item2
ECL =~ item3 + item4 + item5
GCL =~ item6 + item7
"""

ITEM_COLUMNS = {
    'item1': 'ICL', 'item2': 'ICL',
    'item3': 'ECL', 'item4': 'ECL', 'item5': 'ECL',
    'item6': 'GCL', 'item7': 'GCL',
    'item8': 'ME',
}
SUBSCALES = {
    'ICL': ['item1', 'item2'],
    'ECL': ['item3', 'item4', 'item5'],
    'GCL': ['item6', 'item7'],
    'ME': ['item8'],
}


def find_item_header_row(ws):
    for row in ws.iter_rows(min_row=1, max_row=ws.max_row):
        if row[0].value == ID_HEADER and len(row) > 1 and row[1].value == DATE_HEADER:
            return row[0].row
    raise ValueError(f'item header row not found in sheet {ws.title}')


def load_item_level_data(path):
    wb = openpyxl.load_workbook(path, data_only=True)
    frames = []
    for sheet_name in Q_SHEETS:
        if sheet_name not in wb.sheetnames:
            continue
        ws = wb[sheet_name]
        header_row = find_item_header_row(ws)
        records = []
        for row in ws.iter_rows(min_row=header_row + 1, max_row=ws.max_row, values_only=True):
            subject_id = row[0]
            if subject_id is None:
                continue
            items = row[2:10]
            if any(v is None for v in items):
                continue
            records.append({'subject': subject_id, 'question': sheet_name, **{
                f'item{i+1}': float(items[i]) for i in range(8)
            }})
        frames.append(pd.DataFrame.from_records(records))
    return pd.concat(frames, ignore_index=True)


def aggregate_by_subject(df):
    """各被験者の項目評定を、解いた10問すべてで平均する。信頼性係数(Cronbach's α)は被験者を
    分析単位として算出するため(研究1と同様の集約)、これで「1人1行」(N=被験者数)にしてから使う。"""
    items = [f'item{i}' for i in range(1, 9)]
    return df.groupby('subject')[items].mean().reset_index()


def cronbach_alpha(df, items):
    k = len(items)
    if k < 2:
        return None, None
    item_vars = df[items].var(ddof=1)
    total_var = df[items].sum(axis=1).var(ddof=1)
    alpha = (k / (k - 1)) * (1 - item_vars.sum() / total_var)
    return alpha, k


def alpha_if_item_deleted(df, items):
    results = {}
    for item in items:
        remaining = [i for i in items if i != item]
        a, _ = cronbach_alpha(df, remaining) if len(remaining) >= 2 else (None, None)
        results[item] = a
    return results


def item_total_correlations(df, items):
    results = {}
    for item in items:
        remaining = [i for i in items if i != item]
        rest_total = df[remaining].sum(axis=1)
        results[item] = df[item].corr(rest_total)
    return results


def build_reliability_table(df):
    rows = []
    for subscale, items in SUBSCALES.items():
        n_items = len(items)
        n_obs = len(df)
        alpha, _ = cronbach_alpha(df, items)
        if alpha is None:
            rows.append({
                'サブスケール': subscale, '項目数': n_items, 'N': n_obs,
                "Cronbach's α": None, '備考': '単一項目のためα算出不可',
            })
            continue
        rows.append({
            'サブスケール': subscale, '項目数': n_items, 'N': n_obs,
            "Cronbach's α": round(alpha, 4), '備考': '',
        })
    return pd.DataFrame(rows)


def build_item_detail_table(df):
    rows = []
    for subscale, items in SUBSCALES.items():
        if len(items) < 2:
            for item in items:
                rows.append({
                    'サブスケール': subscale, '項目': item,
                    '平均': round(df[item].mean(), 3), 'SD': round(df[item].std(ddof=1), 3),
                    '項目-残り合計 相関': None, '削除時のα': None,
                })
            continue
        deleted = alpha_if_item_deleted(df, items)
        itc = item_total_correlations(df, items)
        for item in items:
            rows.append({
                'サブスケール': subscale, '項目': item,
                '平均': round(df[item].mean(), 3), 'SD': round(df[item].std(ddof=1), 3),
                '項目-残り合計 相関': round(itc[item], 4),
                '削除時のα': round(deleted[item], 4) if deleted[item] is not None else None,
            })
    return pd.DataFrame(rows)


def run_multigroup_cfa(df, group_col='question'):
    """ICL/ECL/GCLの3因子モデルを、課題(Q1〜10)ごとに別々に当てはめる(配置不変モデル。
    負荷量などは課題ごとに自由推定)。「全課題を同時に扱う」適合度は、この関数の結果を
    pool_fit_statsで10課題分合算して求める。"""
    groups = sorted(df[group_col].unique(), key=lambda g: int(g[1:]))
    stats, estimates, n_obs = {}, {}, {}
    item_cols = ['item1', 'item2', 'item3', 'item4', 'item5', 'item6', 'item7']
    for g in groups:
        gdf = df[df[group_col] == g]
        model = semopy.Model(MODEL_DESC)
        model.fit(gdf[item_cols])
        stats[g] = calc_stats(model).iloc[0]
        estimates[g] = model.inspect(std_est=True)
        n_obs[g] = len(gdf)
    return groups, stats, estimates, n_obs


def pool_fit_stats(groups, stats, n_obs):
    """各課題で別々に当てはめたモデルのχ2・dfなどを合算し、「全課題を同時に扱う」場合の
    適合度指標(配置不変モデル全体のχ2・df・p値・TLI・CFI・RMSEA・AIC)を計算する。"""
    per_group = pd.DataFrame([{
        '課題': g, 'N': n_obs[g], 'χ2': stats[g]['chi2'], 'df': stats[g]['DoF'],
        'p値': stats[g]['chi2 p-value'], 'CFI': stats[g]['CFI'], 'TLI': stats[g]['TLI'],
        'RMSEA': stats[g]['RMSEA'], 'AIC': stats[g]['AIC'],
    } for g in groups])

    chi2_sum = sum(stats[g]['chi2'] for g in groups)
    dof_sum = sum(stats[g]['DoF'] for g in groups)
    chi2_base_sum = sum(stats[g]['chi2 Baseline'] for g in groups)
    dof_base_sum = sum(stats[g]['DoF Baseline'] for g in groups)
    aic_sum = sum(stats[g]['AIC'] for g in groups)
    n_minus_1_sum = sum(n_obs[g] - 1 for g in groups)

    p_value = float(chi2_dist.sf(chi2_sum, dof_sum))
    cfi = 1 - (chi2_sum - dof_sum) / (chi2_base_sum - dof_base_sum)
    a, b = chi2_sum / dof_sum, chi2_base_sum / dof_base_sum
    tli = (b - a) / (b - 1)
    rmsea = 0.0 if chi2_sum < dof_sum else float(np.sqrt((chi2_sum / dof_sum - 1) / n_minus_1_sum))

    overall = pd.DataFrame([
        ('自由度(df)', dof_sum), ('χ2', chi2_sum), ('χ2 p値', p_value),
        ('TLI', tli), ('CFI', cfi), ('RMSEA', rmsea), ('AIC', aic_sum),
    ], columns=['指標', '値'])
    return overall, per_group


def build_cfa_loadings_table(groups, estimates):
    # semopy reports loadings as "item ~ factor" (op == '~'), i.e. lval=観測変数, rval=潜在変数.
    rows = []
    for g in groups:
        loadings = estimates[g][estimates[g]['op'] == '~'].copy()
        loadings.insert(0, '課題', g)
        rows.append(loadings)
    table = pd.concat(rows, ignore_index=True).rename(columns={
        'rval': '潜在変数', 'lval': '観測変数', 'Estimate': '非標準化推定値',
        'Std. Err': '標準誤差', 'z-value': 'z値', 'p-value': 'p値', 'Est. Std': '標準化負荷量',
    })
    cols = ['課題', '潜在変数', '観測変数', '非標準化推定値', '標準誤差', 'z値', 'p値', '標準化負荷量']
    return table[[c for c in cols if c in table.columns]]


def build_cfa_loadings_summary(loadings_table):
    """課題(Q1〜10)をまたいだ標準化負荷量のばらつきを見る(配置不変性のおおまかな目安)。"""
    s = loadings_table.groupby(['潜在変数', '観測変数'])['標準化負荷量'].agg(
        平均='mean', 標準偏差='std', 最小='min', 最大='max').reset_index()
    return s


def build_cfa_factor_corr_table(groups, estimates):
    rows = []
    for g in groups:
        est = estimates[g]
        corr = est[(est['op'] == '~~') & (est['lval'] != est['rval'])].copy()
        corr = corr[corr['lval'].isin(['ICL', 'ECL', 'GCL']) & corr['rval'].isin(['ICL', 'ECL', 'GCL'])]
        corr.insert(0, '課題', g)
        rows.append(corr)
    table = pd.concat(rows, ignore_index=True).rename(columns={
        'lval': '因子1', 'rval': '因子2', 'Estimate': '非標準化共分散',
        'Est. Std': '標準化相関', 'p-value': 'p値',
    })
    cols = ['課題', '因子1', '因子2', '非標準化共分散', '標準化相関', 'p値']
    return table[[c for c in cols if c in table.columns]]


def build_cfa_factor_corr_summary(corr_table):
    s = corr_table.groupby(['因子1', '因子2'])['標準化相関'].agg(
        平均='mean', 標準偏差='std', 最小='min', 最大='max').reset_index()
    return s


def write_output(df_raw, df_subject, reliability_table, item_detail_table, cfa_overall_fit, cfa_per_group_fit,
                  cfa_loadings, cfa_loadings_summary, cfa_factor_corr, cfa_factor_corr_summary):
    with pd.ExcelWriter(OUTPUT_XLSX, engine='openpyxl') as writer:
        reliability_table.to_excel(writer, sheet_name='Cronbach_alpha', index=False)
        item_detail_table.to_excel(writer, sheet_name='項目別詳細', index=False)
        cfa_overall_fit.to_excel(writer, sheet_name='CFA_適合度指標', index=False)
        cfa_per_group_fit.to_excel(writer, sheet_name='CFA_課題別適合度', index=False)
        cfa_loadings.to_excel(writer, sheet_name='CFA_因子負荷量', index=False)
        cfa_loadings_summary.to_excel(writer, sheet_name='CFA_因子負荷量_要約', index=False)
        cfa_factor_corr.to_excel(writer, sheet_name='CFA_因子間相関', index=False)
        cfa_factor_corr_summary.to_excel(writer, sheet_name='CFA_因子間相関_要約', index=False)
        notes = pd.DataFrame({'注記': [
            f'データ: {SOURCE_XLSX} の Q1〜Q10 シート(設問1〜8の生スコア)。元データはN={len(df_raw)}'
            f'(被験者{df_subject.shape[0]}人×課題10問)。',
            'ICL=内在的負荷(設問1,2)、ECL=外在的負荷(設問3,4,5)、GCL=学習関連負荷(設問6,7)、ME=精神的努力(設問8、単一項目)。',
            "Cronbach's αは、各被験者が解いた10問すべてで項目ごとに平均してから(研究1と同様に集約)算出している。"
            f'分析単位は被験者(N={df_subject.shape[0]})で、課題間の反復測定による疑似的なサンプルサイズの水増しを避けている。',
            'MEは単一項目のためCronbach\'s αおよびCFAの対象外(平均・SDのみ算出)。',
            'CFAはICL/ECL/GCLの3因子相関モデル(最尤推定)を、課題(Q1〜10)ごとに別々に当てはめる多群分析'
            '(配置不変モデル。負荷量・因子間相関は課題ごとに自由推定)。',
            '「CFA_適合度指標」は10課題分のχ2・dfを合算し、独立モデルのχ2・dfも同様に合算してCFI・TLI・RMSEA・AICを'
            '計算したもの(「全課題を同時に扱う」場合の適合度に相当)。RMSEAの分母はΣ(N_課題−1)を用いる。',
            '課題ごとの個別の適合度・負荷量・因子間相関は「CFA_課題別適合度」「CFA_因子負荷量」「CFA_因子間相関」、'
            'その課題間のばらつき(配置不変性のおおまかな目安)は各「_要約」シートを参照。',
            '各課題はN=43と小さく、GCL(指標2個)など指標数の少ない因子では、課題によって残差分散が0に近い'
            '不適解(Heywood case)が生じうる。課題別の表で異常値(負の分散、標準化負荷量が1を超える等)がないか確認すること。',
        ]})
        notes.to_excel(writer, sheet_name='注記', index=False)


def main():
    df = load_item_level_data(SOURCE_XLSX)
    print(f'読み込んだデータ件数: {len(df)}', file=sys.stderr)
    df_subject = aggregate_by_subject(df)
    print(f'被験者数(集約後): {len(df_subject)}', file=sys.stderr)

    reliability_table = build_reliability_table(df_subject)
    item_detail_table = build_item_detail_table(df_subject)

    groups, stats, estimates, n_obs = run_multigroup_cfa(df)
    cfa_overall_fit, cfa_per_group_fit = pool_fit_stats(groups, stats, n_obs)
    cfa_loadings = build_cfa_loadings_table(groups, estimates)
    cfa_loadings_summary = build_cfa_loadings_summary(cfa_loadings)
    cfa_factor_corr = build_cfa_factor_corr_table(groups, estimates)
    cfa_factor_corr_summary = build_cfa_factor_corr_summary(cfa_factor_corr)

    write_output(df, df_subject, reliability_table, item_detail_table, cfa_overall_fit, cfa_per_group_fit,
                 cfa_loadings, cfa_loadings_summary, cfa_factor_corr, cfa_factor_corr_summary)
    print(f'出力完了: {OUTPUT_XLSX}', file=sys.stderr)

    print(reliability_table.to_string(index=False))
    print(cfa_overall_fit.to_string(index=False))


if __name__ == '__main__':
    main()
