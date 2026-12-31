---
layout: default
title: "Start Date Risk Analyzer"
grand_parent: 日本語
parent: スキルガイド
nav_order: 114
lang_peer: /en/skills/start-date-risk-analyzer/
permalink: /ja/skills/start-date-risk-analyzer/
generated: false
---

# Start Date Risk Analyzer
{: .no_toc }

どの月に始めると、最初の1年で損失が出たでしょうか。開始月ごとに損益を比べ、元本を割ってから回復するまでの日数を測ります。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/start-date-risk-analyzer.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/start-date-risk-analyzer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

架空の例では、既存戦略の運用履歴をある日から1年間切り出すと、損益はプラス1.9%でした。同じ日に現金だけで始めた新規口座はマイナス6%です。既存戦略は保有中のポジションが値を戻しました。新規口座は現金のまま約定がなく、月額費用を12回支払いました。

| モード | 測定するもの | 必要な記録 |
|---|---|---|
| `existing_history` | 開始時点ですでに保有していたポジションを含む、既存戦略のその後の成績 | 入出金の影響を除いた一連の運用履歴 |
| `new_account` | 開始時点から新規口座で実際に保有・売買できたと想定する場合の成績 | 初期資金、開始時の保有状況、資金調達・執行条件を明示し、開始日ごとに独立にシミュレーションした記録 |

保存済みの記録をオフラインで分析します。既存の資産曲線を初期資金に合わせて拡大・縮小するだけでは、新規口座の成績は再現できません。売買の推奨や発注は行いません。

## 2. 前提条件

Python 3.9 以降の標準ライブラリで動作します。ローカルのマニフェストに観測カレンダー、集計基準日（`as_of`）、開始日、観測月数、通貨、初期資金、費用の徴収日を指定します。各CSVにはSHA-256のハッシュ値を用意し、数値列は純資産額の `nav` か小数表示の純リターン `net_return` のどちらか一つを選びます。入出金の影響は事前に除いてください。

## 3. クイックスタート

リポジトリのルートから実行します。出力先には毎回新しいフォルダを指定してください。

<!-- exec: offline -->
```bash
python3 skills/start-date-risk-analyzer/scripts/start_date_risk.py \
  --manifest skills/start-date-risk-analyzer/assets/example/manifest.json \
  --output-dir reports/start-date-demo
```

「開始月別に3、6、12か月後の損益を比較してください。元本を割った口座と、回復までの日数も知りたいです。両方の成績がそろう開始日も教えてください」と依頼してみてください。

## 4. 仕組み

1. 開始日の引け時点を元本の基準とし、次の区間からリターンを反映します。架空例は月末ごとに観測するため、2019年2月末に始めた場合、1年後は2020年2月29日です。
2. 各区間のリターンを残高に反映した後、固定費が未計上なら徴収日に差し引きます。開始日当日の費用は差し引きません。
3. 各期間の費用控除後リターンと、元本を含む過去の最高残高からの最大下落率を求めます。回復日数は初めて元本を下回った引けから、再び元本以上となった最初の引けまでの暦日数です。
4. 各期間の数値はその終了時点で確定します。終了後に元本を回復しても、変わるのは集計基準日までの回復状況です。

## 5. 使用例

初期資金1,000ドル、毎月の固定費5ドル、集計基準日2020年3月31日の架空例です。

| 開始日 | 既存戦略の12か月損益 | 新規口座の12か月損益 | 同じ開始日で比較可能か |
|---|---:|---:|---|
| 2019年1月31日 | +1.9% | −6.0% | はい |
| 2019年2月28日 | +14.0% | +4.0% | はい |
| 2019年3月31日 | −6.0% | 再現記録なし | いいえ |
| 2020年2月29日 | 期間未了 | 期間未了 | いいえ |

2019年1月末に始めた既存戦略では、2月に10%下落し、費用を引くと895ドルになります。3月は20%上昇し、費用を引いた残高は1,069ドルです。最大ドローダウンは10.5%、元本回復まで31日です。3、6、12か月後の残高は順に1,064ドル、1,049ドル、1,019ドルです。

同じ1月末に開始し、現金のままだった新規口座では12回の固定費が計60ドルになります。他の条件を変えずに初期資金を2,000ドルにした場合、固定費による損失率は6%から3%に下がります。

## 6. 出力の読み方

比較の概要は `report.md`、個々の数値は `report.json` で確認できます。

| JSONの項目 | 確認する内容 |
|---|---|
| `scenarios[].windows` | 開始日、観測月数、観測状況、純リターン、最大ドローダウン、元本回復日 |
| `scenarios[].summary` | 観測を完了した開始月のうち損失が出た月の割合、最悪値、中央値、除外件数 |
| `scenarios[].through_cutoff` | 初めて元本を割ってから一度も回復していない口座と、集計基準日時点で元本割れしている口座 |
| `comparisons[].eligible_starts` | 同じ観測月数で両方の成績がそろう開始日 |

既存戦略で最初の1年が赤字だったのは、観測を完了した3件中1件です。新規口座の記録がない3月を外し、共通の開始日だけで比べると、既存戦略は2件中0件、新規口座は2件中1件が赤字です。

## 7. 解釈のポイント

- 開始月が1か月違うだけなら、最初の1年の大半は重複します。各開始月を独立な試行として扱い、赤字の割合から将来の損失確率を推定することはできません。
- いったん元本を回復した後、再び元本を割ることがあります。回復履歴と現在の残高を両方確認します。
- 架空例の観測は月末のみです。月中の下落と回復は捉えられないので、日次で調べる場合は全取引日のカレンダーと対応する記録を用意します。

## 8. 他のスキルとの連携

[Strategy Portfolio Analyzer]({{ '/ja/skills/strategy-portfolio-analyzer/' | relative_url }}) の結果を既存戦略として調べるには、一つの `scenarios/<id>_nav.csv` を使います。先頭行の日付を `anchor` に、`nav` を `value_column` に指定します。ほかの数値列は集計に使いません。ハッシュ値はCSV全体から求めてください。純資産額に反映済みの費用はそのままにし、未計上の費用だけを追加します。新規口座の評価には開始日ごとの独立した再現記録が必要です。

## 9. トラブルシューティング

| 状況 | 対応 |
|---|---|
| `incomplete` | 観測期間が満了するまで待ちます。途中経過は勝ちにも負けにも数えません。 |
| `missing_replay` | その開始日の独立した再現記録を用意するか、比較対象から外れたことを明示します。 |
| `missing_data` | カレンダーと元の記録を照合します。欠けたリターンをゼロで埋めないでください。 |
| 費用の影響が想定と異なる | 通貨、徴収日、`fixed_fee.included` を確認します。指定した固定費が入力に含まれている場合のみ `true` にします。 |

## 10. 仕様と入力例

`--manifest` でローカルの入力JSON、`--output-dir` でレポート2点を保存する新しいフォルダを指定します。実際の運用履歴と出力は非公開で管理してください。

[入力仕様と計算方法](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/start-date-risk-analyzer/references/contract.md) · [架空の入力例](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/start-date-risk-analyzer/assets/example) · [手計算による確認値](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/start-date-risk-analyzer/assets/example/expected.json)
