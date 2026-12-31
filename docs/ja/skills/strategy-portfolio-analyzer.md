---
layout: default
title: "Strategy Portfolio Analyzer"
grand_parent: 日本語
parent: スキルガイド
nav_order: 107
lang_peer: /en/skills/strategy-portfolio-analyzer/
permalink: /ja/skills/strategy-portfolio-analyzer/
generated: false
---

# Strategy Portfolio Analyzer
{: .no_toc }

同じ初期資金を複数の戦略に配分する、明示的で全額投資のロングオンリー配分を比較します。候補戦略を既存ポートフォリオから資金調達したときに何が変わるか、すでに持っているリスクは何か、現金を増やすだけでも同じ結果になるかに答えます。全シナリオを敗者も含めて残し、配分の推奨は行いません。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/strategy-portfolio-analyzer.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/strategy-portfolio-analyzer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

単独の高いシャープレシオや低い平均相関では、新しい戦略が既存のポートフォリオに何をもたらすかは分かりません。必要なのは比較です。同じ資金、同じ日付、同じリバランスとコストの前提で、候補ありとなしを並べ、さらに現金を増やした場合やパッシブ対照とも比べます。

このスキルは、ベース配分、指定した資金源から調達した候補、各シナリオと同額の現金代替とパッシブ代替、1戦略ずつ外した対照、金額の固定グリッドを作ります。そのうえで、リターンに基づく冗長性と保有銘柄に基づく冗長性を別々に示し、リスク寄与、符号付きの指標差、危機時の効果と平常時の負担の分離、リスク上限の超過を報告します。

数値はすべて記述的なものです。不確実性の区間、有意性検定、リサーチ上の処分は含みません。それらは `trading-strategy-auditor` の役割です。重みの最適化も売買指示も行いません。

**このバージョンの制限（初回の増分）。** 現在使えるのは `validate` と `analyze` で、出力は JSON、Markdown、CSV です。さらに `export-auditor` が A10 ペアを1組出力します。`strategy-research-journal` 向けのイベント出力は後続の変更で追加します。ロングオンリーかつ全額投資のみで、ショート、レバレッジ、最適化、バンド型リバランスは対象外です。

## 2. 前提条件

- Python 3.9 以上。CLI は標準ライブラリのみを使います。
- API キーもネットワークも不要です。
- 各戦略の純 NAV または純リターンの CSV。マニフェストに SHA-256 で結びつけます。

## 3. クイックスタート

同梱の例を検証して分析します。60/30/10 のポートフォリオ、エクイティ枠から調達した候補、グリッド、合成のドローダウン期間を含みます。

<!-- exec: offline -->
```bash
python3 skills/strategy-portfolio-analyzer/scripts/portfolio_analyzer.py validate \
  --manifest skills/strategy-portfolio-analyzer/assets/examples/issue-60-30-10/manifest.json
```

<!-- exec: offline -->
```bash
python3 skills/strategy-portfolio-analyzer/scripts/portfolio_analyzer.py analyze \
  --manifest skills/strategy-portfolio-analyzer/assets/examples/issue-60-30-10/manifest.json \
  --output-dir reports/
```

出力フォルダ `reports/strategy_portfolio_analysis_<12桁の16進>/` が表示されます。最初に `analysis.md` を開いてください。

## 4. 動作の仕組み

1. **読み込みと検証。** マニフェストと全系列を厳密に検査します。使えない入力は終了コード 2 で拒否し、何も書き出しません。
2. **シナリオの展開。** ユーザーのシナリオ、グリッドのセル、生成される対照の順です。重みは宣言された移動から導き、推測はしません。
3. **シミュレーション。** 各シナリオは同じ資金でアンカー日から始まり、各枠の純リターンでドリフトし、宣言したカレンダーでリバランスし、増分の回転コストを1回だけ支払います。毎日付で整合を確認します。
4. **比較。** 全シナリオについて、指標、符号付きの差、冗長性、リスク寄与、ストレス分割、上限チェックを計算します。
5. **書き出し。** JSON、Markdown、CSV をステージング領域に書いてから所定の場所へ移します。

