"""questionnaire_summary.xlsxのQ1〜Q10シートから、ICL/ECL/GCL/Mental Effortの各カテゴリごとに
設問の点数(1〜7)の分布(全問題・全被験者をまとめた頻度)を集計し、別のExcelファイルに棒グラフ
(ヒストグラム)として書き出す。

ExcelJS(Node.js、questionnaireWorkbookCore.jsなどアプリ本体の集計シート生成で使用)はネイティブな
Excelグラフを作成できないため、グラフ作成だけはopenpyxl(Python)で行っている。

重要: グラフはquestionnaire_summary.xlsx本体ではなく、別ファイル(既定ではquestionnaire_summary.xlsx
と同じフォルダのquestionnaire_score_distribution.xlsx)に書き出す。一度でもopenpyxlでネイティブな
グラフを書き込んだファイルは、ExcelJSが読み込もうとすると
"Cannot read properties of undefined (reading 'anchors')" で例外を投げ、以降そのファイルへの
ExcelJS側の更新(アンケートのライブ保存を含む)が全て失敗するようになることを実際に確認している。
そのため、ExcelJSが読み書きし続けるquestionnaire_summary.xlsx自体には、今後も絶対にグラフを
書き込んではならない。

questionnaireWorkbookCore.js の refreshDistributionCharts() が、ExcelJS側の更新が一通り終わる
たびに本スクリプトを呼び出して作り直す(アンケートのライブ保存・一括作成・同期API・data/監視の
いずれからも自動で呼ばれる)。

手動実行: .venv-ml/bin/python main/app/add_questionnaire_score_charts.py [集計元のxlsxパス] [出力先のxlsxパス]
(省略した場合、集計元はプロジェクト直下のquestionnaire_summary.xlsx、出力先はその同じフォルダの
questionnaire_score_distribution.xlsx)
"""
import collections
import os
import re
import sys

import openpyxl
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.axis import ChartLines

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_SOURCE_PATH = os.path.join(ROOT, 'questionnaire_summary.xlsx')
OUTPUT_FILENAME = 'questionnaire_score_distribution.xlsx'
SHEET_COUNT = 10
SCORE_RANGE = range(1, 8)  # 1〜7点のLikert尺度
CATEGORY_HEADER_PATTERN = re.compile(r'\(([^)]+)\)$')
COUNT_ROW_HEADER = '被験者データ数'
ID_HEADER = '被験者ID'
DATE_HEADER = '記録日時'


def collect_score_counts(workbook):
    """カテゴリ名 -> ({点数: 件数}, その項目に回答したことがある被験者IDの集合) を、
    Q1〜Q10シート全体から集計する。各シート上部のカテゴリ別平均点表は集計対象外(読み飛ばす)。
    read_only(ストリーミング)で開くため1回の前方走査で済ませる必要があり、本来の点数表の
    ヘッダー行(2列目がDATE_HEADER)が見つかるまでの行は無視する。"""
    counts = collections.defaultdict(lambda: collections.Counter())
    subject_ids = collections.defaultdict(set)
    for q in range(1, SHEET_COUNT + 1):
        sheet = workbook[f'Q{q}']
        categories = None
        for row in sheet.iter_rows(values_only=True):
            if categories is None:
                if row and row[0] == ID_HEADER and len(row) > 1 and row[1] == DATE_HEADER:
                    categories = [CATEGORY_HEADER_PATTERN.search(text).group(1) if text and CATEGORY_HEADER_PATTERN.search(text) else None
                                  for text in row]
                continue
            subject_id = row[0]
            for col_index, category in enumerate(categories):
                if category is None or col_index >= len(row):
                    continue
                value = row[col_index]
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    counts[category][int(value)] += 1
                    if subject_id:
                        subject_ids[category].add(subject_id)
    return counts, subject_ids


def write_distribution_sheet(workbook, category, score_counts, subject_count):
    sheet_name = f'点数分布({category})'
    if sheet_name in workbook.sheetnames:
        del workbook[sheet_name]
    sheet = workbook.create_sheet(sheet_name)

    sheet['A1'] = '点数'
    sheet['B1'] = '件数'
    for offset, score in enumerate(SCORE_RANGE):
        row = offset + 2
        sheet.cell(row=row, column=1, value=score)
        sheet.cell(row=row, column=2, value=score_counts.get(score, 0))

    chart = BarChart()
    chart.type = 'col'
    chart.title = f'{category} 点数分布(全問題・全被験者合算)'
    chart.x_axis.title = '点数(1〜7)'
    chart.y_axis.title = '件数'
    chart.legend = None
    last_row = 1 + len(list(SCORE_RANGE))
    data = Reference(sheet, min_col=2, min_row=1, max_row=last_row)
    categories = Reference(sheet, min_col=1, min_row=2, max_row=last_row)
    chart.add_data(data, titles_from_data=True)
    chart.set_categories(categories)
    # 値の目盛り(数値軸の目盛り線・ラベル)を明示的に表示する。データラベルは付けない。
    chart.y_axis.delete = False
    chart.y_axis.majorGridlines = ChartLines()
    chart.y_axis.majorTickMark = 'out'
    chart.x_axis.delete = False
    chart.x_axis.majorTickMark = 'out'
    chart.width = 16
    chart.height = 9
    sheet.add_chart(chart, 'D2')

    # グラフの元データ(点数1〜7の行)とは1行空けて、集計に使われた被験者データ数を記載する
    # (チャートの参照範囲には含めない)。
    footer_row = last_row + 2
    sheet.cell(row=footer_row, column=1, value=COUNT_ROW_HEADER).font = openpyxl.styles.Font(bold=True)
    sheet.cell(row=footer_row, column=2, value=subject_count).font = openpyxl.styles.Font(bold=True)


def main():
    source_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SOURCE_PATH
    output_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(source_path) or '.', OUTPUT_FILENAME)

    # 集計元は読み取り専用で開く(こちらには絶対に書き戻さない)。
    source = openpyxl.load_workbook(source_path, read_only=True, data_only=True)
    counts, subject_ids = collect_score_counts(source)
    source.close()

    # 出力先は毎回ゼロから作り直す(中身は全て集計元から再現できるため)。
    output = openpyxl.Workbook()
    output.remove(output.active)
    for category in ['ICL', 'ECL', 'GCL', 'ME']:
        write_distribution_sheet(output, category, counts.get(category, {}), len(subject_ids.get(category, set())))

    temporary = f'{output_path}.tmp'
    output.save(temporary)
    os.replace(temporary, output_path)
    print(f'{output_path} に点数分布(ICL/ECL/GCL/ME)のグラフシートを作成しました(集計元: {source_path})。')


if __name__ == '__main__':
    main()
