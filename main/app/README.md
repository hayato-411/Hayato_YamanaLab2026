# main/app — 実験アプリのデータと旧データ、両方の機械学習パイプライン

このフォルダは、実験アプリ(`testapp` + `backend`)が出力する新データと、
研究室の旧データ(`main/{first,third}/`)の両方を検証できるようにしたものである。
ラベルの種類が違うため、学習・評価は別のスクリプトに分けている。

| | 新データ | 旧データ |
|---|---|---|
| 入力 | `data/<被験者>/{basic,gaze,stroke,questionnaire}/` | `modified_data/{first,third}_annotation_features.json` |
| ラベル | 認知負荷アンケート(ICL/ECL/GCL、1〜7点の平均) | 解法の状態(3クラス、アノテーション由来) |
| 特徴量を作る | [features.py](features.py) | [legacy_features.py](legacy_features.py)(旧スクリプトが事前計算済み) |
| 学習・評価 | [train.py](train.py) | [train_legacy.py](train_legacy.py) |

## 実行方法

```bash
# 新データ(認知負荷の高/低を分類)
.venv-ml/bin/python main/app/train.py

# 旧データ(解法の状態を分類)
.venv-ml/bin/python main/app/train_legacy.py
```

出力は両方とも `main/app/output/` に入る(`accuracy.csv` / `accuracy_legacy.csv` など)。

## 新旧で比較できる特徴量は7個だけ

旧データにはペンの筆圧・瞳孔径・注視領域(AOI)などがあるが、新データは(下記の対応より前は)
無かった(または実質値が取れていない)。そのため、新旧で同じ定義で計算できるのは、
ペンの動きから作る次の7個だけである。

- `v_std` / `v_mean` / `v_max` — ペン速度(px/s)
- `t_std` / `t_mean` / `t_max` — ペンを離してから次に置くまでの時間(s)
- `eraser_ratio` — 消しゴム操作の割合

比較できない理由は次のとおり。

- **視線(`l_var`・サッケード・フィクセーション・まばたき)**: 旧データの値は、旧スクリプトの
  前処理(`modifiedGaze`)が作ったもので、そのコードがこのフォルダに無く再現できない。
- **瞳孔径(`l_p_*`、`l_p_var_*`)とAOI(`aoi_*`)**: 下記「瞳孔径・AOIを記録できるようにした」の対応後に
  記録したデータであれば新データでも計算できるが、旧データの前処理・画面レイアウトとは異なるため、
  値として旧データの行と比較することはできない(列を埋めるためのもの)。
- **筆圧(`p_*`、`pv_*`)**: `data/Endo`・`data/hayadata`(記録時にWacom筆圧ドライバー未導入、または
  筆圧非対応の入力機器)は筆圧が0か0.5の2値しか無く比較に使えなかった。現在の`data/`以下の各被験者
  (`1X23D026`、`endo`など)は筆圧対応のペン・ドライバーで記録されており、連続値が取れている。
- **`pover_num`、`var_0`、`var_1`**: 新データはイベント種別(`pointerover`→`hover`)や取得頻度、
  キャンバス構成(`canvasId`、レイアウト)が違うため、同じ定義で計算しても値が一致しない。
- **`a_*`、`dist_std_mean`、`dist_std_max`**: 旧データでは名前どおりの値になっていない。
  `main/first/1_generate_data.py` の502行目・540行目で変数 `a` と `distance` を後から上書きしているため、
  `a_*` は実際には `aoi_a`(視線のAOI比率)と同じ値(98.8%が一致)、`dist_std_mean`/`dist_std_max` は
  最後のペン座標の原点からの距離になっている。再現しようがないバグなので使わない。

## 瞳孔径・AOIを記録できるようにした

実験アプリのデータには、もともと瞳孔径とAOI(どの領域を見ていたか)の記録が無かった。次の対応で、
今後の記録には含まれるようにした。

- [backend/main.py](../../backend/main.py): Tobiiの視線コールバックに含まれる瞳孔径
  (`left_pupil_diameter`・`right_pupil_diameter`とその有効フラグ)を、視線CSVの列
  (`left_pupil`、`left_pupil_valid`、`right_pupil`、`right_pupil_valid`)として追加で保存する。
- [testapp/pages/question/\[number\].tsx](../../testapp/pages/question/%5Bnumber%5D.tsx):
  画面内の各領域(問題文・計算欄・図・解答欄・下書き欄・ヘッダー)の位置とサイズ
  (ブラウザのビューポート座標系)を、レイアウトが確定した直後とサイズが変わるたびに
  `'layout'` イベントとしてストロークデータに記録する(`testapp/components/canvas.tsx` の
  `recordUiEvent` を使う、既存の undo/redo/toolchange と同じ仕組み)。