手計算の例として、A（+10%、次に -10%）と B（変動なし）に50対50で投資すると、バイアンドホールドでは99.50、日次リセットでは99.75になります。日次で10bpsの手数料を払うと99.74525で、コストの記録は0.005の1件だけです。

## 5. 使用例

テンプレートから自分のマニフェストを作り、検証します。

<!-- exec: offline -->
```bash
python3 skills/strategy-portfolio-analyzer/scripts/portfolio_analyzer.py validate \
  --manifest path/to/manifest.json
```

非常に大きな実行では日次の監査証跡を省略できます。

<!-- exec: offline -->
```bash
python3 skills/strategy-portfolio-analyzer/scripts/portfolio_analyzer.py analyze \
  --manifest path/to/manifest.json --output-dir reports/ --audit-trail never
```

1つのシナリオとその親を、監査向けの A10 ペアとして出力します。

<!-- exec: offline -->
```bash
python3 skills/strategy-portfolio-analyzer/scripts/portfolio_analyzer.py export-auditor \
  --manifest path/to/manifest.json --scenario funded --output-dir reports/
```

出力は `base_portfolio.csv`、`portfolio_with_candidate.csv`、`manifest_fragment.json` です。シナリオ ID が不明な場合、基準そのもの、自動生成の対照、親が基準でないシナリオ、基準がすでに候補を保有している組は、終了コード 2 で拒否します。資金、通貨、リバランス、コスト、日付が一致することも防御的に確認します。断片は、自分のクレームを持つ監査マニフェストへ統合してください。クレームはこの出力に含まれず、監査に合格したとも表示しません。詳細は `references/auditor-export.md` を参照してください。

### 2つの戦略が同じ日に損失を出す頻度を調べる

リポジトリのルートから架空の例を実行します。

<!-- exec: offline -->
```bash
python3 skills/strategy-portfolio-analyzer/scripts/portfolio_analyzer.py analyze \
  --manifest skills/strategy-portfolio-analyzer/assets/examples/joint-activity/manifest.json \
  --output-dir reports/
```

片方の戦略だけがポジションを持った日がそれぞれ16日、両方がポジションを持った日が8日あります。この8日間は毎日、両戦略のリターンが一致しました。`analysis.md` または `analysis.json` の `redundancy.activity` で結果を確認できます。

| 集計対象 | 日数 | ピアソン相関係数 | 両方が損失 | Aの損失日にBも損失 | Bの損失日にAも損失 |
|---|---:|---:|---:|---:|---:|
| 全期間 | 40 | 1/3 | 4/40 | 4/12 | 4/12 |
| 両方がポジションを持った日 | 8 | 1 | 4/8 | 4/4 | 4/4 |

両方が損失を出した4日は、全期間の10%、両方がポジションを持った日の50%に当たります。同じ日でも、保有時間帯が重なるとは限りません。8日分の結果だけで将来の分散効果を判断するのは困難です。

自分の記録を使うには、マニフェストに任意の `activity` オブジェクトを追加します。ヘッダーを `start_date,date,strategy_id,active` とした1つの CSV を用意し、`path` と `sha256` を指定します。`interval` は `previous_aligned_close_to_close`、`definition` は `any_gross_exposure` です。日付を揃えた系列で、前回の引け（`start_date`）の直後から今回の引け（`date`）までを1区間とします。

- 区間内に一度でも現金以外のポジションを持てば `1` です。日中に売買を完結し、損益がゼロだった場合も含みます。区間を通して保有がなかったと確認できた場合だけ `0` を使います。
- 各日・各戦略につき1行まで記録できます。引け時点の記録しかなければ `unknown` とするか、その行を省きます。配分比率やリターンから保有の有無は推測できません。
- 稼働の判定基準と最小観測数の両方を結果を見る前に決めた場合は `fixed_before_outcomes` を `true` にします。どちらかを事後に決めた場合は `false` にして、その旨をレポートに表示します。
- `minimum_observations`（2～200,000の整数、既定値2）は、この比較の2つの相関係数に適用します。観測数の不足と分散ゼロは区別して表示されます。損失頻度は分母が正なら確認できます。

