---
layout: default
title: "Relative Strength Ranker"
grand_parent: 日本語
parent: スキルガイド
nav_order: 79
lang_peer: /en/skills/relative-strength-ranker/
permalink: /ja/skills/relative-strength-ranker/
generated: false
---

# Relative Strength Ranker
{: .no_toc }

明示した米国株ユニバースを、比較可能な調整済み価格と実際の横断パーセンタイルで順位付けします。データの取得範囲と除外理由を確認したうえで、ウォッチリスト用のフィルターを適用します。
{: .fs-6 .fw-300 }

<span class="badge badge-free">計算はAPI不要</span>
<span class="badge badge-optional">FMP任意</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/relative-strength-ranker.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/relative-strength-ranker){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

このスキルは、「指定した比較対象全体の中で、どの銘柄の値動きが強かったか」を調べます。母集団の定義、データ取得、順位計算、最終的な表示銘柄の選択を、それぞれ確認できる形に分けています。

既定の設定は、現在のS&P 500構成銘柄をSPYと比較し、約3・6・9・12か月の株式分割調整済み価格リターンに40%・20%・20%・20%の重みを付ける方式です。表示件数は上位20銘柄ですが、JSONとCSVには順位計算できた全銘柄を残します。

現在のNasdaq-100、データ提供元が定義する米国取引所上場銘柄、完全なカスタムリストにも対応します。まず有効な全銘柄の順位を計算し、その後にパーセンタイル、価格、トレンド、高値からの距離などの表示フィルターを適用します。フィルター後も元の母集団における順位とパーセンタイルを保持します。

**ここでいうRSは価格パフォーマンスの相対的な強さです。** RSI、IBD公式RS Rating、利益が出る確率、リスク調整済みアルファではありません。上位銘柄でも、価格が下落していたり、ベンチマークを下回っていたりする場合があります。

---

## 2. 前提条件

### 実行環境と入力

- Python 3.9以降。付属する実行スクリプトは標準ライブラリを使用します。
- 比較したい銘柄の完全なリストと、各銘柄・ベンチマークの日次調整済み価格。
- 既定のweighted方式では、同じベンチマーク営業日に対応する253本の正の有限終値が必要です。3mは64本、6mは127本、12mは253本を必要とします。
- 確認済みの価格調整基準。未調整価格の列名を`close`に変更しても、価格は調整されません。
- 実行ごとの新しい出力ディレクトリ。以下のコマンドはすべて**リポジトリのルート**から実行します。

スタンドアロンの取得スクリプトには、HTTPS接続と`America/New_York`のタイムゾーンデータベースも必要です。開発時はリポジトリの共通環境を使いますが、スキルを実行するだけならpytestは不要です。

### 独立した3つのデータ入力経路

| 経路 | 必要なもの | ローカルで実行する処理 |
|---|---|---|
| 保存済みスナップショット・正規化したユーザーデータ | 入力スキーマに従うJSONと、確認済みの銘柄構成・日付・価格調整基準 | `rank_rs.py`。ネットワークとAPIキーは不要 |
| スタンドアロンFMP API | 環境変数`FMP_API_KEY`と、利用するFMPエンドポイントのアクセス権。`sp500`・`nasdaq100`の構成銘柄エンドポイントと、`us-stocks`が使うcompany screenerは、FMPの有料プランが必要な場合があります（Basicキーでは HTTP 402/403）。`--symbols`で銘柄リストを渡せば、これらを使わずに済みます | `fetch_fmp.py`でスナップショットを作成し、`rank_rs.py`で順位計算 |
| 利用可能なFMP MCP・市場データコネクター | コネクターへのアクセスと、その時点のツール仕様 | アシスタントが同じスキーマのスナップショットを作成し、`rank_rs.py`で順位計算 |

コネクターを利用できても、スタンドアロン用のAPIキーが設定済みとは限りません。逆も同様です。認証情報をチャット、コマンド引数、スナップショット、レポートに含めないでください。

MCP経由では、対象銘柄を最後まで列挙し、ベンチマークと全構成銘柄を適切な件数のバッチで取得します。完全な応答を保存し、取得失敗は機密情報を除いた`fetch_errors`として記録します。ツールの成功応答だけでは、必要な履歴や列挙の完全性は確認できません。専用の「MCP取得」CLIコマンドは付属していません。

---

## 3. クイックスタート

依頼例：

> S&P 500全体をSPY比のRSで順位付けし、上位20銘柄を見せて。全順位を保存して、除外銘柄の理由も説明して。

認証情報なしで動作を確認するには、次のデモを実行します。

```bash
python3 skills/relative-strength-ranker/scripts/make_demo.py \
  --output reports/rs-demo/snapshot.json

python3 skills/relative-strength-ranker/scripts/rank_rs.py \
  --input reports/rs-demo/snapshot.json \
  --output-dir reports/rs-demo/ranking \
  --top 20
```

24の架空銘柄と架空ベンチマークの**合成デモデータ**を生成します。平日を並べた日付は、実際の取引所営業日カレンダーではありません。現在の市場ランキングとして提示しないでください。

`reports/rs-demo/ranking/rs_report.md`を開き、`rs_ranking.json`で母集団全体、設定、取得範囲を確認します。繰り返し実行するときは、別の実行ディレクトリを使います。

---

## 4. 仕組み

### 銘柄リストと評価日を固定する

価格をダウンロードする前に`universe.symbols`を保存します。後で取得に失敗した銘柄もリストに残します。`universe.complete`は、要求された母集団を最後まで列挙できたかを示し、全価格履歴を取得できたという意味ではありません。

共通の営業日列には、ベンチマークの日付を使います。`as_of`はベンチマーク履歴に存在する必要があります。順位計算する各銘柄は、選択方式に必要な全日付について有効な終値を持つ必要があります。欠損日、無効価格、調整基準の混在、履歴不足は明示的な除外理由になります。ゼロリターンで埋めたり、重みを減らして扱ったりしません。

FMP取得スクリプトは、指定された暦日の上限から、返却された直近の確定済みベンチマーク営業日を選びます。米国東部時間17:00前は、保守的な日足確定ルールにより当日足を除外します。計算エンジンには正規化済みの有効営業日を渡し、エンジン側で自動的に過去の日付へ戻すことはありません。ベンチマーク自身の営業日データも完全である必要があります。エンジンは、ベンチマーク側の欠損営業日をすべて検知できるわけではありません。

### 比較可能なリターンを計算する

銘柄`i`、評価営業日`t`、期間`h`について、次のように計算します。

```text
R(i,h) = 100 * (P(i,t) / P(i,t-h) - 1)
E(i,h) = R(i,h) - R(benchmark,h)

weighted_return_pct = 0.40*R63 + 0.20*R126 + 0.20*R189 + 0.20*R252
weighted_excess_pp  = 0.40*E63 + 0.20*E126 + 0.20*E189 + 0.20*E252
```

各期間は重複しており、暦月の同日比較ではなく、取引営業日の間隔を使います。この重みは直近のパフォーマンスを強調する研究上の設定であり、収益性を最適化したという主張ではありません。

超過分の単位は**パーセントポイント**です。銘柄の20%リターンからベンチマークの10%リターンを引くと、10パーセントポイントになります。ロング・ショートの価格比取引の収益率ではありません。

既定の`split_adjusted`は配当を含みません。`total_return`では、全銘柄とベンチマークに一貫した株式分割・配当調整済み系列が必要です。これは提供元の計算方法によるトータルリターンの近似系列であり、その計算基準を記録に残します。

### 実際の母集団内順位を付ける

有効銘柄を`weighted_return_pct`の降順で並べます。スコアを小数点以下10桁に丸めて同順位を判定します。同順位には`1, 1, 3`のように、同順位の次の順位を飛ばす方式（競技順位）で順位を付け、表示上はティッカーのアルファベット順で順序を固定します。

`N > 1`の場合、同順位グループが占める昇順位置の平均を`ascending_midrank`として計算します。

```text
rs_percentile = 100 * (ascending_midrank - 1) / (N - 1)
```

単独の最上位は100、単独の最下位は0です。全銘柄が同じスコアなら50になります。有効銘柄が1つだけの場合は`null`です。小さな母集団はその件数を開示し、パーセンタイルに人為的な上限を設けません。

全銘柄から同じベンチマークリターンを引いても、順位は変わりません。日付、重み、対象適格性が同一なら、SPYからQQQへ変更しても横断順位は同じで、超過リターンと超過分フィルターが変わります。ベンチマークの日付列が異なる場合は、適格銘柄が変わる可能性があります。

### 順位計算の後でフィルターする

任意のフィルターは、すでに順位を計算した母集団から表示対象を選びます。`--top`は表示件数であり、取得銘柄数の上限ではありません。必要な診断値が欠損している銘柄は、その診断値を使うフィルターを通過しません。

`--min-percentile 90`は90を含みます。ただし同順位や小さい母集団では、ちょうど10%が選ばれるとは限りません。上位件数の制限で同順位グループの一部だけを表示する場合も、完全なJSON・CSVには同じ順位とパーセンタイルを残します。

---

## 5. 使用例

### 例1：現在のS&P 500の上位銘柄

**依頼例：**「現在のS&P 500全体をSPY比で比較し、RS上位20銘柄を見せて」

環境変数`FMP_API_KEY`が設定済みの場合：

```bash
python3 skills/relative-strength-ranker/scripts/fetch_fmp.py \
  --universe sp500 \
  --benchmark SPY \
  --output reports/rs-sp500/snapshot.json

python3 skills/relative-strength-ranker/scripts/rank_rs.py \
  --input reports/rs-sp500/snapshot.json \
  --output-dir reports/rs-sp500/ranking \
  --top 20
```

価格履歴の取得前に構成銘柄を確定します。「母集団全体の上位銘柄」と説明する前に、取得範囲を確認してください。

### 例2：米国取引所上場銘柄の上位200

**依頼例：**「米国上場銘柄全体をRSで順位付けして、上位200銘柄を見せて」

```bash
python3 skills/relative-strength-ranker/scripts/fetch_fmp.py \
  --universe us-stocks \
  --benchmark SPY \
  --workers 2 \
  --output reports/rs-us-top200/snapshot.json

python3 skills/relative-strength-ranker/scripts/rank_rs.py \
  --input reports/rs-us-top200/snapshot.json \
  --output-dir reports/rs-us-top200/ranking \
  --top 200
```

このプリセットは、提供元の非ETF・非ファンド条件を使い、NYSE/NASDAQ/AMEXの取引中銘柄を列挙します。ADRや株式クラスを含み、提供元の分類によっては優先株、ワラントなどが残ることがあります。米国籍企業の普通株だけを独立検証した証券マスターではありません。OTC銘柄、ETF、ファンドはこのプリセットの対象外です。

列挙時には、終端の空ページや同一ページの繰り返しを確認します。ページ数上限などにより完全性を確認できない場合は、その情報を残します。数千銘柄の履歴取得には、相応のAPI利用枠が必要です。上場銘柄の列挙が完全でも、短い履歴や欠損データによって最終結果が部分的になることがあります。

### 例3：完全なカスタムリストをQQQ比の3か月で比較

**依頼例：**「このリストの全銘柄を、過去3か月のQQQ比で比較して」

UTF-8の銘柄リストを用意します。区切りはカンマまたは空白で、`#`コメントも使用できます。

```bash
python3 skills/relative-strength-ranker/scripts/fetch_fmp.py \
  --symbols-file path/to/symbols.txt \
  --universe-name "My complete watchlist" \
  --benchmark QQQ \
  --output reports/rs-custom-qqq/snapshot.json

python3 skills/relative-strength-ranker/scripts/rank_rs.py \
  --input reports/rs-custom-qqq/snapshot.json \
  --output-dir reports/rs-custom-qqq/ranking \
  --method 3m \
  --top 30
```

パーセンタイルは、このカスタムリストの有効銘柄内での位置を表します。市場全体に対するパーセンタイルにはなりません。

### 例4：元の順位を保持したままトレンド候補を抽出

**依頼例：**「S&P 500の順位から、90パーセンタイル以上、SMA200より上、最高終値から15%以内、SPY以上の成績の銘柄を見せて」

例1のスナップショットを準備した後に実行します。

```bash
python3 skills/relative-strength-ranker/scripts/rank_rs.py \
  --input reports/rs-sp500/snapshot.json \
  --output-dir reports/rs-sp500-filtered/ranking \
  --min-percentile 90 \
  --min-excess-pp 0 \
  --min-price 10 \
  --above-sma200 \
  --within-high-pct 15 \
  --top 20
```

この例では、調整済み終値が10以上という条件も加えています。通過銘柄だけでパーセンタイルを再計算しません。高値からの距離は、直近252営業日の**調整済み最高終値**に対して計算し、日中高値は使いません。

### 例5：配当調整済み系列でNasdaq-100を比較

**依頼例：**「現在のNasdaq-100を、配当込みのQQQ比で順位付けして」

```bash
python3 skills/relative-strength-ranker/scripts/fetch_fmp.py \
  --universe nasdaq100 \
  --benchmark QQQ \
  --price-basis total_return \
  --output reports/rs-nasdaq-total-return/snapshot.json

python3 skills/relative-strength-ranker/scripts/rank_rs.py \
  --input reports/rs-nasdaq-total-return/snapshot.json \
  --output-dir reports/rs-nasdaq-total-return/ranking \
  --top 20
```

配当調整済みエンドポイントと`adjClose`フィールドへのアクセスが必要です。この値を取得できない場合、価格のみの`close`で代用することはありません。

---

## 6. 出力の読み方

### ファイル

| ファイル | 内容 |
|---|---|
| `rs_ranking.json` | 全順位、選択銘柄、設定、取得範囲、除外理由、警告、出所を含む構造化結果 |
| `rs_ranking.csv` | 全順位を、元の順位、平坦化した診断値、選択フラグ、比較範囲の列とともに保存 |
| `rs_report.md` | 表示対象と、取得範囲・除外理由の説明をまとめたレポート |
| `watchlist.txt` | 選択銘柄のみを1行1銘柄で保存 |
| `rs_error.json` | CLIが書き込める場合に出力するエラー診断。成功した順位表ではない |

入力スナップショットも一緒に保持してください。実行ごとに新しいディレクトリを使い、終了コードを確認します。前回のファイルが存在していても、今回の実行が成功した証拠にはなりません。4つの出力ファイルを一括で更新する仕組みではなく、異常終了時の整合性も保証しません。

### 主なフィールド

| JSONフィールド | 意味 |
|---|---|
| `status` | 列挙が完全と宣言され、除外銘柄がない場合は`complete`。それ以外は`partial` |
| `as_of`、`benchmark`、`price_basis` | 有効な確定営業日、比較対象、記録された価格調整基準 |
| `coverage.requested` | 重複とベンチマーク自身を除いた銘柄数 |
| `coverage.ranked` / `excluded` | 順位の母集団となった有効銘柄数 / 順位を計算できなかった銘柄数 |
| `coverage.passes_filters` / `displayed` | 表示フィルター通過数 / 上位件数制限後の表示数 |
| `coverage.ranked_pct` | `100 * ranked / requested`。母集団列挙が完全である証明にはならない |
| `coverage.universe_enumeration_complete` | 意図した構成銘柄を最後まで列挙できたか |
| `ranking[].rank` / `rs_percentile` | 元の母集団における降順競技順位 / 0〜100に正規化した中間順位パーセンタイル |
| `weighted_return_pct` / `weighted_excess_pp` | 選択方式による銘柄成績 / ベンチマークとの差（パーセントポイント） |
| `periods.3m`、`6m`、`9m`、`12m` | `intervals`、`return_pct`、`benchmark_return_pct`、`excess_pp`。未使用の期間はデータ不足なら`null` |
| `passes_filters` / `selected` / `failed_filters` | フィルター判定 / 上位表示への採用 / 通過しなかった条件名 |
| `exclusions` / `fetch_errors` | 計算上の除外理由。取得スクリプトがその銘柄の取得失敗を記録していれば、`fetch_error`も入ります。レポートでは「Acquisition error」列に表示します / 機密情報を除いた取得失敗記録 |
| `warnings` / `provenance` | 比較範囲の注意事項と取得記録 |

`diagnostics`には、`sma50`、`sma200`、`above_sma50`、`above_sma200`、`high_52w_close`、`pct_below_52w_high_close`、`avg_volume20`が入ります。SMA判定は「等しい」を含まない、厳密な「より大きい」です。SMAと高値の診断には、対応するベンチマーク営業日に揃った完全な窓が必要です。平均出来高には20個の有効な非負値が必要で、不足する場合は`null`になります。

除外銘柄は、値動きが弱い銘柄という意味ではありません。`partial`は、**取得できて適格だった銘柄の中での暫定順位**であり、完全な母集団の最上位を確定するものではありません。

### 終了コード

順位計算に成功した場合、既定では部分的な結果でも0を返します。順位を付けられた銘柄が1つもない場合は、出力を書き出したうえで標準エラーに`ZERO_RESULT_REASON=no_rankable_stocks`を出し、1を返します。`--require-complete`を指定した場合は、部分的な結果と診断を書き出したうえで2を返します。グローバルな入力不正など、処理されたエラーも2を返します。内容を確認して修正し、新しい出力先で再実行してください。

取得スクリプトは、銘柄ごとの失敗をスナップショットに残しながら0を返すことがあります。取得コマンドの終了コードだけでは完全性を判定できません。

---

## 7. Tips & ベストプラクティス

- 公開前に、対象全銘柄、構成銘柄の日付、価格調整基準、取得時刻、出所の記録を保存します。
- 取得できなかった銘柄をリストに残します。取得率を良く見せるために削除しません。
- 極端な上位銘柄は、価格、株式分割、証券の同一性に不自然な点がないか、別の情報源でも確認します。エンジンが検証するのは構造と計算上の適格性であり、価格異常の自動修復や完全な証券種別判定ではありません。
- ベンチマーク履歴の完全性を確認します。順位計算は、独立した取引所カレンダーの再構築ではなく、渡されたベンチマークの日付に合わせます。
- フィルターや方式を比較するときは、同じ入力スナップショットを保持します。構成銘柄を変えるとパーセンタイルの分母も変わります。
- 後続の自動処理で部分的な結果を拒否するには`--require-complete`を使います。完全な上場銘柄リストにも、253営業日に満たない新規上場銘柄が含まれることがあります。
- API制限に応じて`--workers`を下げます。有限回の再試行はありますが、再開コマンド、永続キャッシュ、失敗銘柄だけを再取得するコマンドはありません。保存済みスナップショットなら、再取得せずに順位を計算できます。
- 現在の構成銘柄と過去価格の組み合わせは、現在構成ベースの研究です。サバイバーシップ・バイアスのないバックテストにはなりません。`--as-of`が変えるのは価格の上限日であり、過去時点の構成銘柄ではありません。
- 順位は候補発見に使います。スコアだけでは、エントリー時期、ポジションサイズ、流動性の下限、取引コスト、ベータ調整、将来収益性は決まりません。

---

## 8. 他スキルとの連携

| 次の分析 | 渡すもの | 境界 |
|---|---|---|
| VCPスクリーニング | `watchlist.txt`の選択銘柄と、保持した全RS JSON | VCP独自のセットアップ条件を適用します。現在のVCPも、全履歴があるスクリーニング済み候補内で実パーセンタイルを計算するため、母集団の分母が異なります。 |
| CANSLIM分析 | 選択銘柄、日付付きリターン、ベンチマーク超過分 | 利益成長などのファンダメンタル条件を追加します。L要素は3・6・12か月の40/30/30重みとスコア帯による推定値であり、このスキルの既定の母集団順位とは異なります。 |
| テクニカルチャート確認 | 銘柄、有効日、SMA・高値の診断 | 価格・出来高構造と執行条件を確認します。高パーセンタイルはエントリーシグナルではありません。 |
| ポジションサイジング | 別途確認したセットアップと定義済みリスク | 売買判断の後でサイズを計算します。この順位計算は注文を生成しません。 |

これらは手動の受け渡しです。`watchlist.txt`が他スキルや登録済みワークフローに自動で取り込まれるわけではありません。VCP/CANSLIMで絞った候補一覧を、市場全体の母集団と呼び替えないでください。

---

## 9. トラブルシューティング

### APIキーがない、またはエンドポイントのアクセス権がない

保存済みスナップショットや利用可能なコネクターを使うか、スタンドアロン用の`FMP_API_KEY`をチャット外で設定します。アクセス権はエンドポイントごとに異なります。Basic（無料）キーでは、構成銘柄エンドポイントとcompany screenerがHTTP 402/403を返すことがあります。その場合は`--symbols`か`--symbols-file`で銘柄リストを渡してください。利用できない場合はその事実を残し、無関係なユニバースや異なる価格基準で代用しません。

### 欠損営業日、新規上場、古い価格がある

取得スクリプトは、出来高の値が不正なら出来高だけを省き、その日の価格は残します。出来高は順位計算に使わないためです。個別銘柄で終値が不正な日は、その日を省き、件数を`provenance.price_rows_dropped`に記録します。その日が計算に必要な期間に入っている場合に限り、銘柄が除外されます。ベンチマークの終値が不正な場合は、営業日の基準が崩れるため、取得全体を止めます。構成銘柄やスクリーナーの結果に不正なシンボルの行があれば、その行を省き、ユニバースを不完全として扱います。

`exclusions`を確認します。代表的な理由は、`insufficient_history:need_253_bars`、`missing_as_of_price`、`missing_required_sessions`で始まる理由（例：`missing_required_sessions:1:first_2026-07-27`）です。不足しているデータを補うか、部分的な結果と明記して提示します。価格の前方補完、欠損リターンのゼロ埋め、新規上場銘柄だけの重み変更は行いません。

### 順位はあるのに表示銘柄がゼロ

`coverage.passes_filters`と、各行の`failed_filters`を確認します。必要な診断値が欠損していると、そのフィルターを通過しません。パーセンタイルが高くても、全銘柄のベンチマーク超過分が負なら、超過分条件で全件除外されることがあります。

### 厳格実行で終了コード2になる

`--require-complete`による部分的な結果の拒否は、意図した自動処理用の判定です。出力は引き続き取得済みの部分集合を説明します。

```bash
python3 skills/relative-strength-ranker/scripts/rank_rs.py \
  --input reports/rs-us-top200/snapshot.json \
  --output-dir reports/rs-us-strict/ranking \
  --top 200 \
  --require-complete
```

グローバルな入力不正であれば、スナップショットを修正し、新しいディレクトリで実行します。以前のレポートがあることを成功の根拠にしないでください。

### 不自然な上位銘柄や想定外の証券が現れる

元の価格履歴、調整基準、コーポレートアクション、証券の同一性を確認します。米国上場銘柄プリセットは、独立監査済みの普通株マスターではありません。自動修正・隔離コマンドもありません。証拠に基づく修正や除外は、別途記録したスナップショットに反映します。

### データ取得が中断した

`--resume`やキャッシュ管理CLIはありません。外部取得で完了している記録を保存し、文書化したスナップショットを再構成または補完してから計算します。スタンドアロン取得スクリプトを繰り返すと、取得処理を開始し直します。

---

## 10. リファレンス

### 順位計算CLI

| オプション | 既定値 | 意味 |
|---|---|---|
| `--input` | 必須 | スナップショットJSON |
| `--output-dir` | 必須 | 新しい結果ディレクトリ |
| `--method` | `weighted` | `weighted`、`3m`、`6m`、`12m` |
| `--top` | `20` | 上位表示件数。全順位は残す |
| `--min-percentile` | なし | 元の母集団パーセンタイルの下限。境界値を含む |
| `--min-excess-pp` | なし | 選択方式によるベンチマーク超過分の下限。境界値を含む |
| `--min-price` | なし | 評価日の調整済み終値の下限。境界値を含む |
| `--above-sma200` | オフ | 終値がSMA200より厳密に高いことを要求 |
| `--within-high-pct` | なし | 直近の調整済み最高終値からの下落率上限 |
| `--require-complete` | オフ | 計算結果が部分的なら2を返す |

### FMP取得CLI

| オプション | 既定値 | 意味 |
|---|---|---|
| `--universe` | `sp500` | `sp500`、`nasdaq100`、`us-stocks` |
| `--symbols` / `--symbols-file` | なし | 明示的な銘柄リスト。相互に、かつ`--universe`と排他的 |
| `--universe-name` | 自動 | カスタムリストの説明用名称 |
| `--benchmark` | `SPY` | 共通営業日列を提供するベンチマーク |
| `--as-of` | 直近の確定日上限 | 暦日の上限。有効なベンチマーク日付は別途記録 |
| `--price-basis` | `split_adjusted` | `split_adjusted`または`total_return` |
| `--output` | 必須 | スナップショット保存先 |
| `--workers` | `4` | 同時リクエスト数。1〜8 |
| `--timeout` | `20` | リクエストごとの秒数。1〜60 |
| `--retries` | `2` | 再試行回数。0〜3 |
| `--page-size` | `1000` | 要求するスクリーナーのページ件数。1〜1000 |
| `--max-pages` | `30` | 取引所ごとのページ数上限。1〜100。上限到達時は列挙未完了 |
| `--max-benchmark-lag-days` | `4` | 上限日から許容する暦日ベースの遅れ。0〜7 |

`make_demo.py`では`--output`が必須です。任意の`--with-exclusions`は、履歴不足1銘柄と営業日欠損1銘柄を合成データに追加します。

更新時には、インストールされたバージョンのヘルプを確認してください。

```bash
python3 skills/relative-strength-ranker/scripts/rank_rs.py --help
python3 skills/relative-strength-ranker/scripts/fetch_fmp.py --help
python3 skills/relative-strength-ranker/scripts/make_demo.py --help
```

### 出所と詳細仕様

- [スキル本体の指示](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/relative-strength-ranker/SKILL.md)
- [入出力スキーマ](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/relative-strength-ranker/references/input-schema.md)
- [計算方式と同順位の扱い](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/relative-strength-ranker/references/methodology.md)
- [データ取得経路](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/relative-strength-ranker/references/data-sources.md)
- [広い母集団のデータ品質確認](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/relative-strength-ranker/references/data-quality.md)
- [FMP EOD仕様](https://site.financialmodelingprep.com/developer/docs/stable/historical-price-eod-full)と[価格調整FAQ](https://site.financialmodelingprep.com/faqs?code=chart)
- [既存VCPのRS計算](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/vcp-screener/scripts/calculators/relative_strength_calculator.py)と[CANSLIMのLeadership計算](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/canslim-screener/scripts/calculators/leadership_calculator.py)
