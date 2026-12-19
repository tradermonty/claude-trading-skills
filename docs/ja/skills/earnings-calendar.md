---
layout: default
title: "Earnings Calendar"
grand_parent: 日本語
parent: スキルガイド
nav_order: 15
lang_peer: /en/skills/earnings-calendar/
permalink: /ja/skills/earnings-calendar/
---

# Earnings Calendar
{: .no_toc }

Financial Modeling Prep (FMP) APIを使用して、米国株式の今後の決算発表を取得するスキルです。ユーザーが決算カレンダーデータを要求した場合、翌週にどの企業が決算を発表するか知りたい場合、または週次の決算レビューが必要な場合に使用します。市場への影響が大きい中型株以上（時価総額20億ドル超）に焦点を当て、日付とタイミング別にクリーンなマークダウンテーブル形式でデータを整理します。複数環境（CLI、Desktop、Web）に対応し、柔軟なAPIキー管理をサポートします。
{: .fs-6 .fw-300 }

<span class="badge badge-api">FMP必須</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/earnings-calendar.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/earnings-calendar){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

従来の呼び出しではJSON配列を返します。取得情報も保存するには `--with-provenance` を付けてください。行の配列は `results`、取得情報は `data_provenance` に格納されます。Markdown生成はどちらの形式にも対応しています。

Financial Modeling Prep (FMP) APIを使用して、米国株式の今後の決算発表を取得するスキルです。市場動向に影響を与える可能性のある、中型株以上の時価総額（20億ドル超）を持つ企業に焦点を当てます。翌週に決算を発表する企業を日付とタイミング（寄り前、引け後、未発表）別にグループ化したマークダウンレポートを生成します。

**主な機能:**
- 信頼性の高い構造化された決算データにFMP APIを使用
- 時価総額（20億ドル超）でフィルタリングし、市場に影響のある企業に集中
- EPSおよび売上予想を含む
- マルチ環境対応（CLI、Desktop、Web）
- 柔軟なAPIキー管理
- 日付、タイミング、時価総額で整理

---

## 2. 前提条件

### FMP APIキー

[FMPのAPIキー](https://site.financialmodelingprep.com/developer/docs)を取得し、決算カレンダーと企業プロフィールの両方にアクセスできるか確認してください。2026年11月10〜11日の[動作確認（#707）](https://github.com/tradermonty/claude-trading-skills/issues/707)では、無料のBasicキーで少量のデータを取得できました。1週間分を取得できるかどうかは、キーの利用権限、残りのリクエスト枠、対象銘柄数によって変わります。

**必要なリクエスト数** ＝ 開始日と終了日を含む日数 ＋ 絞り込み前の重複を除いた銘柄数 ＋ 再試行回数。土日も各1回、時価総額や取引所の条件で除外される銘柄も各1回と数えます。例えば、7日間に244銘柄があれば、再試行を含めずに251回必要です。仮に残りの枠が250回なら足りません。同じキーを使う他のツールの利用分も考慮してください。

**環境別APIキー設定:**

**Claude Code (CLI):**
```bash
export FMP_API_KEY="your-api-key-here"
```

**Claude Desktop:**
システムで環境変数を設定するか、MCPサーバーを設定します。

**Claude Web:**
スキル実行時にAPIキーが要求されます（現在のセッションのみ保存）。

---

## 3. クイックスタート

```bash
# 日付範囲を位置引数 START_DATE END_DATE で指定。APIキーは FMP_API_KEY から取得
python3 skills/earnings-calendar/scripts/fetch_earnings_fmp.py 2025-11-03 2025-11-09 --with-provenance

# APIキーは任意の第3位置引数としても渡せる
python3 skills/earnings-calendar/scripts/fetch_earnings_fmp.py \
  2025-11-03 2025-11-09 YOUR_KEY --with-provenance
```

---

## 4. ワークフロー

### ステップ1: 現在日付の取得と対象週の計算

**重要**: 必ず正確な現在日付を取得することから始めます。

現在の日付と時刻を取得します：
- システムの日付/時刻で今日の日付を取得
- 注意: 「今日の日付」は環境（<env>タグ）で提供されます
- 対象週を計算: 現在日付から次の7日間

**日付範囲の計算:**
```
現在日付: [例: 2025年11月2日]
対象週の開始: [現在日付 + 1日、例: 2025年11月3日]
対象週の終了: [現在日付 + 7日、例: 2025年11月9日]
```

**日付は YYYY-MM-DD 形式** でAPI互換性を確保します。

### ステップ2: FMP APIガイドの読み込み

データ取得前に、包括的なFMP APIガイドを読み込みます：

```
Read: references/fmp_api_guide.md
```

このガイドには以下が含まれます：
- FMP APIエンドポイント構造とパラメータ
- 認証要件
- 時価総額フィルタリング戦略（Company Profile APIを使用）
- 決算タイミングの規約（BMO、AMC、TAS）
- レスポンス形式とフィールド説明
- エラーハンドリング戦略

### ステップ3: APIキーの検出と設定

環境に基づいてAPIキーの利用可能性を検出します。

#### 3.1 環境変数のチェック（CLI/Desktop）

```bash
if [ ! -z "$FMP_API_KEY" ]; then
  echo "API key found in environment"
  API_KEY=$FMP_API_KEY
fi
```

環境変数が設定されていればステップ4に進みます。

#### 3.2 ユーザーへのAPIキー入力要求（Desktop/Web）

環境変数が見つからない場合、AskUserQuestionツールを使用します。

### ステップ4: FMP APIによる決算データの取得

`FMP_API_KEY` を設定し、取得に成功したときだけ `&&` でレポート作成に進みます。

```bash
python skills/earnings-calendar/scripts/fetch_earnings_fmp.py 2025-11-03 2025-11-09 --with-provenance > earnings_data.json &&
  python skills/earnings-calendar/scripts/generate_report.py earnings_data.json earnings_calendar_2025-11-02.md
```

**スクリプトのワークフロー**（自動）：
1. APIキーと日付パラメータの検証
2. 決算カレンダーを1日ずつ取得
3. 企業プロフィールを銘柄ごとに1回ずつ取得
4. 各銘柄の判定に必要な情報を確認し、時価総額20億ドル以上の米国上場銘柄を抽出
5. タイミングの正規化（BMO/AMC/TAS）
6. 日付→タイミング→時価総額（降順）でソート
7. JSONをstdoutに出力

**一部の銘柄を判定できなかった場合**

- 終了コードが1ならレポートの作成を中止し、標準エラー出力を確認してください。条件を満たす銘柄があっても、プロフィール、時価総額、判定に必要な取引所情報のいずれかが欠けた銘柄が残る場合は、`ZERO_RESULT_REASON=incomplete_profile_evaluation` が表示され、標準出力は空になります。どの銘柄のプロフィールも取得できなかった場合は、`no_profiles_returned` が表示されます。この場合、既定の出力は `[]` で、`--with-provenance` を指定すると `results` が空配列になります。いずれも週の合計件数は確定できません。
- HTTP 429 の場合は、再試行後も失敗したら残りの枠を確認し、必要な回数を確保してから対象期間の全日分を取り直してください。情報の欠落や接続エラーの場合も原因を解消してから再実行します。
- 終了コードが0で、既定の配列または `results` が空の場合は、`ZERO_RESULT_REASON` で全銘柄が条件から外れたのか、カレンダー自体が空だったのかを確認できます。

### ステップ5: データの処理と整理

取得スクリプトの終了コードが0の場合のみ、保存したJSONファイルを読み込みます。

```python
import json

with open("earnings_data.json", encoding="utf-8") as f:
    report = json.load(f)
earnings_data = report["results"] if isinstance(report, dict) else report
```

次の手順でデータを整理します。

- データ構造の検証
- 日付別グループ化
- タイミング別サブグループ化（BMO/AMC/TAS）
- 各タイミンググループ内で時価総額降順ソート
- サマリー統計の計算

### ステップ6: マークダウンレポートの生成

レポート生成スクリプトを使用して、JSONデータからフォーマット済みマークダウンレポートを作成します。

```bash
python skills/earnings-calendar/scripts/generate_report.py earnings_data.json earnings_calendar_2025-11-02.md
```

---

## 5. リソース

**リファレンス:**

- `skills/earnings-calendar/references/fmp_api_guide.md`

**スクリプト:**

- `skills/earnings-calendar/scripts/fetch_earnings_fmp.py`

- `skills/earnings-calendar/scripts/fmp_client.py`
- `skills/earnings-calendar/scripts/_fmp_compat.py`
- `skills/earnings-calendar/scripts/generate_report.py`
