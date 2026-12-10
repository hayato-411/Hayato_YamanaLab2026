"""questionnaire_summary.xlsxの全シートの表を、同じ内容のまま別ファイル(questionnaire_summary_charts.xlsx)に
コピーし、ICL/ECL/GCL/Mental Effortのそれぞれについて、値の分布のヒストグラムを1つずつ(1シートに4つ)
作る。ただし以下のシートはヒストグラムを作らず、表のコピーのみ行う:
  - LOQO 問題内標準偏差・LOUO 被験者内標準偏差(標準偏差の値なので、分布を見る意味が薄いため)
  - 被験者内z-score・被験者の得点-平均点
また、LOQO 問題内平均点・LOUO 被験者内平均点は、Q1〜Q10シート(0.1刻み)とは別に、
0〜7点を1.0点刻みに区切ったヒストグラム(0件の点数も含める)にする。

重要: add_questionnaire_score_charts.pyと同じ理由で、グラフは必ず集計元(questionnaire_summary.xlsx)とは
別のファイルに書き出す。ExcelJS(アプリ本体)が読み書きし続けるファイルにopenpyxlでネイティブな
グラフを書き込むと、ExcelJSが次にそのファイルを読み込めなくなり、以降の自動更新(アンケートの
ライブ保存を含む)が全て失敗するようになることを実際に確認している。

集計方法: 各カテゴリに属するセル(表の中で、実際に点数・平均点・標準偏差などの数値が書かれている
部分のみ。被験者ID・記録日時・設問名などの見出しや、「使用した問題数」「被験者データ数」の集計行・
列は含めない)の値を0.1刻みに丸め、同じ値になった数を数える頻度ヒストグラムにする。
openpyxlはExcelのネイティブな「ヒストグラム」チャート(ビンを自動計算するもの)を作成できないため、
ここでは集計元の数値から自前でビンごとの件数を計算し、棒グラフとして表現している。

カテゴリごとの範囲の決め方(表の見出しから自動判定):
  - Q1〜Q10: 列見出し「設問N(カテゴリ)」から、カテゴリごとの列範囲を判定する。
  - LOQO 問題内平均点・標準偏差: 行見出し「設問N(カテゴリ)」から、カテゴリごとの行範囲を判定する。
  - LOUO 被験者内平均点・標準偏差: 列見出しがICL/ECL/GCL/MEそのものなので、その列をそのまま使う。
  - 被験者内z-score・被験者の得点-平均点: すでにICL/ECL/GCL/MEごとのブロックに分かれているので、
    ブロックをそのまま使う。

questionnaireWorkbookCore.js の refreshTableCharts() が、ExcelJS側の更新が一通り終わるたびに
本スクリプトを呼び出して作り直す(アンケートのライブ保存・一括作成・同期API・data/監視の
いずれからも自動で呼ばれる)。

手動実行: .venv-ml/bin/python main/app/add_table_charts.py [集計元のxlsxパス] [出力先のxlsxパス]
"""
import collections
import math
import os
import re
import sys

import openpyxl
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.axis import ChartLines
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_SOURCE_PATH = os.path.join(ROOT, 'questionnaire_summary.xlsx')
OUTPUT_FILENAME = 'questionnaire_summary_charts.xlsx'