両方が保有、Aのみ、Bのみ、両方とも保有なし、不明の5区分の日数を合計し、共通の日付の総数と照合します。片方でも記録が欠けた日は不明に分類し、全期間の集計には残します。待機資金の利息を含め、入力した純リターンをそのまま使います。独立した現金枠を含むペアは比較から除きます。既存の全期間の分析結果は変わりません。

### 配分を変えたタイミングは、コストを差し引いても有利だったか

元本1,000ドルで、架空の2区間を検証します。戦略 `a` は最初に20%上昇し、次に20%下落します。現金のリターンは順に0%、2%です。戦略 `a` の売買には取引額の1%の費用がかかります。3通りとも戦略75%・現金25%から出発し、毎日の引けに同じ条件でリバランスします。

<!-- exec: offline -->
```bash
python3 skills/strategy-portfolio-analyzer/scripts/portfolio_analyzer.py analyze \
  --manifest skills/strategy-portfolio-analyzer/assets/examples/allocation-timing/manifest.json \
  --output-dir reports/
```

| 配分方法 | 戦略 `a` と現金の目標比率 | 期末純資産（ドル） |
|---|---|---:|
| `fixed` | 事前に決めた75対25 | 982.93 |
| `hindsight` | 事後に求めた平均の50対50 | 998.04 |
| `recorded` | 100対0から2月6日の引けに0対100へ変更 | 1,208.73 |

記録どおりに配分すると、2月6日までは戦略 `a` のリターンを得て、引けに現金への切り替え費用11.97ドルを払い、次の区間で利息を受け取ります。期末純資産は固定配分を **225.80ドル** 上回りました。丸める前の数値で差を分けると、平均配分と固定配分の差が15.11ドル、記録どおりの配分と平均配分の差が210.69ドルです。平均には、値動きによる比率のずれや現金を含め、各区間の開始時点の実際の比率を使います。全期間が終わって初めて求められるため、この差からタイミング判断の再現性まではわかりません。

自分の記録を使うには、マニフェストに `allocation_timing` を追加します。

- `fixed_scenario_id` には事前に決めたシナリオを指定し、当時の記録で確認できる場合に限り `provenance.scenarios.fixed_before_outcomes` を `true` にします。
- 共通の開始日の引けと各変更時点で全枠の比率を指定します。情報の締切、判断、適用の順序（`information_cutoff <= decision_at <= effective_at`）を UTC で確認してください。変更を適用できるのは、次の区間が残っている所定のリバランス日の引け（`close_utc` またはその日の `close_overrides`）です。
- `between_changes` には `rebalance_to_last_target` を指定します。変更がない日も所定のリバランス日には直近の目標比率に戻します。

`analysis.json` の `allocation_timing.comparisons` を確認します。この例の `recorded_minus_fixed` では、配分コスト控除前の差は戦略分が222.50ドル、現金分が18.25ドルです。追加費用と、その費用が後の損益に及ぼした影響を引くと `222.50 + 18.25 − 14.095 − 0.853775 = 225.801225` ドルです。残差がほぼゼロか照合します。

`--audit-trail never` でも `timing/` 配下の4つの CSV で純資産、配分比率、売買回転率、損益の内訳を追えます。判断の記録が含まれるため、非公開で保管してください。オフライン研究用の出力で、監査用のエクスポートには含まれません。

## 6. 出力の読み方