- [features.py](features.py) の `load_gaze()`: 視線CSVに瞳孔径の列があれば読み込む(無ければ
  今までどおり全行NaN)。
- [features_as_old.py](features_as_old.py) の `gaze_features_old()`・`aoi_features()`: 瞳孔径
  (`l_p_*`、`l_p_var_*`、左目のみ。`modifyData.py`と同じ)と、`'layout'` イベントを使って視線点を
  領域判定した割合(`aoi_a`=解答欄、`aoi_q`=問題文、`aoi_d`=計算欄・図)を計算する。

**このフォルダの `data/Endo`、`data/hayadata` はこの対応より前に記録したデータなので、
瞳孔径の列も `'layout'` イベントも無く、`l_p_*`・`l_p_var_*`・`aoi_*` の9列は今までどおり 0.0
のままになる。** 実際に値が入るのは、この対応を反映したアプリで新しく記録した場合のみ。
各スクリプトの出力には「瞳孔径・AOIが実際に記録されていた行数」を表示するので、
それで確認できる。

なお、AOI判定はTobiiの正規化座標(0〜1)を、物理ディスプレイ(`features.py`のSCREEN_W/SCREEN_H、
1920x1080)基準でピクセルに直したうえで、画面上端にあるブラウザUI(タブ・アドレスバー等)の高さ
(`SCREEN_H - layout.viewport.height`)をオフセットとして引き、`'layout'`イベントが記録した
実際のビューポート座標に合わせている。実験はChromeのウィンドウ最大化表示(完全フルスクリーンでは
ない)で行っており、実測でもviewportの高さは958px/902pxと1080pxより120〜178px低いことを
全43人・430問で確認済み。オフセットより上(ブラウザUIにかかる部分)の視線はAOI判定の対象外
(分母にも含めない)として扱う。

`train_legacy.py --features all` を付けると、旧データの全50特徴量(上記のバグを含む)で評価できる。
新データとの比較はできないが、旧スクリプトの結果を再現・確認する用途には使える。

## 新旧を1つの表に統合する([merge_features.py](merge_features.py))

旧データ(50特徴量)と新データ(25特徴量)を、共通の7特徴量を1列にまとめて68列(50+25-7)に
統合した表を作る。名前は同じだが定義が違う `dist_std` は、新データ側を `dist_jump_std` 等に
改名してから合わせている(そのままでは別々の特徴量が1列に混ざってしまうため)。

```bash
.venv-ml/bin/python main/app/merge_features.py                  # 旧データのみ列はNaN(既定)
.venv-ml/bin/python main/app/merge_features.py --approximate-old  # 43列を近似計算で埋める
```

出力は `main/app/output/merged_features.csv`。既定では、新データの行の「旧データのみ」列
(43個)はNaNのまま(旧データの生イベントが無く計算できない)。`--approximate-old` を付けると、
その43個を [features_as_old.py](features_as_old.py) の近似計算で埋める。うち瞳孔径・AOIの9個は、
上記「瞳孔径・AOIを記録できるようにした」の対応後に記録したデータなら実際の値になるが、
それ以外は旧データと同じ前処理・閾値ではないため、値として旧データの行と比較することはできない。

## 68特徴量・3クラス(高/中/低)で学習・評価する([train_full.py](train_full.py))

実験アプリのデータ(旧データは使わない)だけから68特徴量(上記の `merge_features.py
--approximate-old` と同じもの)を抽出し、認知負荷(ICL/ECL/GCL)を
高(7〜9)/中(4〜6)/低(1〜3)の3クラスに分けて学習・評価する。

```bash
.venv-ml/bin/python main/app/train_full.py
```

評価方法・出力の構成は [train.py](train.py)(25特徴量・高/低の2クラス)と同じで、
問題ごとに除く(LOQO)・被験者ごとに除く(LOUO)の2通りを行う。出力は
`accuracy_68.csv`、`question_predictions_68.csv`、`feature_importance_68.csv`、
`features_68.csv`、`rf_full_{ICL,ECL,GCL}.joblib`(train.pyの出力とは別名)。

3クラスに分けると1クラスあたりの問題数がさらに減る(2人20問題を3クラスに分けるため)ため、
train.py の2クラス分類より精度は低く、基準(多数派)を下回ることが多い。参考値としてのみ扱うこと。

## 25特徴量・3クラス(高/中/低)で学習・評価する([train_3class.py](train_3class.py))

train.py と同じ25特徴量(新データ専用、旧データの近似は使わない)で、train_full.py と同じ
高(7〜9)/中(4〜6)/低(1〜3)の3クラス分類をする。train.py との違いはラベルの分け方だけ。

