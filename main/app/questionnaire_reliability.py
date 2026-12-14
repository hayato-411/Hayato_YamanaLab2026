"""認知的負荷アンケート(ICL/ECL/GCL/ME)の信頼性検証.

questionnaire_summary.xlsx の Q1〜Q10 シートから設問ごとの生スコアを集約し、
- Cronbach's alpha (サブスケールごと)
- 確認的因子分析(CFA): ICL/ECL/GCL の3因子モデル (MEは単一項目のため対象外)
を算出して questionnaire_reliability.xlsx に出力する。
"""
import sys

import numpy as np
import openpyxl
import pandas as pd
import semopy
from semopy import calc_stats

SOURCE_XLSX = 'questionnaire_summary.xlsx'
OUTPUT_XLSX = 'questionnaire_reliability.xlsx'
Q_SHEETS = [f'Q{i}' for i in range(1, 11)]
ID_HEADER = '被験者ID'
DATE_HEADER = '記録日時'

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


def run_cfa(df):
    model_desc = """
ICL =~ item1 + item2
ECL =~ item3 + item4 + item5
GCL =~ item6 + item7
"""
    model = semopy.Model(model_desc)
    model.fit(df[['item1', 'item2', 'item3', 'item4', 'item5', 'item6', 'item7']])
    stats = calc_stats(model)
    estimates = model.inspect(std_est=True)
    return model, stats, estimates


def build_cfa_loadings_table(estimates):
    # semopy reports loadings as "item ~ factor" (op == '~'), i.e. lval=観測変数, rval=潜在変数.
    loadings = estimates[estimates['op'] == '~'].copy()
    loadings = loadings.rename(columns={
        'rval': '潜在変数', 'lval': '観測変数', 'Estimate': '非標準化推定値',
        'Std. Err': '標準誤差', 'z-value': 'z値', 'p-value': 'p値', 'Est. Std': '標準化負荷量',
    })
    cols = ['潜在変数', '観測変数', '非標準化推定値', '標準誤差', 'z値', 'p値', '標準化負荷量']
    cols = [c for c in cols if c in loadings.columns]
    return loadings[cols].reset_index(drop=True)


def build_cfa_factor_corr_table(estimates):
    corr = estimates[(estimates['op'] == '~~') & (estimates['lval'] != estimates['rval'])].copy()
    corr = corr[corr['lval'].isin(['ICL', 'ECL', 'GCL']) & corr['rval'].isin(['ICL', 'ECL', 'GCL'])]
    corr = corr.rename(columns={
        'lval': '因子1', 'rval': '因子2', 'Estimate': '非標準化共分散',
        'Est. Std': '標準化相関', 'p-value': 'p値',
    })
    cols = ['因子1', '因子2', '非標準化共分散', '標準化相関', 'p値']
    cols = [c for c in cols if c in corr.columns]
    return corr[cols].reset_index(drop=True)


def build_cfa_fit_table(stats_df):
    stats_df = stats_df.T.reset_index()
    stats_df.columns = ['指標', '値']
    name_map = {
        'DoF': '自由度(df)', 'DoF Baseline': '独立モデルの自由度', 'chi2': 'χ2',
        'chi2 p-value': 'χ2 p値', 'chi2 Baseline': '独立モデルのχ2', 'CFI': 'CFI',
        'GFI': 'GFI', 'AGFI': 'AGFI', 'NFI': 'NFI', 'TLI': 'TLI', 'RMSEA': 'RMSEA',
        'AIC': 'AIC', 'BIC': 'BIC', 'LogLik': '対数尤度', 'SRMR': 'SRMR',
    }
    stats_df['指標'] = stats_df['指標'].map(lambda x: name_map.get(x, x))
    return stats_df


def write_output(df_raw, reliability_table, item_detail_table, cfa_loadings, cfa_factor_corr, cfa_fit):
    with pd.ExcelWriter(OUTPUT_XLSX, engine='openpyxl') as writer:
        reliability_table.to_excel(writer, sheet_name='Cronbach_alpha', index=False)
        item_detail_table.to_excel(writer, sheet_name='項目別詳細', index=False)
        cfa_loadings.to_excel(writer, sheet_name='CFA_因子負荷量', index=False)
        cfa_factor_corr.to_excel(writer, sheet_name='CFA_因子間相関', index=False)
        cfa_fit.to_excel(writer, sheet_name='CFA_適合度指標', index=False)
        notes = pd.DataFrame({'注記': [
            f'データ: {SOURCE_XLSX} の Q1〜Q10 シート(設問1〜8の生スコア)を全被験者・全問題で統合して分析(N={len(df_raw)})。',
            '各行は「1人の被験者が1問に解答した1回分」を1ケースとして扱っている(同一被験者の複数回答を区別せず分析)。',
            'ICL=内在的負荷(設問1,2)、ECL=外在的負荷(設問3,4,5)、GCL=学習関連負荷(設問6,7)、ME=精神的努力(設問8、単一項目)。',
            'MEは単一項目のためCronbach\'s αおよびCFAの対象外(平均・SDのみ算出)。',
            'CFAはICL/ECL/GCLの3因子相関モデル(最尤推定)。',
        ]})
        notes.to_excel(writer, sheet_name='注記', index=False)


def main():
    df = load_item_level_data(SOURCE_XLSX)
    print(f'読み込んだデータ件数: {len(df)}', file=sys.stderr)

    reliability_table = build_reliability_table(df)
    item_detail_table = build_item_detail_table(df)

    model, stats, estimates = run_cfa(df)
    cfa_loadings = build_cfa_loadings_table(estimates)
    cfa_factor_corr = build_cfa_factor_corr_table(estimates)
    cfa_fit = build_cfa_fit_table(stats)

    write_output(df, reliability_table, item_detail_table, cfa_loadings, cfa_factor_corr, cfa_fit)
    print(f'出力完了: {OUTPUT_XLSX}', file=sys.stderr)

    print(reliability_table.to_string(index=False))
    print(cfa_fit.to_string(index=False))


if __name__ == '__main__':
    main()