- `analysis.md`: 冒頭の要約は事前に宣言したシナリオだけを対象にし、次の順に並びます。何が変わったか、何が重なるか、現金とパッシブとの比較、危機時の効果と平常時の負担、上限の超過、不足している証拠。
- `analysis.json`: キーを整列した完全なレポート。通常は計算結果を小数点以下10桁に丸めますが、任意の `allocation_timing` は元の精度を保ちます。
- `scenarios/<id>_nav.csv`: 日付ごとの純 NAV、純リターン、増分コスト控除前の NAV、コスト、回転率。
- `audit_trail/<id>_weights.csv`: 日付と局面ごとの重み、取引、コスト。
- 相関行列と重なりの行列は CSV で出力します。

セクター別の合計が下限値かどうかは、`holdings_concentration` の `sector_lower_bound` で確認します。保有銘柄がすべて揃っていても、セクターが未登録のことがあります。`unclassified_sector_weight` は、報告された現金以外の保有銘柄のうち、セクターが未登録の銘柄がポートフォリオ全体に占める比率です。これらの銘柄も重複率の計算には含まれます。

符号付きの差は `to` から `from` を引いた値です。ドローダウンが20%から15%になれば -5 パーセントポイントで、ドローダウンが小さいと表示します。保有銘柄の重なりが不明なときは、重なりゼロとは扱いません。観測が少なすぎるストレス分割は未検証とします。

## 7. ヒントとベストプラクティス

- 現金の前提を明記します。ないまま候補に資金を振ると拒否されます。
- 各シナリオを結果を見る前に決めたか後かを記録します。後知恵のシナリオも全表に残り、診断用と表示されます。
- アンカー日以前の日付の保有銘柄スナップショットを用意します。なければ重なりは不明のままです。
- 資金源とほぼ同じ動きの候補は分散の効果を認められません。
- 結果は記述として扱い、どのシナリオも最良の選択として示さないでください。

## 8. 他のスキルとの組み合わせ

- `trading-strategy-auditor`: マニフェストに入れる系列の有意性と処分。A10 ペアは `export-auditor` で渡します。
- `strategy-research-journal`: 測定した配分をすべて記録します。イベント出力は後続の変更で追加します。
- `volatility-target-sizer` と `position-sizer`: 枠の内側のサイジングであり、枠をまたぐ配分ではありません。
- `portfolio-manager`: 証券口座の保有確認で、別の問いです。

## 9. トラブルシューティング

| 症状 | 原因と対処 |
|---|---|
| 終了コード 2、`sha256_mismatch` | マニフェストを書いた後に CSV が変わりました。ハッシュを再計算します。 |
| 終了コード 2、`window_mismatch` | 系列の日付範囲が一致しません。データを直すか、理由を添えて `common_window` を明示します。 |
| 終了コード 2、`cash_assumption_missing` | `declared_zero` などの `cash` を追加します。 |
| 終了コード 2、`weights_sum_invalid` | ベースの重みは合計1で、全戦略を含める必要があります。 |
| 終了コード 1、`reconciliation_failed` | データではなく不具合です。マニフェストを添えて報告してください。 |
| 重なりが `unknown` | 保有銘柄のスナップショットがない、アンカー日より後、またはショートやレバレッジを含みます。 |

## 10. リファレンス

- CLI: `portfolio_analyzer.py validate|analyze --manifest PATH [--output-dir DIR] [--audit-trail auto|always|never] [--holdings-detail] [--generated-at TEXT]`
- CLI: `portfolio_analyzer.py export-auditor --manifest PATH --scenario ID [--output-dir DIR] [--audit-run-id ID] [--generated-at TEXT]`
- 終了コード: 0 は成功、1 は書き込み、整合、内部エラー、2 は使い方の誤りまたは拒否された入力。
- 参照資料: `skills/strategy-portfolio-analyzer/references/` の `manifest-schema.md`、`series-and-alignment.md`、`portfolio-math.md`、`analysis-metrics.md`、`report-schema.md`、`auditor-export.md`。
- テンプレート: `skills/strategy-portfolio-analyzer/assets/manifest-template.json`。
