---
layout: default
title: はじめに
parent: 日本語
nav_order: 1
lang_peer: /en/getting-started/
permalink: /ja/getting-started/
---

# はじめに
{: .no_toc }

Claude Trading Skillsのインストール方法、APIキーの設定、最初のスキル実行までをガイドします。
{: .fs-6 .fw-300 }

初めて利用する場合は、アクセス条件・費用・安全性・機能範囲をまとめた
[よくある質問]({{ '/ja/faq/' | relative_url }})も確認してください。以下に出てくる
トレード用語が初めての場合は、平易な説明をまとめた
[用語集]({{ '/ja/glossary/' | relative_url }})を参照してください。

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 出力プレビュー

インストール前に確認できる架空データによる表示例です。ワークフロー提案、リスク確認、決済済み取引の振り返りを示します。現在の相場情報や売買指示ではありません。

画像を選ぶと原寸のSVGを開けます。スマートフォンでは開いた後に拡大できます。

[![架空の毎朝15分の確認目標に対し、必要な3スキルと有料API不要の経路を示すNavigatorの出力例]({{ '/assets/previews/navigator-recommendation.svg' | relative_url }})]({{ '/assets/previews/navigator-recommendation.svg' | relative_url }})

**開始経路を探す:** [Trading Skills Navigator]({{ '/ja/skills/trading-skills-navigator/' | relative_url }})が目的に合うワークフローを提案します。

[![架空のスコアから計算した上限36%、REDUCE_ONLY、重要入力不足によるLOWの信頼度を示す相場方針の出力例]({{ '/assets/previews/market-posture.svg' | relative_url }})]({{ '/assets/previews/market-posture.svg' | relative_url }})

**日々の方針を確認する:** [市場レジーム日次ワークフロー]({{ '/ja/workflows/' | relative_url }})の最後に人間の判断ゲートがあります。

[![架空の決済済み4取引を使い、勝率50%と実現損益プラス75ドルを示す週次振り返りの出力例]({{ '/assets/previews/weekly-digest.svg' | relative_url }})]({{ '/assets/previews/weekly-digest.svg' | relative_url }})

**決済済み取引を振り返る:** [Weekly Performance Digest]({{ '/ja/skills/weekly-performance-digest/' | relative_url }})が成果と改善点を整理します。

**最初のレポートを作る:** プレビューの次は[オフライン・クイックスタート]({{ '/ja/offline-quickstart/' | relative_url }})へ進みます。APIキーなしで架空データを試し、Navigatorで次の経路を選べます。

---

## 必要なもの