Q_SHEET_PATTERN = re.compile(r'^Q\d+$')
ID_HEADER = '被験者ID'
DATE_HEADER = '記録日時'
BLOCK_CATEGORIES = ('ICL', 'ECL', 'GCL', 'ME')
CATEGORY_LABEL_PATTERN = re.compile(r'\(([^)]+)\)$')
COUNT_ROW_HEADER = '被験者データ数'
# LOUO 被験者内平均点・標準偏差の最後の列(被験者ごとに使われた問題数)。点数そのものではないので、
# 表のコピー・グラフの集計のどちらからも除外する。
PROBLEM_COUNT_HEADER = '使用した問題数'
BIN_WIDTH = 0.1
SCORE_RANGE = range(1, 8)  # 1〜7点のLikert尺度。Q1〜Q10シートでは、0件の点数もグラフに含める。
# LOQO 問題内平均点・LOUO 被験者内平均点: 0〜7点を1点刻みで(0件の点数も含める)。
AVERAGE_BIN_WIDTH = 1.0
AVERAGE_RANGE = range(0, 8)
# ヒストグラムを作らず、表のコピーのみ行うシート名(完全一致)。
NO_CHART_SHEETS = {'LOQO 問題内標準偏差', 'LOUO 被験者内標準偏差', '被験者内z-score', '被験者の得点-平均点'}
CHART_WIDTH_CM = 10
CHART_HEIGHT_CM = 6
ROW_HEIGHT_CM = 0.53  # Excelの既定の行の高さ(約15pt)
CHART_ROWS = math.ceil(CHART_HEIGHT_CM / ROW_HEIGHT_CM)  # グラフが縦に占めるおおよその行数
CHART_GAP_ROWS = 2


def category_of(text):
    if text in BLOCK_CATEGORIES:
        return text
    if text:
        match = CATEGORY_LABEL_PATTERN.search(text)
        if match and match.group(1) in BLOCK_CATEGORIES:
            return match.group(1)
    return None


def category_ranges(labels):
    """labels: [(位置, 見出し文字列), ...]。同じカテゴリが連続している前提で、
    カテゴリ名 -> (開始位置, 終了位置) を返す。"""
    ranges = {}
    for pos, text in labels:
        cat = category_of(text)
        if cat is None:
            continue
        if cat not in ranges:
            ranges[cat] = [pos, pos]
        else:
            ranges[cat][1] = pos
    return {cat: tuple(span) for cat, span in ranges.items()}


def find_item_header_row(ws, max_row):
    """Q{n}シートの本来の点数表(被験者ID・記録日時・設問の列)のヘッダー行を探す。
    2列目が必ずDATE_HEADERになることで、シート上部のカテゴリ別平均点表(2列目はカテゴリ名)と
    区別する。見つからなければ(想定外の形式)1行目とみなす。"""
    for r in range(1, max_row + 1):
        if ws.cell(row=r, column=1).value == ID_HEADER and ws.cell(row=r, column=2).value == DATE_HEADER:
            return r
    return 1


def find_blocks(ws):
    """ICL/ECL/GCL/MEごとの見出し行・データ範囲・被験者データ数行の位置を返す。"""
    blocks = []
    r = 1
    while r <= ws.max_row:
        label = ws.cell(row=r, column=1).value
        if label in BLOCK_CATEGORIES and ws.cell(row=r, column=2).value is None:
            data_start = r + 2
            rr = data_start
            while rr <= ws.max_row and ws.cell(row=rr, column=1).value != COUNT_ROW_HEADER:
                rr += 1
            blocks.append({'category': label, 'data_start': data_start, 'data_end': rr - 1})
            r = rr + 1
        else:
            r += 1
    return blocks


def excluded_columns(src_ws, max_col):
    """この表から除外する列(1始まりの列番号の集合)。"""
    if src_ws.cell(row=1, column=max_col).value == PROBLEM_COUNT_HEADER:
        return {max_col}
    return set()


def copy_sheet_values(src_ws, dst_ws, exclude_cols=frozenset()):
    """値と、太字・数値フォーマットだけをそのままコピーする(列幅などの見た目は作り直し)。
    exclude_colsに含まれる列はコピーせず、後ろの列を詰める。コピー後の最終列番号を返す。"""
    col_map, dst_col = {}, 0
    for src_col in range(1, src_ws.max_column + 1):
        if src_col in exclude_cols:
            continue
        dst_col += 1
        col_map[src_col] = dst_col

    for row in src_ws.iter_rows():
        for cell in row:
            if cell.column not in col_map or cell.value is None:
                continue
            new_cell = dst_ws.cell(row=cell.row, column=col_map[cell.column], value=cell.value)
            if cell.font and cell.font.bold:
                new_cell.font = Font(bold=True)
            if cell.number_format and cell.number_format != 'General':
                new_cell.number_format = cell.number_format
    return dst_col