```bash
.venv-ml/bin/python main/app/train_3class.py
```

3クラスの評価ロジック(交差検証、問題単位への集約、多数派基準)は [multiclass_eval.py](multiclass_eval.py)
にまとめてあり、train_full.py と train_3class.py の両方がこれを使う(特徴量の列だけが違う)。
出力は `accuracy_25_3class.csv`、`question_predictions_25_3class.csv`、
`feature_importance_25_3class.csv`、`rf_3class_{ICL,ECL,GCL}.joblib`。

## 旧データ風の生成・評価スクリプト(1_generate_68data.py / 2_evaluation_binary.py / 2_evaluation_3class.py)

`main/{first,third}/1_generate_data.py`・`2_evaluation.py` と同じ、「特徴量をファイルに保存する
生成スクリプト」と「保存済みファイルを読んで学習・評価するスクリプト」を分けた構成。
名前が `main/first/1_generate_data.py`・`main/third/1_generate_data.py`(旧データ版)と
かぶらないよう、新データ版は `1_generate_68data.py` にしている。
中身の計算は features.py・features_as_old.py・merge_features.py を呼び出しているだけで、
train_full.py・2_evaluation_3class.py は同じデータ・同じロジックのため、結果は完全に一致する
(実行して確認済み)。

```bash
# ① 68特徴量を計算してファイルに保存する(モデルの学習はしない)
.venv-ml/bin/python main/app/1_generate_68data.py

# ② 保存したファイルを読み込み、高/低の2クラスで学習・評価する
.venv-ml/bin/python main/app/2_evaluation_binary.py

# ③ 保存したファイルを読み込み、高/中/低の3クラスで学習・評価する
.venv-ml/bin/python main/app/2_evaluation_3class.py
```

①の出力は `new_annotation_features.json`(`modified_data/*.json` と同じ、行のリスト形式)・
`new_annotation_features.csv`。②・③の評価ロジックは、共通モジュール
[binary_eval.py](binary_eval.py)(2クラス版、train.py と共通)・
[multiclass_eval.py](multiclass_eval.py)(3クラス版)にまとめてある。
評価方法は他のスクリプトと同じLOQO・LOUOで、旧スクリプトの単純な5分割KFold
(窓をシャッフルするだけで、同じ問題の窓が学習・テストに混ざってしまう)は使っていない。
出力は `accuracy_new68_binary.csv`・`accuracy_new68_3class.csv` など、`new68` を付けた名前。

**68特徴量・2クラスの組み合わせは、このスクリプトで初めて作った。** 他の3通り
(旧データ、新25特徴量×2クラス/3クラス、新68特徴量×3クラス)はそれぞれ
train_legacy.py・train.py・train_3class.py・train_full.py で既に評価済み。

## 第2版:右目のデータを使い、一部の特徴量を入れ替えた64特徴量(features_v2.py)

右目のデータを追加し、特徴量を見直した版。アンケートは現在1〜7点評価
([testapp/util/cognitiveLoad.ts](../../testapp/util/cognitiveLoad.ts)の`SCALE_MIN`・`SCALE_MAX`)。

- [features.py](features.py)の`load_gaze()`・`_gaze_kinematics()`を拡張し、右目の瞳孔径(`r_p`)
  と、片目だけの視線速度(`l_x,l_y`または`r_x,r_y`のみ)を計算できるようにした。
- [features_v2.py](features_v2.py): 64特徴量を抽出する。features.py・features_as_old.pyが
  すでに計算している値を再利用しつつ、次の9列を新しく追加し、13列を除外した。
    - 追加: `r_var_ave/sd/max`(右目の視線速度)、`r_p_ave/sd/max`(右目の瞳孔径)、
      `r_p_var_ave/sd/max`(右目の瞳孔径の変化速度)
    - 再定義: `l_var_*`を左目だけの速度に、`l_r_diff_*`を本来の定義(左右の瞳孔径の差の比率、
      `modifyData.py`と同じ)に直した(以前は右目の瞳孔径が記録されておらず、別の量で近似していた)
    - 除外: `sac_num`、`fix_ave`・`fix_sd`、`blink_num`・`blink_ave`、`pover_num`、`pos_var`、
      `dist_jump_std/mean/max`、`gaze_v_mean/std/p90`(計13列)
### 評価(第3版、v3)

64特徴量を使い、認知負荷(ICL/ECL/GCL/ME)を次の4通りで評価する。共通処理は
[eval_v3_common.py](score_prediction/eval_v3_common.py)にまとめてある。

- [3_evaluation_binary_v3.py](3_evaluation_binary_v3.py): 平均点が5点以上を「高」、未満を「低」とする2値分類。
  基準は学習側の多数派。
