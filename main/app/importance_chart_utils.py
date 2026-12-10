"""v3の評価スクリプト(eval_v3_common.py の write_excel)が使う、特徴量重要度のシートへのグラフ追加処理。

evaluation_v3_*.xlsxは、どれもこのプロジェクトのPython側
(pandas+openpyxl)でしか読み書きしない出力ファイルで、questionnaire_summary.xlsxのようにExcelJS
(Node.js)が継続的に読み書きするファイルではない。そのため、questionnaireWorkbookCore.jsの
refreshDistributionCharts/refreshTableChartsのように別ファイルに逃がす必要はなく、同じファイルに
直接ネイティブなExcelグラフを書き込んでよい。
"""
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.axis import ChartLines
from openpyxl.utils import get_column_letter

CHART_WIDTH_CM = 18
CHART_HEIGHT_CM = 20
CHART_GAP_COLUMNS = 14  # 横に並べるグラフ同士の間隔(列数)


def add_feature_importance_charts(worksheet, importances, targets, anchor_start_col):
    """targetsで指定した列について、特徴量ごとの重要度を示す横棒グラフ(ヒストグラム)を、
    重要度が高い順に上から並ぶように作る。

    importances: pandas.DataFrame(index=特徴量名, columns=ターゲット名)。元のfeature_importance
    シート(A列=特徴量名、B列以降=ターゲットごとの重要度、元のFEATURES順)とは別に、ターゲットごとに
    重要度の高い順へ並べ替えた表をこの関数の中で新しく書き出し、そこからグラフを作る
    (3つのターゲットを同じ特徴量の並び1つで共有しているシートでは、ターゲットごとに違う順番で
    並べ替えることができないため)。
    """
    anchor_col = anchor_start_col
    for target in targets:
        if target not in importances.columns:
            continue
        sorted_values = importances[target].sort_values(ascending=False)
        feature_col, value_col = anchor_col, anchor_col + 1

        worksheet.cell(row=1, column=feature_col, value='特徴量')
        worksheet.cell(row=1, column=value_col, value=target)
        for i, (feature, value) in enumerate(sorted_values.items()):
            r = i + 2
            worksheet.cell(row=r, column=feature_col, value=feature)
            worksheet.cell(row=r, column=value_col, value=float(value))
        last_row = len(sorted_values) + 1

        chart = BarChart()
        chart.type = 'bar'  # 特徴量名を見やすくするため横棒にする
        chart.title = f'{target} 特徴量重要度'
        chart.legend = None
        chart.width = CHART_WIDTH_CM
        chart.height = CHART_HEIGHT_CM
        # 値の目盛り(数値軸の目盛り線・ラベル)を明示的に表示する。
        chart.x_axis.delete = False
        chart.y_axis.delete = False
        chart.y_axis.majorGridlines = ChartLines()
        # 横棒グラフは既定で先頭のカテゴリが一番下に来るため、重要度が高い項目(先頭行)が
        # 一番上に表示されるよう、カテゴリ軸(x_axis)の向きを反転させる。
        chart.x_axis.scaling.orientation = 'maxMin'

        data = Reference(worksheet, min_col=value_col, min_row=1, max_row=last_row)
        cats = Reference(worksheet, min_col=feature_col, min_row=2, max_row=last_row)
        chart.add_data(data, titles_from_data=True)
        chart.set_categories(cats)
        worksheet.add_chart(chart, f'{get_column_letter(anchor_col + 4)}1')
        anchor_col += CHART_GAP_COLUMNS