def collect_values(ws, min_row, max_row, min_col, max_col, exclude_cols=frozenset()):
    values = []
    for row in ws.iter_rows(min_row=min_row, max_row=max_row, min_col=min_col, max_col=max_col):
        for cell in row:
            if cell.column in exclude_cols:
                continue
            value = cell.value
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                values.append(value)
    return values


def bin_value(value, bin_width=BIN_WIDTH):
    return round(round(value / bin_width) * bin_width, 4)


def write_histogram(out_ws, data_row, data_col, chart_anchor_cell, title, values, full_range=None, bin_width=BIN_WIDTH):
    """data_row/data_colに、bin_width刻みの頻度ヒストグラムのもとデータを書き、chart_anchor_cellに
    グラフを置く。データとグラフの位置は独立しているため、カテゴリごとにデータ量が大きく
    異なっても他のカテゴリの表・グラフと重ならない。次のデータを書いてよい行番号を返す。
    full_rangeを渡すと、実際には現れなかった値も件数0でグラフに含める
    (Q1〜Q10シートの1〜7点のように、とり得る値の範囲があらかじめ決まっている場合に使う)。"""
    counts = collections.Counter(bin_value(v, bin_width) for v in values)
    if full_range:
        for v in full_range:
            counts.setdefault(bin_value(v, bin_width), 0)
    bins = sorted(counts)

    out_ws.cell(row=data_row, column=data_col, value='値')
    out_ws.cell(row=data_row, column=data_col + 1, value='件数')
    for i, b in enumerate(bins):
        r = data_row + 1 + i
        out_ws.cell(row=r, column=data_col, value=b)
        out_ws.cell(row=r, column=data_col + 1, value=counts[b])
    last_row = data_row + len(bins)

    chart = BarChart()
    chart.type = 'col'
    chart.title = title
    chart.legend = None
    chart.width = CHART_WIDTH_CM
    chart.height = CHART_HEIGHT_CM
    # 値の目盛り(数値軸の目盛り線・ラベル)を明示的に表示する。
    chart.y_axis.delete = False
    chart.y_axis.majorGridlines = ChartLines()
    chart.y_axis.majorTickMark = 'out'
    chart.x_axis.delete = False
    chart.x_axis.majorTickMark = 'out'
    if last_row > data_row:
        data = Reference(out_ws, min_col=data_col + 1, min_row=data_row, max_row=last_row)
        cats = Reference(out_ws, min_col=data_col, min_row=data_row + 1, max_row=last_row)
        chart.add_data(data, titles_from_data=True)
        chart.set_categories(cats)
    out_ws.add_chart(chart, chart_anchor_cell)
    return last_row + 2


def write_category_histograms(dst_ws, src_ws, ranges_by_category, by, extent, exclude_cols, chart_col, data_col, title_prefix, full_range=None, bin_width=BIN_WIDTH):
    """ranges_by_category: {カテゴリ: (開始, 終了)}(by='row'なら行番号、by='col'なら列番号の範囲)。
    extentは、もう一方の軸(by='row'なら列、by='col'なら行)の(開始, 終了)。
    ICL/ECL/GCL/MEの順に、chart_col列へ縦に積んでヒストグラムを並べる。
    full_range・bin_widthはwrite_histogramにそのまま渡す(とり得る値の範囲があらかじめ決まっている場合)。"""
    anchor_row = 1
    data_row = 1
    for category in BLOCK_CATEGORIES:
        if category not in ranges_by_category:
            continue
        start, end = ranges_by_category[category]
        if by == 'row':
            values = collect_values(src_ws, start, end, extent[0], extent[1], exclude_cols)
        else:
            values = collect_values(src_ws, extent[0], extent[1], start, end, exclude_cols)
        chart_anchor = f'{chart_col}{anchor_row}'
        title = f'{title_prefix} - {category}'
        data_row = write_histogram(dst_ws, data_row, data_col, chart_anchor, title, values, full_range, bin_width)
        anchor_row += CHART_ROWS + CHART_GAP_ROWS


