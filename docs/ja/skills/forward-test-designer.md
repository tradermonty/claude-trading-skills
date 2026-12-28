---
layout: default
title: "Forward Test Designer"
grand_parent: 日本語
parent: スキルガイド
nav_order: 113
lang_peer: /en/skills/forward-test-designer/
permalink: /ja/skills/forward-test-designer/
generated: false
---

# Forward Test Designer
{: .no_toc }

3か月のペーパートレードで十分でしょうか。判断に必要な独立した取引の数を見積もり、結果を見る前に、どの結果ならどう判断するかを決めます。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/forward-test-designer.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/forward-test-designer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

1取引あたりベンチマークを0.5%上回ると期待する戦略があり、取引ごとの損益の標準偏差は4%だとします。誤検出率5%の片側検定で検出力80%を得るには、独立した取引が398件必要です。かかる期間はシグナルの出方で変わります。

| シグナル | 取引数 | 週数 |
|---|---:|---:|
| 独立した取引が週10件 | 398 | 40 |
| 独立した取引が週2件 | 398 | 199 |
| 週10件、3件ずつまとまり、相関0.5 | 798 | 80 |

## 2. 前提条件

Python 3.9 以降、固定した戦略のバージョン、Strategy Research Journal に登録済みのリビジョンが必要です。過去のデータから、取引損益の標準偏差、独立したイベントの数、シグナルの頻度を用意します。標準偏差が不明な場合や、独立したイベントが20件未満の場合、必要件数は表示しません。

## 3. 実行例

<!-- exec: offline -->
```bash
python3 skills/forward-test-designer/scripts/forward_cli.py design \
  --design skills/forward-test-designer/assets/design.json \
  --output-dir reports/forward-plan
```

「シグナルは週に2回ほどです。ペーパートレードをどれだけ続ければ、結果から判断できますか」と質問してみてください。

## 4. 仕組み

1. 保有期間が重なる取引や、同じ値動きによる取引は1つのイベントにまとめます。必要件数はイベント単位で、t検定を前提に計算します。
2. シグナルの頻度と、記録が完全にそろう割合から週数を求めます。
3. 乱数シードを固定したシミュレーションで、効果なし、弱い効果、検出したい効果、過去の推定値の4通りについて、計画した検定を試します。
4. 誤検出率は、中間確認の回数と、同時に検定する戦略の数で割ります。
5. 計画は SHA-256 ハッシュとともに保存します。変更するときは新しいファイルを作り、元の計画のハッシュを記録します。

## 5. サンプルで確認すること

架空の計画では、週10件のシグナルが3件ずつまとまって出ます。記録がそろう割合は95%、確認は2回です。`plan.md` を開きます。

| 項目 | 期待される結果 |
|---|---|
| ステータス | `READY`、`PROSPECTIVE` |
| 必要な量 | 独立したイベント337件、取引1,011件、106週 |
| 標準偏差の95%区間に対応する範囲 | 266〜442件、84〜140週 |
| 効果がない場合の誤検出 | 4,000回のシミュレーションのうち4.4% |
| 検出したい効果を見つけた割合 | 81.0% |
| シグナルが半分の場合 | 計画した終了時点の検出力が50.5%に下がる |

## 6. 結果の読み方

`UNDERPOWERED` は、必要な件数が最長期間に収まらないことを示します。その場合は、集められる件数で検出できる最小の効果を確認します。`TOO_FEW_EVENTS` では検定を計画しません。`NO_ESTIMATE` では不足している入力を示します。結果をすでに見ている場合、観測がすでに始まっている場合、戦略の選択に使った期間と重なる場合は `RETROSPECTIVE`（事後の計画）と表示します。

必要件数の数字だけでなく、標準偏差の区間に対応する範囲も確認してください。成績の良さで選んだ戦略では、過去の推定値は高めに出やすくなります。

## 7. 記録したシグナルの確認

<!-- exec: offline -->
```bash
python3 skills/forward-test-designer/scripts/forward_cli.py design \
  --design skills/forward-test-designer/assets/design.json \
  --output-dir reports/forward-plan-review
python3 skills/forward-test-designer/scripts/forward_cli.py review \
  --plan reports/forward-plan-review/plan.json \
  --review skills/forward-test-designer/assets/review.json \
  --output-dir reports/forward-review
```

架空の4週間が過ぎた時点で、研究の状態は `KEEP_COLLECTING`（データ収集を継続）です。独立したイベントは12件で、最初の確認には169件必要です。一方、月1%の運用目標に対して実績は0.4%で、`UNMET`（未達）と表示されます。この2つは別々に判断します。見送ったシグナルや約定しなかったシグナルも分母に含めます。確認の時期が来るまで、効果の推定値は表示しません。

## 8. 他のスキルとの連携

観測を始める前に、`journal-event.json` を [Strategy Research Journal]({{ '/ja/skills/strategy-research-journal/' | relative_url }}) に追記します。記録日時はジャーナル側で付きます。分析手法と比較対象は [Quant Method Selector]({{ '/ja/skills/quant-method-selector/' | relative_url }}) で選び、バックテストは [Trading Strategy Auditor]({{ '/ja/skills/trading-strategy-auditor/' | relative_url }}) で確認します。

## 9. 問題が起きたら

「Use a share of at least」は、独立したイベントが20件に達する前に確認しようとしていることを示します。「Lower simulations」は、シミュレーションの計算量が上限を超えた場合に表示されます。「plan was changed after it was written」は、`plan.json` が編集されたことを示します。計画を変えるときは、新しい設計ファイルと `--amends` を使ってください。

計算では、イベントが互いに独立していること、効果が一定であること、イベントごとの平均がほぼ正規分布に従うことを仮定します。まれに大きな損失が出る戦略では、誤検出率が表示の数倍になることがあります。損失の記録だけが欠けている場合、件数を増やしても偏りは直りません。このスキルは投資助言を行わず、観測の開始や発注もしません。

## 10. 仕様と入力例

[手順](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/forward-test-designer/SKILL.md) · [入力項目、計算式、限界](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/forward-test-designer/references/contract.md) · [架空の入力例と期待される出力](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/forward-test-designer/assets)