> **実際に必要な費用:** Claude WebのSkillsは現在Free、Pro、Max、Team、
> Enterpriseで利用できます。Claude Codeには別のアカウント要件があり、
> Claude.aiのFreeプランには含まれません。FMP、FINVIZ Elite、Alpacaは任意
> または特定スキルだけの連携で、5スキルの入口に有料の市場データAPI契約は
> 不要です。最新の利用条件はAnthropicの
> [Skillsヘルプ](https://support.claude.com/en/articles/12512180-use-skills-in-claude)
> と[Claude Codeセットアップガイド](https://code.claude.com/docs/en/getting-started)
> で確認してください。
{: .note }

| 項目 | 必須/任意 | 説明 |
|------|-----------|------|
| Claudeアカウント | 必須 | Skillsを利用できるClaude Webアカウント、または別途利用条件を満たすClaude Codeアカウント |
| Python `>=3.11.5,<3.14` | リポジトリの共通環境で必須 | 単体の `.skill` パッケージには Python 3.9 にも対応するものがあります。Web 版の TraderMonty Research プラグインでは Python は不要です。 |
| FMP APIキー | 任意 | Financial Modeling Prep API。一部スキルで必須（無料ティアあり） |
| FINVIZ Elite | 任意 | 配当スクリーナーの高速化、Theme Detectorの精度向上に推奨 |
| Alpacaアカウント | 任意 | Portfolio Managerスキルで保有データ取得に必要 |

---

## インストール方法

設定なしでいくつかのスキルを試すなら、Claude Web App の TraderMonty Research プラグインから始めてください。すべてのスキルを使うなら、Claude Code のプラグインを入れます。

### Claude Code のプラグインとして入れる（おすすめ）

このリポジトリをプラグインのマーケットプレイスとして追加し、使いたいパックを入れます。Claude Code の中で次のように入力します。

```text
/plugin marketplace add tradermonty/claude-trading-skills
/plugin install trading-skills-analysis@claude-trading-skills
/plugin install trading-skills-screeners@claude-trading-skills
/reload-plugins
```

ターミナルから実行する場合は、`claude plugin marketplace add ...` と `claude plugin install ...` を使います。

| プラグイン | 内容 |
|---|---|
| `trading-skills-analysis` | 相場環境、ブレッドス、ニュース、チャートの分析 |
| `trading-skills-screeners` | 銘柄スクリーナーと候補の発見 |
| `trading-skills-backtesting` | バックテスト、エッジの研究、戦略の設計 |
| `trading-skills-portfolio` | ポートフォリオ、ポジションサイズ、トレード記録、配当の運用 |

> Python のスクリプトを使うスキルは、プラグインとして入れても Python の依存パッケージが必要です。API キーが要るスキルもあります。依存パッケージは、このリポジトリの `skills/<スキル名>/requirements.txt` に書いてあります。下の「APIキーの設定」の節も確認してください。このページの `python3 skills/...` で始まるコマンド例は、リポジトリをクローンした場所で実行します。
{: .note }

### Claude Web App で試す: TraderMonty Research プラグイン

TraderMonty Research は、このリポジトリのスキルの一部を Claude のプラグインディレクトリに載せた版です。Python も API キーも不要で、Claude の Web 検索を使って動きます。最初に公開された版のスキルは、個別銘柄の分析（`us-stock-analysis`）、相場を動かしたニュースの順位付け（`market-news-analyst`）、トレード研究の統計手法の選び方（`quant-method-selector`）の3つです。現在のソースはこれにニュース見出しからの18か月シナリオ（`scenario-analyzer`）を加えたもので、0.2.0 以降の版には4つ入っています。この版の元になっているリストは `directory/edition.json` です。スキルを追加する更新はディレクトリ側で拒否されることがあるため、リスティングはソースより1版古いことがあります。シナリオ分析を頼んで `scenario-analyzer` が答えなければ3つの版なので、次の節の `.skill` アップロードで追加できます。

1. [claude.ai](https://claude.ai) にサインインし、**Customize > Plugins** を開きます。
2. `TraderMonty` で検索し、**TraderMonty Research** を開きます。[プラグインのページ](https://claude.ai/customize/plugins/id/e1541e8f-0710-4566-945e-448eb1ae5f72%40anthropic-plugin-directory)を直接開いてもかまいません。
3. **Add** を押します。ボタンが **Added** に変わります。
4. **Try in chat** を押すか新しいチャットを始め、「AAPL を分析して」や「今週の相場を動かしたニュースは？」のように頼みます。

この検索が利用可否の確認です。アカウントやプランで TraderMonty Research が見つからない場合は、その版は利用できないので、次の節の `.skill` 個別アップロードが代替手段になります。

このリポジトリのほかのスキルは、まだこの版に入っていません。Web App でほかのスキルを使うには、次の節の方法で1つずつアップロードします。

### Claude Web App で個別のスキルをアップロードする

1. [GitHub Releases](https://github.com/tradermonty/claude-trading-skills/releases/latest) が空の場合は、[スキル一覧](https://github.com/tradermonty/claude-trading-skills/tree/main/skill-packages)で使いたいファイル（例 `position-sizer.skill`）を開き、**Download raw file** を押します。`main` は開発版です。複数のファイルを組み合わせる場合は同じコミットから取得してください。
   タグ付きのリリースがある場合はそちらを優先し、同じタグの `.skill` と `SHA256SUMS` を取得して[ハッシュを確認](https://github.com/tradermonty/claude-trading-skills/blob/main/docs/dev/release-compatibility.md)します。他のコミットのファイルにこのチェックサムは使えません。
2. 個人アカウントでは **Settings > Capabilities** を開き、**Code execution and file creation** を有効にします。Team/Enterpriseでは組織オーナーによるSkillsの有効化が必要な場合があります。
3. **Customize > Skills** を開き、ダウンロードした `.skill` ファイルをアップロードします。
4. スキルが Customize > Skills に表示されることを確認し、必要に応じて有効化します。

GitHub の **Code > Download ZIP** はリポジトリ全体を保存するため、アップロードには使えません。

> アカウント別の設定とトラブルシューティングは、Anthropicの[最新のSkillsヘルプ](https://support.claude.com/en/articles/12512180-use-skills-in-claude)を参照してください。
{: .note }

### Claude Code でリポジトリから個別のスキルをコピーする

```bash
# 1. リポジトリをクローン
git clone https://github.com/tradermonty/claude-trading-skills.git

# 2. 使いたいスキルフォルダを個人用Claude Code skillsディレクトリにコピー
mkdir -p ~/.claude/skills
cp -r claude-trading-skills/skills/finviz-screener ~/.claude/skills/

# 3. 以下のPythonコマンドを実行するため、リポジトリへ移動
cd claude-trading-skills

# 4. 起動後に最上位skillsディレクトリを作った場合だけ再起動
```

以降のリポジトリ用コマンドは、このルートディレクトリから実行してください。

> プロジェクト内だけで使うスキルは`.claude/skills/`からも検出されます。
> 対応アカウントとインストール方法は
> [Claude Codeセットアップガイド](https://code.claude.com/docs/en/getting-started)
> を参照してください。
{: .note }

> `.skill` パッケージはソースフォルダから生成しますが、テストとローカルビルド成果物は除外します。カスタマイズしたい場合はソースフォルダを編集し、配布前に `python3 scripts/package_skills.py --skill <skill-name>` を実行してください。
{: .tip }

---

## APIキーの設定

### Financial Modeling Prep (FMP)

多くのスクリーニングスキルで使用するファンダメンタルデータAPIです。

**登録:** [https://site.financialmodelingprep.com/developer/docs](https://site.financialmodelingprep.com/developer/docs)

```bash
# 環境変数で設定（推奨）
export FMP_API_KEY=your_key_here

# または、スクリプト実行時に引数で指定
python3 skills/canslim-screener/scripts/screen_canslim.py --api-key YOUR_KEY
```

#### FMP プラン（2026-11 時点）
{: #fmp-plans }

以下の料金と上限は、2026-11-14 に FMP の料金ページの Personal Use タブで確認した値です。ブラウザで `site.financialmodelingprep.com/pricing-plans` を開いてください。個人利用プランのみが対象です。FMP はプランを変更し、キャンペーンも行うため、最新の料金と商用プランは料金ページで確認してください。このリポジトリで FMP の料金を掲載するのはここだけで、他のページはここへリンクします。

| プラン | 月払い | 年払い | レート上限 | 備考 |
|--------|--------|--------|------------|------|
| Basic（無料） | 無料 | -- | 250 回/日 | 日次データ、プロフィールと参照データ |
| Starter | $29/月 | $19.00/月 | 300 回/分 | 最大 5 年分の履歴、米国市場 |
| Premium | $69/月 | $49.00/月 | 750 回/分 | 最大 30 年分の履歴 |
| Ultimate | $139/月 | $99.00/月 | 3,000 回/分 | 全期間の履歴、グローバル市場 |

無料プランは、Basic に含まれるエンドポイントを使う少数銘柄のスクリーニングには十分です。株価スクリーナーは Basic に含まれません（下記参照）。有料プランの上限は分あたりで示されています。料金ページにはほかの制限も載っているので、大きな実行の前に確認してください。

プラン限定エンドポイント（2026-11 時点）:
stock/company screener と economic calendar のエンドポイントは Basic キーで HTTP 402 を返しました。

配当スクリーナーが詳細分析で使う銘柄別エンドポイント（ratios、income-statement、stock dividends、historical prices）も、#777 の検証で合成再現により HTTP 402 を返すことが報告されました。実際の Basic キーでは未確認です。これらのいずれかがプラン限定の場合、スクリーナーは候補 0 件ではなくプラン限定として報告します。

institutional-ownership（13F）データも同じキーでは利用できませんでした。データ自体が提供されない扱いで、HTTP エラーではありません。これらのエンドポイントに依存するスキルは、それらを含むプランが必要です。`site.financialmodelingprep.com/pricing-plans` を確認してください。

### FINVIZ Elite

配当スクリーナーの高速化（実行時間 70-80% 短縮）や Theme Detector の精度向上に利用します。

| プラン | 料金 | 備考 |
|--------|------|------|
| Elite月払い | $39.50/月 | リアルタイムデータ、高速API |
| Elite年払い | $299.50/年（約$24.96/月） | 年間割引あり |

**登録:** [https://elite.finviz.com/](https://elite.finviz.com/)

```bash
export FINVIZ_API_KEY=your_key_here
```

### Alpaca Trading

Portfolio Managerでライブ保有データを取得し、分析とリバランス案を作る場合は必須です。
この読み取り・分析用連携はブローカーへ注文を送信しません。売買には
人間が別途確認・執行する必要があります。

| プラン | 料金 | 備考 |
|--------|------|------|
| ペーパートレード | 無料 | シミュレーション環境、全API利用可能 |
| ライブトレード | 無料（手数料なし） | 株式・ETFの売買が可能 |

**登録:** [https://alpaca.markets/](https://alpaca.markets/)

```bash
export ALPACA_API_KEY="your_api_key_id"
export ALPACA_SECRET_KEY="your_secret_key"
export ALPACA_PAPER="true"  # ペーパートレードの場合
```

---

## 最初のスキルを試す - FinViz Screener

FinViz ScreenerはAPIキー不要で最も手軽に試せるスキルです。`trading-skills-screeners` プラグインに入っています。自然言語でスクリーニング条件を伝えるだけで、FinVizのフィルター付きURLを生成してChromeで開きます。

### 使用例

Claudeに以下のように話しかけてみてください：

```
EPS成長率25%以上で、SMA200の上にある銘柄を探して
```

### Claudeの動作

1. ユーザーの自然言語を解析し、FinVizフィルターコードに変換します
   - `fa_epsqoq_o25` (EPS QoQ成長率 > 25%)
   - `ta_sma200_pa` (SMA200の上)
2. 選択したフィルターを表形式で確認のため提示します
3. 確認後、URLを構築してChromeで結果ページを開きます

### 期待される出力

- Chromeブラウザに FinViz Screener の結果が表示されます
- 条件に合致する銘柄がテーブル形式で一覧表示されます
- Overview / Valuation / Financial / Technical 等のビューを切り替えて詳細を確認できます

> FinViz Screener の詳しい使い方は [FinViz Screener ガイド]({{ '/ja/skills/finviz-screener/' | relative_url }}) をご覧ください。
{: .tip }

---

## トラブルシューティング

### スキルが読み込まれない

| 原因 | 対処 |
|------|------|
| SKILL.md の `name` フィールドがフォルダ名と不一致 | `name` がフォルダ名と完全一致しているか確認 |
| スキルフォルダの配置場所が間違っている | Claude Code の Skills ディレクトリに正しくコピーされているか確認 |
| プラグインを入れたのにスキルが表示されない | `/plugin` でプラグインが入っていて有効か確認し、`/reload-plugins` を実行する |
| セッション開始後に最上位skillsディレクトリを新規作成した | Claude Codeを1度再起動する。既存skillsディレクトリ内の変更は自動検出される |

### APIキーエラー

```
ERROR: FMP API key not found. Set FMP_API_KEY environment variable or use --api-key argument.
```

**対処:**
1. 環境変数が正しく設定されているか確認: `test -n "${FMP_API_KEY:-}" && echo "FMP key configured"`
2. シェルの設定ファイル（`.zshrc` / `.bashrc`）に `export FMP_API_KEY=...` を追加して再読み込み
3. それでもダメな場合は `--api-key` 引数で直接渡す

### スクリプトエラー（依存パッケージ不足）

```
ModuleNotFoundError: No module named 'requests'
```

**対処:**

```bash
pip install requests beautifulsoup4 lxml pandas numpy yfinance
```

> 必要な依存パッケージはスキルによって異なります。各スキルガイドの「前提条件」セクションを確認してください。
{: .note }

### FMP API レートリミット

```
ERROR: 429 Too Many Requests - Rate limit exceeded
```

**対処:**
1. スクリプトは自動で60秒後にリトライします
2. 無料ティア（250回/日）の上限を超えた場合は、翌日（UTC午前0時）にリセットされます
3. `--max-candidates` パラメータで分析対象を減らすことで使用量を削減できます
4. 頻繁に使う場合は、FMP の有料プランを検討してください。最新の料金と上限は [FMP プラン](#fmp-plans) を参照してください