def process_sheet(src_ws, output_workbook):
    dst_ws = output_workbook.create_sheet(src_ws.title)
    max_row, max_col = src_ws.max_row, src_ws.max_column

    # カテゴリごとのブロックに分かれている表(被験者内z-score・被験者の得点-平均点)。
    # どちらもヒストグラムは作らず、表のコピーのみ行う。
    blocks = find_blocks(src_ws)
    if blocks:
        copy_sheet_values(src_ws, dst_ws)
        return

    if Q_SHEET_PATTERN.match(src_ws.title):
        # Q{n}シート: シート上部のカテゴリ別平均点表はコピーのみ(ヒストグラムの対象外)。
        # 本来の点数表のヘッダー行(列見出し「設問N(カテゴリ)」)からカテゴリごとの列範囲を判定する。
        dst_max_col = copy_sheet_values(src_ws, dst_ws)
        header_row = find_item_header_row(src_ws, max_row)
        labels = [(c, src_ws.cell(row=header_row, column=c).value) for c in range(3, max_col + 1)]
        ranges = category_ranges(labels)
        write_category_histograms(dst_ws, src_ws, ranges, by='col', extent=(header_row + 1, max_row),
                                   exclude_cols=set(), chart_col=get_column_letter(dst_max_col + 2),
                                   data_col=dst_max_col + 10, title_prefix=src_ws.title,
                                   full_range=SCORE_RANGE)
        return

    if src_ws.title in NO_CHART_SHEETS:
        # LOQO 問題内標準偏差・LOUO 被験者内標準偏差: ヒストグラムは作らず、表のコピーのみ行う。
        copy_sheet_values(src_ws, dst_ws)
        return

    row_labels = [(r, src_ws.cell(row=r, column=1).value) for r in range(2, max_row + 1)]
    row_ranges = category_ranges(row_labels)
    if row_ranges:
        # LOQO 問題内平均点: 行見出し「設問N(カテゴリ)」からカテゴリごとの行範囲を判定する。
        # 0〜7点を1点刻みのヒストグラムにする(0件の点数も含める)。
        dst_max_col = copy_sheet_values(src_ws, dst_ws)
        write_category_histograms(dst_ws, src_ws, row_ranges, by='row', extent=(2, max_col),
                                   exclude_cols=set(), chart_col=get_column_letter(dst_max_col + 2),
                                   data_col=dst_max_col + 10, title_prefix=src_ws.title,
                                   full_range=AVERAGE_RANGE, bin_width=AVERAGE_BIN_WIDTH)
        return

    # LOUO 被験者内平均点: 列見出しがICL/ECL/GCL/MEそのもの。
    # 「使用した問題数」列は、コピーする表・集計の両方から除外する。
    # 0〜7点を1点刻みのヒストグラムにする(0件の点数も含める)。
    exclude_cols = excluded_columns(src_ws, max_col)
    dst_max_col = copy_sheet_values(src_ws, dst_ws, exclude_cols)
    col_labels = [(c, src_ws.cell(row=1, column=c).value) for c in range(2, max_col + 1) if c not in exclude_cols]
    col_ranges = category_ranges(col_labels)
    data_end = max_row - 1 if src_ws.cell(row=max_row, column=1).value == COUNT_ROW_HEADER else max_row
    write_category_histograms(dst_ws, src_ws, col_ranges, by='col', extent=(2, data_end),
                               exclude_cols=exclude_cols, chart_col=get_column_letter(dst_max_col + 2),
                               data_col=dst_max_col + 10, title_prefix=src_ws.title,
                               full_range=AVERAGE_RANGE, bin_width=AVERAGE_BIN_WIDTH)


def main():
    source_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SOURCE_PATH
    output_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(source_path) or '.', OUTPUT_FILENAME)

    source = openpyxl.load_workbook(source_path, data_only=True)
    output = openpyxl.Workbook()
    output.remove(output.active)
    for sheet_name in source.sheetnames:
        process_sheet(source[sheet_name], output)
    source.close()

    temporary = f'{output_path}.tmp'
    output.save(temporary)
    os.replace(temporary, output_path)
    print(f'{output_path} に各シートのカテゴリ別ヒストグラムを作成しました(集計元: {source_path})。')


if __name__ == '__main__':
    main()
