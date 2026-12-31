---
layout: default
title: "Data Quality Checker"
grand_parent: 日本語
parent: スキルガイド
nav_order: 12
lang_peer: /en/skills/data-quality-checker/
permalink: /ja/skills/data-quality-checker/
---

# Data Quality Checker
{: .no_toc }

英語・日本語の市場分析記事を点検したり、株式の過去データを研究前に検査したり、複数の提供元から取得したデータをオフラインで照合したりできます。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/data-quality-checker.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/data-quality-checker){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

Markdown の点検では、価格の桁、金融商品の表記、日付と曜日、配分合計、単位の誤りを指摘し、修正の判断は利用者に委ねます。リサーチパネルの検査では、不完全なデータの利用を止めます。パネル間の照合では、各パネルの検査結果を残しながら、提供元ごとのデータの食い違いを特定します。

---

## 2. 使用タイミング

- 週次戦略ブログや市場分析レポートの公開前
- 自動生成された市場サマリーの確認後
- 翻訳されたドキュメント（英語/日本語）のデータ正確性をレビューする場合
- 複数のデータソース（FRED、FMP、FINVIZ）からのデータを1つのレポートに統合する場合
- 金融データを含むドキュメントの事前チェックとして
- 株価、指数の構成銘柄、株式分割や配当が提供元によって異なる場合に、研究をやり直す前の確認として

---

## 3. 前提条件

- Python 3.9+
- 外部APIキー不要
- サードパーティのPythonパッケージ不要（標準ライブラリのみ使用）

---

## 4. Markdown のクイックスタート

```bash
# マークダウンファイルのチェック
python3 skills/data-quality-checker/scripts/check_data_quality.py \
  --file reports/weekly_strategy.md

# 特定のチェックのみ実行
python3 skills/data-quality-checker/scripts/check_data_quality.py \
  --file report.md --checks price_scale,dates,allocations

# 年推定のための基準日指定
python3 skills/data-quality-checker/scripts/check_data_quality.py \
  --file report.md --as-of 2026-02-28 --output-dir reports/
```

---

## 5. Markdown の点検手順

### ステップ1: 入力ドキュメントの受領

対象のマークダウンファイルパスとオプションパラメータを受け取ります：
- `--file`: 検証対象のマークダウンドキュメントへのパス（必須）
- `--checks`: 実行するチェックのカンマ区切りリスト（任意、デフォルト: 全チェック）
- `--as-of`: 年推定のための基準日（YYYY-MM-DD形式、任意）
- `--output-dir`: レポート出力ディレクトリ（任意、デフォルト: `reports/`）

### ステップ2: 検証スクリプトの実行

データ品質チェッカースクリプトを実行します：

```bash
python3 skills/data-quality-checker/scripts/check_data_quality.py \
  --file path/to/document.md \
  --output-dir reports/
```

特定のチェックのみ実行する場合：

```bash
python3 skills/data-quality-checker/scripts/check_data_quality.py \
  --file path/to/document.md \
  --checks price_scale,dates,allocations
```

年推定のための基準日を指定する場合（日付に明示的な年がないドキュメントに有用）：

```bash
python3 skills/data-quality-checker/scripts/check_data_quality.py \
  --file path/to/document.md \
  --as-of 2026-02-28
```

### ステップ3: リファレンス基準の読み込み

検出結果を文脈化するために関連するリファレンスドキュメントを読み込みます：

- `references/instrument_notation_standard.md` -- 各金融商品クラスの標準ティッカー表記、桁数ヒント、命名規則
- `references/common_data_errors.md` -- FREDデータの遅延、ETF/先物スケールの混同、祝日の見落とし、配分合計の落とし穴、単位混同パターンなど、頻繁に観察されるエラーのカタログ

### ステップ4: 検出結果のレビュー

出力の各検出結果を確認します：

- **ERROR** -- 高信頼度の問題（例：カレンダー計算で検証された日付/曜日の不一致）。修正を強く推奨。
- **WARNING** -- 人間の判断が必要な可能性の高い問題（例：価格スケールの異常、表記の不整合、0.5%以上ずれた配分合計）。
- **INFO** -- 情報提供的な注記（例：意図的かもしれないbp/%の混在使用）。

### ステップ5: 品質レポートの生成

スクリプトは2つの出力ファイルを生成します：

1. **JSONレポート** (`data_quality_YYYY-MM-DD_HHMMSS.json`): 重大度、カテゴリ、メッセージ、行番号、コンテキストを含む機械可読な検出結果リスト。
2. **マークダウンレポート** (`data_quality_YYYY-MM-DD_HHMMSS.md`): 重大度レベル別にグループ化された人間可読なレポート。

検出結果をナレッジベースからの説明とともにユーザーに提示し、各問題に対する具体的な修正案を提案します。

---

## 6. リソース

**リファレンス:**

- `skills/data-quality-checker/references/common_data_errors.md`
- `skills/data-quality-checker/references/instrument_notation_standard.md`
- `skills/data-quality-checker/references/research-panel-contract.md`
- `skills/data-quality-checker/references/panel-comparison.md`

**スクリプト:**

- `skills/data-quality-checker/scripts/check_data_quality.py`
- `skills/data-quality-checker/scripts/check_research_panel.py`
- `skills/data-quality-checker/scripts/compare_research_panels.py`

## 日付と曜日の対応形式

`YYYY-MM-DD`・`YYYY/MM/DD`・`M/D`・`M月D日`の後の曜日を検証します。
数値形式では英語の3文字略称・正式名（大小文字不問）と日本語の「火」「火曜日」に対応し、
半角`(Tue)`・全角`（火）`の同種の括弧と、その前の空白・タブを受け付けます。
日本語の曜日は従来どおり半角・全角が混在した括弧も受け付けます。日付は全角数字を含む
Unicodeの十進数字に対応し、`11/10(火)-11/12(水)`や`12/9-12/10(金)`のように連結した範囲も、
曜日の付いた日付をすべて検証します。`2025-11/10(水)`のような年の書き方はどちらの年とも読めるため、
その年と推定した年のどちらで見ても曜日が誤っているときだけ報告します。
無効な暦日や認識できない曜日は、この曜日検査では読み飛ばします。有効な日付という判定ではありません。
明示された数値年を最優先し、年省略時は従来の`--as-of`と6か月超の年越し推定、文書の年、
ファイル名の年、現在年の順に補います。再現可能な検証には`--as-of`を指定してください。
日本語の不一致もWARNINGから**ERROR**に統一しますが、指摘は助言であり、CLIは従来どおり終了0です。

## リサーチパネルモード

株式のエッジ探索に入る前に、そのリサーチパネルが検証に耐えるかを確認します。
`check_research_panel.py` は `research_panel` 1.0 のマニフェストとCSVを読み込み、
独立して宣言された日付付きの構成銘柄表と観測データを突き合わせ、機械可読なレポートを出力します。
オフラインで動作し、構造のチェックだけを行います。入力が不完全なら `INSUFFICIENT_DATA` で止まり、
「エッジなし」と推定することはありません。

```bash
# Check a panel manifest and write the JSON and markdown reports
python3 skills/data-quality-checker/scripts/check_research_panel.py \
  --manifest path/to/manifest.json \
  --output-dir reports/

# Run the bundled synthetic example (clean panel, expected PASS)
python3 skills/data-quality-checker/scripts/check_research_panel.py \
  --manifest skills/data-quality-checker/assets/research_panel_example/clean/manifest.json \
  --output-dir reports/

# Run the broken variant (expected INSUFFICIENT_DATA, exit code 1)
python3 skills/data-quality-checker/scripts/check_research_panel.py \
  --manifest skills/data-quality-checker/assets/research_panel_example/broken/manifest.json \
  --output-dir reports/
```

マニフェストには、データの出所、as-of クロック、構成銘柄表と銘柄マスターのファイル、
取引カレンダー、コーポレートアクションの扱い、評価期間を宣言します。
レポートは、日付ごとのカバレッジ、欠落銘柄と想定外の銘柄、重複キー、遅延データ、不正な価格、
未解決の終端結果を報告します。`--min-coverage` などのしきい値も出力に含め、
入力ファイル全体に対する `input_hash` と、しきい値も含めた `check_hash` を付けます。
レポートのファイル名の末尾には `check_hash` の先頭 12 文字が入ります。
しきい値はすべて文字列としてハッシュに入るため、Python 以外の利用側でも再計算できます。
カレンダーは取引所の独立したカレンダーとし、評価期間の終了日より後に少なくとも 1 営業日分を含めます。

次の 2 つの宣言はゲートを緩めるため、レポート最上位の `gate_flags` に記録します。
`universe.membership_kind: "fixed_basket"` は `survivorship_unchecked` を付けます。
`as_of_clock.availability: "assumed_from_decision_rule"` は、availability 列がないときに
`look_ahead_unchecked` を付けます。この宣言がなく availability 列もない場合は、レポートが
ブロックされます。`gate_flags` が 1 つでもある PASS または WARN のレポートは、
ユーザーが明示的に了承しない限り採用しないでください。

しきい値のオプションは、すべてレポートに出力します。

| オプション | 既定値 | 意味 |
|---|---|---|
| `--min-annual-turnover` | 0.01 | 長期間で、構成銘柄 1 つあたり年間に必要な除外と上場廃止の数。新規組み入れは数えません。0 にすると検査を止め、ゲートフラグ `survivorship_unchecked` を付けます。 |
| `--max-missing-sessions-per-security` | 2 | `--min-security-coverage` を下回る銘柄がブロックされるのは、欠落がこの営業日数を超えたときだけです。短い取引停止は通ります。 |
| `--stop-tolerance-sessions` | 2 | 上場廃止がない銘柄で、最後のバーが期間末より前に止まってよい営業日数。上場廃止日の前には適用しません。 |
| `--max-tail-gap-securities` | 2 | 同じ末尾欠落を持つ銘柄がこの数を超えると、`tail_gap_cluster` としてブロックします。 |

上場廃止を伴わない構成からの除外は `continues_trading` にします。そうしないと `exit_outcome_invalid` でブロックされます。銘柄の最初の構成期間より前の行は、警告 `pre_inclusion_observations` です。`continues_trading` の除外後の行は、情報 `post_exit_observations` です。構成銘柄だった間に建てたポジションの先行きリターンにだけ使ってください。終了コードは、PASS と WARN が 0、
INSUFFICIENT_DATA が 1、使い方や入力のエラーが 2 です。

レポートには常に `provider_verification.performed = false` と記録します。
構成銘柄表が実際の指数の履歴と一致するか、価格がデータ提供元と一致するか、
上場廃止時のリターンが正確か、といった点はここでは確認しません。

契約の全文は `skills/data-quality-checker/references/research-panel-contract.md` を参照してください。

## 提供元ごとのデータを照合する

取得時点を記録した `research_panel` のマニフェストを `--manifest` で2件以上指定します。
3件なら全3組を比較します。提供元をまたいで同じ銘柄に同じ `security_id` を割り当ててください。
どちらか一方にでも現れる銘柄IDと取引日の組み合わせをすべて照合します。
ティッカーの変更後も同じ銘柄を追跡でき、上場廃止銘柄の欠落も確認できます。

```bash
python3 skills/data-quality-checker/scripts/compare_research_panels.py \
  --manifest a/manifest.json --manifest b/manifest.json \
  --output-dir reports/ --abs-tol 0.01 --rel-tol 0.0001
```

金額の照合には `source.currency` が必要です。データの配信元と取引カレンダーが分かれば
`source.upstream`、`source.calendar` に記録します。観測データには取引日ごとに
`symbol`、`split_factor`、`dividend_amount`、`dividend_ex_date` を追加できます。
調整済みのパネルには未調整終値を `raw_close` で追加できます。未調整のパネルに
`adjusted_close` を追加する場合は、`corporate_actions.adjusted_close_basis` で調整方法を指定します。

まず `research_panel_comparison_<hash12>.md` で照合範囲、最初の相違、差の大きな項目、
影響を受けた取引日を確認します。同名の `.json` の差分表で、構成銘柄や株価、分割・配当、
上場廃止時の結果、データの欠落を追えます。各パネルのハッシュとゲートフラグも残ります。
配信元が共通または不明なら、値が一致しても独立した裏付けにはなりません。
提供元への直接確認や優劣の判定は行いません。

終了コード 0 は差の有無にかかわらず照合が完了したことを示します。1 は入力パネルのデータが
不十分か、比較に使える共通の観測値がない状態でレポートを出力した場合です。
2 は使い方、入力、書き込みのエラーです。詳細は
`skills/data-quality-checker/references/panel-comparison.md` を参照してください。