- [3_evaluation_regression_v3.py](score_prediction/3_evaluation_regression_v3.py): 点数そのものを回帰で予測する。
  基準は学習データの平均点。評価指標はMAE。
- [3_evaluation_relative_binary_v3.py](score_prediction/3_evaluation_relative_binary_v3.py): 被験者内で相対化した2値分類。
  回帰の予測値と実際の点数を、`--mode zscore`なら被験者ごとにz-score化、`--mode meandiff`なら
  被験者自身の平均点との差にして、0以上を「高」とする。基準は全体の多数派。
- [3_evaluation_relative_regression_v3.py](score_prediction/3_evaluation_relative_regression_v3.py): 被験者内で相対化した
  点数(`--mode meandiff`なら被験者自身の平均点との差、`--mode zscore`なら被験者ごとのz-score)を、
  直接回帰で予測する。基準は学習データの相対値の平均(実質0)。評価指標はMAE。

すべての評価に共通する設定:

- **特徴量の標準化**: 特徴量を被験者ごとにz-score化する(その被験者の全問題の平均・標準偏差を使う)。
  点数(正解)は使わないため、テスト被験者の特徴量を標準化に使ってもリークにはならない
  (実運用では、最初に数問解いてもらって個人の基準を取るキャリブレーションに相当する)。
- **評価方法**: LOUO(被験者ごとに除く)のみ。LOQOは行わない。
- **特徴量の組み合わせ**: 「視線のみ」(39個)・「ストロークのみ」(25個)・「両方」(64個)を比較する。
- **モデル**: ランダムフォレストとXGBoost。結果は別シート(`結果_RF`・`結果_XGBoost`)に出す。
- **有意差の検定**: 基準との差(正解率、回帰ではMAE)を、被験者単位のクラスタ・ブートストラップ
  (対応あり、10,000回)で検定する。95%CIが0をまたがなければ「有意に良い/悪い」とする。

```bash
.venv-ml/bin/python main/app/features_v2.py                  # 特徴量だけを確認する場合(features_v2.csvを出力)
.venv-ml/bin/python main/app/3_evaluation_binary_v3.py
.venv-ml/bin/python main/app/score_prediction/3_evaluation_regression_v3.py
.venv-ml/bin/python main/app/score_prediction/3_evaluation_relative_binary_v3.py --mode zscore
.venv-ml/bin/python main/app/score_prediction/3_evaluation_relative_binary_v3.py --mode meandiff
.venv-ml/bin/python main/app/score_prediction/3_evaluation_relative_regression_v3.py --mode meandiff
.venv-ml/bin/python main/app/score_prediction/3_evaluation_relative_regression_v3.py --mode zscore
```

出力は`score_prediction/output/<特徴量数>features/evaluation_v3_{binary,regression,zscore_binary,meandiff_binary,meandiff_regression,zscore_regression}.xlsx`
(シート: `結果_RF`・`結果_XGBoost`・`question_predictions`・`importance_RF`・`importance_XGBoost`)と、
全データで学習したモデル同じフォルダの`{rf,xgboost}_v3_*.joblib`(「両方」の特徴量、標準化済みの入力を前提)。
XGBoostを使うには、.venv-mlに`xgboost`、Macでは`brew install libomp`が必要。

**筆圧について**: `testapp/util/drawing.ts`は元から`event.pressure`(ブラウザのPointer
Events APIが返す、0〜1の連続値)をそのまま記録しており、コード側で2値に制限している箇所はない。
`data/Endo`・`data/hayadata`の筆圧が0か0.5しかないのは、記録時の入力機器(マウス、または
筆圧非対応のペン)がブラウザに連続値を渡していなかったため(README-Mac.mdに記載のWacom
筆圧ドライバー未導入と同じ原因)。アプリ側の修正は不要で、筆圧を連続値で取得するには、
記録時に筆圧対応のペン・ドライバーを使う必要がある。

## フォルダ構成

- `score_prediction/`: アンケートの点数を回帰・分類で予測する評価のコードと出力。
- `pairwise/`: 本人内ペアワイズ学習の評価のコードと出力。
    - `4_evaluation_behavior.py`: 行動のみ(ペア正解率、一致・逆転ペア、本人内スコア差)。
    - `4_evaluation_mean_behavior.py`: 問題の平均+行動(ペア正解率、本人内スコア差)。
    - `pairwise_common.py`: 上の2つの共通部分。`4_sensitivity_pairwise.py`: 感度分析。
- このフォルダ直下: 両方で使う特徴量の抽出コードなど。

```bash
.venv-ml/bin/python main/app/pairwise/4_evaluation_behavior.py
.venv-ml/bin/python main/app/pairwise/4_evaluation_mean_behavior.py
```
