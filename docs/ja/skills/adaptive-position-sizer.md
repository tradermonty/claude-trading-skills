---
layout: default
title: "Adaptive Position Sizer"
grand_parent: 日本語
parent: スキルガイド
nav_order: 123
lang_peer: /en/skills/adaptive-position-sizer/
permalink: /ja/skills/adaptive-position-sizer/
generated: false
---

# Adaptive Position Sizer
{: .no_toc }

取引ごとにリスクを変えると、最大ドローダウンを深めずに費用控除後のシャープレシオを改善できるでしょうか。資金不足で買えなかった機会も含め、同じ売買シグナルを4つの口座で検証します。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/adaptive-position-sizer.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/adaptive-position-sizer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 架空のデータで試す

Python 3.9以上を使い、リポジトリのルートで実行します。APIキーは不要です。毎回、新しい出力先を指定してください。単体パッケージを展開した場合は、展開先で各コマンドから `skills/adaptive-position-sizer/` を2か所とも省きます。

```bash
python3 skills/adaptive-position-sizer/scripts/adaptive.py prepare --study skills/adaptive-position-sizer/assets/example --output-dir reports/sizing-plan
python3 skills/adaptive-position-sizer/scripts/adaptive.py evaluate --study skills/adaptive-position-sizer/assets/example --plan reports/sizing-plan/plan.json --output-dir reports/sizing-run
```

まず `report.md` を開きます。サンプルは架空の2銘柄と初期資金10万ドルを使います。買値100ドル、損切り価格95ドルなら、1株の予定リスクは5ドルです。リスク率0.50%で100株、1.5倍なら制約適用前で150株です。仮に1取引の上限を0.60%にすると、最大120株に抑えられます。

サンプルの結果は `COMPLETE KEEP_FIXED` です。固定リスク口座の評価額は基準と一致し、最終検証期間のリッジ回帰は固定リスクよりもシャープレシオが低く、最大ドローダウンも大きくなります。これは架空データだけの結果です。

## 2. 4つの口座を比較する

| 方式 | リスクの決め方 |
|---|---|
| `fixed` | 全シグナルに同じ基準リスク率を使います。 |
| `rule` | 1つの特徴量と事前に決めた2つの境界値から倍率を決めます。 |
| `ridge` | 過去の取引から、初期リスク1単位あたりの費用控除後損益をリッジ回帰で予測します。 |
| `matched` | 学習期間に合わせた一定倍率を使い、リスクの総量が変わった影響を調べます。 |

`decisions.csv` で端数の切り捨て、見送り、適用された上限を確認します。約定しなかった候補もゼロとして実際のリスクを比べます。平均倍率が1倍でも、同じ時間帯にリスクが集中することがあります。

## 3. 自分の記録を使う

サンプルをリポジトリの外にコピーします。`study.json` で取引日、費用、リスク上限、モデルの設定、最終検証期間を先に決め、検証計画のハッシュ値を別途保存します。

- `signals.csv` に全候補、優先順位、予定買値、損切り価格と各特徴量が利用可能になった時刻を記録します。
- `outcomes.csv` に決済時点（`exit_at`）で観測できた価格と、学習に使えるようになった時刻（`label_at`）を記録します。未約定の取引の仮想決済価格で、保有中の別の取引を評価することはありません。
- `marks.csv` に保有中の銘柄の終値を用意します。日をまたいで保有しないサンプルでは見出し行だけです。
- `reference.csv` に固定リスクで検証した元の口座の日別評価額を用意します。不一致があれば、成績の差を解釈する前に原因を確認します。

## 4. 結果を判断する

`AAA` と `aaa` は上限の計算でも終値の照合でも同じ銘柄として扱います。セクターも表記を統一します。シグナルIDは大文字と小文字を区別します。

単純ルールを含む3方式のうち、どれか1つでも平均実効リスクに許容範囲を超える相対差があれば `INCONCLUSIVE` です。`constant_multiplier.feasible` が真なら、端数処理や上限を適用した後の全約定株数を単一の固定倍率で再現できるため、フォワードテストの候補から外します。

`results.json` でシャープレシオの差の信頼区間、最大ドローダウン、費用、最大の利益を生んだ取引を除いた影響を確認します。検証が完了しても固定リスク維持という結果はあり得ます。証拠不足なら判断を保留し、改善が見られた場合は独立したフォワードテストの候補とします。個別取引の株数計算には [Position Sizer]({{ '/ja/skills/position-sizer/' | relative_url }}) を使います。
