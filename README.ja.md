# Claude Trading Skills

<p align="center">
<a href="https://www.star-history.com/tradermonty/claude-trading-skills"><picture><source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/badge?repo=tradermonty/claude-trading-skills&type=rank&theme=dark" /><img alt="Star History Rank" src="https://api.star-history.com/badge?repo=tradermonty/claude-trading-skills&type=rank" /></picture></a>
<a href="https://www.star-history.com/tradermonty/claude-trading-skills"><picture><source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/badge?repo=tradermonty/claude-trading-skills&type=trending&theme=dark" /><img alt="GitHub Trending Repository of the Day" src="https://api.star-history.com/badge?repo=tradermonty/claude-trading-skills&type=trending" /></picture></a>
</p>

**データ管理:** [プライバシー方針](docs/ja/privacy.md) · [セキュリティ方針](SECURITY.md)

Claude Trading Skills は、作者自身が AI を使って自分のトレードプロセスを改善したいと考えたことから始まりました。

Claude Trading Skills は、個人投資家・トレーダーの投資判断と、システマティック戦略の研究・検証を支える Claude Skills 集です。2本の柱があります。

- **投資・裁量トレード**: 長期投資、ETF、配当株を Core とし、相場環境が整ったときだけ Satellite として規律あるスイングトレードを行う。
- **Quant・戦略研究**: トレードのアイデアを仮説にし、データを確かめ、現実的なコストでバックテストし、結果を監査する。資金を投じるのは、その後にする。

目的は、AI に売買判断を丸投げすることではありません。市場確認、リスク管理、戦略研究、トレード計画、記録、振り返りを再現可能なプロセスにすることです。より良いトレード判断を支えるワークフロー、チェックリスト、振り返りの習慣は、共有された実践を通じて改善できると考えているため、オープンソースとして公開しています。

これは売買シグナル配信や利益保証のためのプロジェクトではありません。より良い判断プロセスを作りたいトレーダーのための道具箱です。

このプロジェクトの立ち位置は **first for self, open for others** です。まず作者自身が実際に使う実践的な workflow として作り、それを同じ制約を持つ人にも役立つ可能性があるものとして公開します。

📖 **ドキュメントサイト:** <https://tradermonty.github.io/claude-trading-skills/>

**プロジェクトビジョン:** [`PROJECT_VISION.ja.md`](PROJECT_VISION.ja.md) · [ワークフローの共有と振り返りのガイド](docs/dev/community.md)

English README is available at [`README.md`](README.md).

## 環境ごとの始め方

- **ブラウザで試す**　Claude の [TraderMonty Research](docs/ja/getting-started.md#claude-web-app-で試す-tradermonty-research-プラグイン) で米国株の分析、ニュースの整理、調査手法の選定ができます。スクリプト、Python、API キーは不要です。「Microsoft の直近の決算で利益率はどう変わった？ 今後のリスクは？」と聞いてみてください。プラグインや[ソース版](directory/edition.json)の18か月シナリオ分析が見つからない場合は、[`.skill` を個別にアップロード](#claudeウェブアプリで使う場合)できます。

- **市場データの API キーなしで試す**　[架空データでリスクを点検する実習](docs/ja/offline-quickstart.md)は、Python `>=3.11.5,<3.14` と `uv` で環境を整えた後、オフラインで実行できます。[入門用の5スキル](#api-キー不要の入口)のうち、騰落状況と上昇トレンドを調べる2つは公開 CSV をダウンロードします。

- **Claude Code で使う**　[マーケットプレイスのプラグイン](docs/ja/getting-started.md#claude-code-のプラグインとして入れるおすすめ)をすべて、または必要なものだけ導入できます。スキルごとの[前提条件](https://tradermonty.github.io/claude-trading-skills/ja/skills/)と [API 要件](docs/ja/skill-catalog.md#api要件マトリクス)を確認してください。

**[詳細スキル一覧](#詳細スキル一覧)** · [ドキュメントサイトでカテゴリ別に探す](https://tradermonty.github.io/claude-trading-skills/ja/skill-catalog/)

## 免責

このリポジトリは、教育、研究、プロセス改善を目的としたものです。金融助言、投資顧問、税務・法務助言、売買シグナル配信、ブローカー注文執行を提供するものではありません。投資・トレードには元本損失を含むリスクがあります。過去パフォーマンス、バックテスト、スクリーニング結果、レポート、AI が生成した分析は将来の成果を保証しません。最終的な売買判断、ポジションサイズ、税務・規制遵守、ブローカー利用判断は、すべてユーザー自身の責任です。

このプロジェクトは MIT License に基づき、**AS IS, WITHOUT WARRANTY**、つまり保証なしで提供されます。

## このリポジトリが向いている人

このリポジトリは、以下のような人に向いています。

- 投資に使える時間が限られている個人投資家
- 長期投資を土台にしつつ、相場が良いときだけスイングトレードも行いたい人
- 配当株、ETF、保有株を定期的に点検したい人
- 銘柄探しより先に、市場環境とリスクを確認したい人
- トレードを記録し、振り返りから改善したい人
- コスト、アウトオブサンプルの確認、すべての試行の記録を含めて、システマティック戦略のアイデアを検証したい人

実口座で動く自動売買ボット、売買シグナルの丸投げ、短期スキャルピングを主目的にする人向けではありません。研究系のスキルは戦略を検証・監査するもので、注文は出しません。

## おすすめの始め方

初めて使う場合は、以下のいずれかの運用ワークフローから始めてください。各リンクは [`workflows/`](workflows/) 以下の機械可読 manifest を指していて、使うスキル・判断ゲート・artifact の流れを順番通りに記述しています。

| 目的 | ワークフロー | 主要スキル | API プロファイル |
| --- | --- | --- | --- |
| 毎朝15分で相場を確認したい | [`market-regime-daily`](workflows/market-regime-daily.yaml) | market-breadth-analyzer, uptrend-analyzer, exposure-coach | API なし可 |
| 長期ポートフォリオを週次で見直したい | [`core-portfolio-weekly`](workflows/core-portfolio-weekly.yaml)（[実行例](examples/workflows/core-portfolio-weekly/sample-run/)） | portfolio-manager, kanchi-dividend-review-monitor, trader-memory-core | Alpaca 必須。手動 CSV は劣後フォールバック |
| 相場環境が許すときだけスイング候補を探す | [`swing-opportunity-daily`](workflows/swing-opportunity-daily.yaml)（[実行例](examples/workflows/swing-opportunity-daily/sample-run/)） | vcp-screener, drawdown-circuit-breaker, technical-analyst, position-sizer, trader-memory-core, pre-trade-discipline-gate | FMP 必須。リスク/規律ゲートはローカル state |
| 約定後にトレードを記録して学ぶ | [`trade-memory-loop`](workflows/trade-memory-loop.yaml) | trader-memory-core, signal-postmortem | API なし可 |
| 月次でパフォーマンスとルールを見直す | [`monthly-performance-review`](workflows/monthly-performance-review.yaml)（[実行例](examples/workflows/monthly-performance-review/sample-run/)） | trader-memory-core, signal-postmortem, backtest-expert | API なし可 |

### Quant・戦略研究の始め方

システマティック戦略を研究するなら、[`strategy-research-pipeline`](workflows/strategy-research-pipeline.yaml) から始めてください。日付を特定できるローカルの日足 OHLCV parquet ファイルを使い、オフラインで動きます。対象は米国株のロング側のアイデアで、有料 API は不要です。研究チケットとヒントを見つけるところまでを扱い、バックテストは別途実行します。

新しい研究スキルは experimental か beta の段階で、スキルごとに必要な入力があります。おおむね次の順で、1つずつ使えます。研究記録は最初に始め、最後まで追記し続けます。

1. `strategy-research-journal`: 検証の前に、仮説、検証の条件、ホールドアウト、探索の計画を記録する。試行、修正、ホールドアウトの閲覧、棄却は、そのつど追記する。後から取り込んだ記録は、事前の宣言として扱われない
2. `quant-method-selector`: 研究を設計し、手法とベースラインを選ぶ
3. `data-quality-checker`: 研究に使う前に、research_panel 1.0 のスナップショットを確かめる
4. `cross-sectional-edge-miner` / `event-edge-miner`: 確かめたスナップショットで証拠を探す。`event-edge-miner` は決算後ドリフトを扱い、発表時刻とコンセンサスの履歴も必要
5. `manifoldbt-backtester`: 単一銘柄・ロングのみの単純なルールを、手数料とスリッページを含めて OHLCV の CSV か Parquet でバックテストし、`backtest-expert` で採点する。ルールは SMA、EMA、RSI のいずれかで、`pip install manifoldbt` が必要
6. `trading-strategy-auditor`: 完了したバックテストを監査する。標準監査 (Standard Audit) には、日付付きの NAV か純リターンの系列と、比較対象の系列が必要。manifoldbt の JSON に入っているのは集計指標だけ
7. `strategy-research-journal`: 試行回数、ホールドアウトの保護、棄却を点検し、採用か棄却かを理由とともに記録する。研究としての判定は監査のスキルが出す

今は、それぞれを別々に実行します。1つのワークフローにつなぎ、実例を付けることは[ロードマップ](PROJECT_VISION.ja.md#15-短期優先事項)にあります。

監査判定が `SHADOW_REVIEW_CANDIDATE` で阻害要因がなければ、観測を始める前にフォワードテスト計画を登録し、人の承認を得ます。[研究用シャドー観測](workflows/research-shadow-monitoring.yaml)では、手元の記録と取引カレンダーを照合し、観測漏れとシグナルがなかった日を区別します。発注せずに記録を点検する手順は[オフライン実行ガイド](docs/dev/research-shadow-monitoring.md)を参照してください。

manifest の読み方や手動実行手順は [`workflows/README.md`](workflows/README.md) を参照してください。「自分の状況にどのワークフローが合うか」を 1 ページで知りたい場合は [ワークフローの選び方](docs/ja/find-your-workflow.md)（[English](docs/en/find-your-workflow.md)）を参照してください。

初めて使う場合は、[最初の1週間](docs/ja/your-first-week.md)（[English](docs/en/your-first-week.md)）で、インストール、有料データAPI不要の相場確認、最初のジャーナル登録、最初の週次レビューまで順に進めてください。

### 出力イメージ

設定前に確認できる、架空データによる出力例です。現在の相場情報や売買指示ではありません。

画像を選ぶと原寸のSVGを開けます。スマートフォンでは開いた後に拡大できます。

[![架空の毎朝15分の確認目標に対し、必要な3スキルと有料API不要の経路を示すNavigatorの出力例](docs/assets/previews/navigator-recommendation.svg)](docs/assets/previews/navigator-recommendation.svg)

**ワークフローを選ぶ:** [Trading Skills Navigator](docs/ja/skills/trading-skills-navigator.md)が目的に合う開始経路を提案します。

[![架空のスコアから計算したエクスポージャー上限36%、REDUCE_ONLY、重要入力不足によるLOWの信頼度を示す出力例](docs/assets/previews/market-posture.svg)](docs/assets/previews/market-posture.svg)

**相場リスクを確認する:** [市場レジーム日次ワークフロー](workflows/market-regime-daily.yaml)は、人間が確認するための方針を示します。注文は行いません。

[![架空の決済済み4取引を使い、勝率50%と実現損益プラス75ドルを示す週次振り返りの出力例](docs/assets/previews/weekly-digest.svg)](docs/assets/previews/weekly-digest.svg)

**決済済み取引を振り返る:** [Weekly Performance Digest](docs/ja/skills/weekly-performance-digest.md)は実現損益と改善点を整理します。

**自分で試す:** [オフライン・クイックスタート](docs/ja/offline-quickstart.md)で、プレビューから架空レポート、Navigatorへ進めます。APIキーは不要です。

### 実際に必要な費用

Claude WebのSkillsは現在Free、Pro、Max、Team、Enterpriseで利用できます。
利用条件は変更される可能性があるため、Anthropicの
[最新のSkillsヘルプ](https://support.claude.com/en/articles/12512180-use-skills-in-claude)
を確認してください。Claude Codeには別のアカウント要件があり、Claude.aiのFreeプラン
には含まれません。詳細は
[Claude Codeセットアップガイド](https://code.claude.com/docs/en/getting-started)
を確認してください。FMP、FINVIZ Elite、Alpacaなどのデータ/API・ブローカー連携は
任意または特定ワークフローだけの要件です。下の5スキルの入口は公開CSV、チャート画像、
ローカルファイルで動くため、有料の市場データAPI契約は不要です。

### API キー不要の入口

FMP / FINVIZ / Alpaca の有料サブスクをまだ持っていない場合は、まずこの5つのスキルを手動で回してください。

1. `market-breadth-analyzer` — 公開 CSV による breadth スコア、API キー不要
2. `uptrend-analyzer` — 公開 CSV の uptrend 比率、API キー不要
3. `position-sizer` — 純粋計算、I/O なし
4. `trader-memory-core` — ローカル YAML での journaling
5. `signal-postmortem` — レビューフレームワーク

この導線だけで「相場確認 → ポジションサイズ → トレード記録 → レビュー」の最小ループが**有料データ API なし**で回せます。ただし「API なし」は「外部データなし」ではなく、公開 CSV・チャート画像・ローカルファイルは依然として必要です。各スキルの正確な入力要件は [`skills-index.yaml`](skills-index.yaml) の `integrations:` 欄を参照してください。

> **正本（canonical source）:** [`skills-index.yaml`](skills-index.yaml) が全スキルメタデータの正本です。本 README・`CLAUDE.md`・docs 側との内容差があった場合は index 側が正です。マルチスキル導線についても同様で、[`workflows/*.yaml`](workflows/) が正本です。

## リポジトリ構成
- `skills/<skill-name>/` – 各スキルのソースフォルダ。`SKILL.md`、参照資料、補助スクリプトが含まれます。
- `skills-index.yaml` – 全スキルのメタデータ正本（id・カテゴリ・integrations・workflows 参照）。
- `workflows/` – Core + Satellite 運用ワークフローの manifest 群（正本、`--strict-workflows` で validator 検証済み）。
- `skill-packages/` – Claudeウェブアプリの**Skills**タブへそのままアップロードできる`.skill`パッケージ置き場。
- `docs/` – ドキュメントサイトのコンテンツ、生成済みスキルページ、`docs/dev/metadata-and-workflow-schema.md`（スキーマ仕様書）。
- `scripts/` – リポジトリ全体の自動化・保守スクリプト。validator や bootstrap helper を含む。
- `skillsets/` – 目的別のインストール単位。主要 goal ごとに required / recommended / optional skills を定義します（6 skillset 実装済み: market-regime, core-portfolio, dividend-income, swing-opportunity, trade-memory, strategy-research。Navigator が参照）。

## はじめに

初めて利用する場合は、プラン・費用・安全性・機能範囲をまとめた
[よくある質問](docs/ja/faq.md)を先に確認してください。

更新時は [変更履歴](CHANGELOG.md) と [リリース互換性・移行ポリシー](docs/dev/release-compatibility.md) を確認してください。

### Claudeウェブアプリで使う場合
1. [最新のリリース](https://github.com/tradermonty/claude-trading-skills/releases/latest)から、使いたいファイル（例 `position-sizer.skill`）と同じタグの `SHA256SUMS` をダウンロードし、アップロード前に[ハッシュを確認](docs/dev/release-compatibility.md#verify-one-download)します。
   まだリリースがない場合は、[スキル一覧](https://github.com/tradermonty/claude-trading-skills/tree/main/skill-packages)でファイルを開き、**Download raw file** を押します。`main` は開発版です。関連ファイルは同じコミットから取得してください。
2. 個人アカウントでは**Settings > Capabilities**を開き、**Code execution and file creation**を有効にします。Team/Enterpriseでは組織オーナーによる有効化が必要な場合があります。
3. **Customize > Skills**でダウンロードした `.skill` ファイルをアップロードし、一覧への表示を確認して、必要に応じて有効化します（Anthropicの[最新のSkillsヘルプ](https://support.claude.com/en/articles/12512180-use-skills-in-claude)も参照）。

> 注意: GitHubの**Code > Download ZIP**で得られるリポジトリ全体のZIPは、スキルやプラグインのパッケージではなく、アップロードには使えません。スキルごとの`.skill`ファイルをアップロードするか、[エージェント向けスキルマーケットプレイスの導入](#エージェント向けスキルマーケットプレイスの導入)の手順でテーマ別プラグインを導入してください。

### Claude Code（デスクトップ/CLI）で使う場合
1. このリポジトリをクローン、もしくはダウンロードします。
2. 使いたいスキルのフォルダ（例: `backtest-expert`）を、個人利用なら`~/.claude/skills/`、プロジェクト内だけなら`.claude/skills/`へコピーします（[Claude Codeセットアップガイド](https://code.claude.com/docs/en/getting-started)も参照）。
3. 既存のskillsディレクトリ内の変更は自動検出されます。セッション開始後に最上位skillsディレクトリを新規作成した場合だけ再起動します。

> ヒント: `.skill`パッケージはソースフォルダから生成しますが、テストとローカルビルド成果物は除外します。スキルをカスタマイズする場合はソースフォルダを編集し、ウェブアプリ向けに配布するときは`python3 scripts/package_skills.py --skill <skill-name>`を実行してください。

### エージェント向けスキルマーケットプレイスの導入

エントリポイントは [`.agents/plugins/marketplace.json`](.agents/plugins/marketplace.json) です。`analysis` / `screeners` / `backtesting` / `portfolio` の4プラグインは、[`plugins/`](plugins/) 配下にスキルの実体コピーを持ちます（シンボリックリンクなし）。[`skills/`](skills/) からの同期により、Codex などプラグインルート内でパス解決するインストーラでも読み込めます。

プラグインが配布するスキルを編集したら、コピーを再生成してください:

```sh
python3 scripts/sync_plugin_skills.py
python3 scripts/sync_plugin_skills.py --check
```

```sh
# .agents/plugins/marketplace.json を読むエージェント:
# このリポジトリを marketplace として追加し、例:
# trading-skills-analysis@claude-trading-skills をインストール
```

Claude Code / Codex 用マニフェストもあります（二次的な経路）:

```sh
codex plugin marketplace add tradermonty/claude-trading-skills
codex plugin add trading-skills-analysis@claude-trading-skills

claude plugin marketplace add tradermonty/claude-trading-skills
claude plugin install trading-skills-analysis@claude-trading-skills
```

必要に応じて `trading-skills-screeners` / `trading-skills-backtesting` / `trading-skills-portfolio` に置き換えます。Portfolio Manager 向けの Alpaca MCP はサードパーティです（[セットアップ](skills/portfolio-manager/references/alpaca-mcp-setup.md)）。本リポジトリは `.mcp.json` を同梱しません。

portfolio パックには、仮説エクスポート時に必要な `edge-candidate-agent` も同梱します。各スキルが宣言する Python 依存は別途インストールしてください。リポジトリ向けのツールには操作対象のリポジトリが必要です。プラグインキャッシュから使う場合、trader-memory ランチャーでは `CLAUDE_TRADING_SKILLS_REPO` に完全なチェックアウトを指定し、ワークフロー検証では `--claude-md` と `--skills-dir` を指定してください。

## サポート対象プラットフォーム

共有プロジェクト環境は Linux / Windows / macOS 上の **Python 3.11〜3.13** をサポートします。パッケージ化された単体スキルは **Python 3.9** のソース互換性を維持します。
*supported* とみなす組合せは CI で実際に検証されているものだけです。この範囲内で
検証されていない組合せはベストエフォート扱いとなり未確認です。正確なサポート行列と
強制方法は [docs/dev/compatibility-matrix.md](docs/dev/compatibility-matrix.md) を参照してください。

## コンパニオン・ワークパッケージ

すぐに使えるエージェント型ワークフローが必要であれば、コンパニオンリポジトリの
[Hermes Trading Research Agent Work Package](https://github.com/tradermonty/hermes-trading-research-agent-work-package)
を参照してください。

本リポジトリのスキル群を Hermes プロファイルにまとめ、`/pre-market-routine`、`/after-close-review`、
`/trade-journal`、`/weekly-portfolio-review`、`/monthly-performance-review` のような目的別の
スラッシュコマンドルーチンとして実運用できます。

これはリサーチ・ジャーナリング・リスクレビューを支援するアシスタントであり、**自動売買システムではありません**。
発注を行わず、シグナル配信サービスでもなく、隠れた定期ジョブも実行しません。
**最終的な意思決定は常に人間が行います**。

## 主要スキル領域

このリポジトリには、以下の領域のスキルが含まれます。

| 領域 | 代表スキル |
| --- | --- |
| Market Regime | `market-breadth-analyzer`, `uptrend-analyzer`, `exposure-coach` |
| Core Portfolio | `portfolio-manager`, `us-undervalued-growth-screener` |
| Dividend Income | `kanchi-dividend-sop`, `value-dividend-screener`, `dividend-growth-pullback-screener` |
| Swing Opportunities | `vcp-screener`, `canslim-screener`, `breakout-trade-planner` |
| Trade Planning | `position-sizer`, `technical-analyst`, `pre-trade-discipline-gate` |
| Trade Memory | `trader-memory-core`, `signal-postmortem` |
| Strategy Research | `backtest-expert`, `edge-pipeline-orchestrator` |
| Advanced Satellite | `parabolic-short-trade-planner`, `earnings-trade-analyzer`, `options-strategy-advisor` |

以下の詳細カタログは `skills-index.yaml` から `scripts/generate_catalog_from_index.py` で**自動生成**されます。スキル説明を更新する場合は `skills-index.yaml` を編集してから generator を再実行（`python3 scripts/generate_catalog_from_index.py`）してください。より見やすい一覧はドキュメントサイトを参照してください。スキルのライフサイクル・テストカバレッジ・実行時ヘルスの自動生成一覧は[品質ダッシュボード](https://tradermonty.github.io/claude-trading-skills/ja/quality-dashboard/)を参照してください。

## 詳細スキル一覧

> **翻訳方針:** 本カタログはカテゴリ見出しと表ラベルのみ日本語化しています。サマリ・依存・ステータスの本文は `skills-index.yaml` の英語正本をそのまま表示します。本文の日本語化は将来対応予定です（index 側に `summary_ja` 等のフィールドを追加するか、別のローカライズ層を設ける方向で検討中）。

<!-- skills-index:start name="catalog-ja" -->
<!-- 本セクションは skills-index.yaml から scripts/generate_catalog_from_index.py で自動生成されます。手動編集せず、index を更新して generator を再実行してください。 -->

### 相場環境（Market Regime）

| スキル | サマリ | 依存 | 運用ロール | ステータス |
|---|---|---|---|---|
| **Breadth Chart Analyst** (`breadth-chart-analyst`) | This skill should be used when analyzing market breadth charts, specifically the S&P 500 Breadth Index (200-Day MA based) and the US Stock Market Uptrend Stock Ratio charts. | `chart_image` **required** | standalone | production |
| **Breakout Breadth Analyzer** (`breakout-breadth-analyzer`) | Measure how often recent US-stock 63-session high breakouts kept a gain after costs five sessions later, pooled over 20 sessions, with point-in-time data checks. | `csv_input` optional, `local_calculation` —, `fmp` optional | standalone | experimental |
| **COT Contrarian Detector** (`cot-contrarian-detector`) | Detects crowded speculative (large-speculator) positioning in CFTC futures markets using Commitment of Traders data, implementing step 1 of Jason Shapiro's contrarian methodology. | `fmp` **required** | workflow_step | production |
| **Crypto Regime Analyzer** (`crypto-regime-analyzer`) | Quantifies crypto market regime health (0-100 composite, 100 = risk-on) from six components using free keyless public data. | `coingecko` **required**, `binance_funding` _recommended_, `prices_json` optional | standalone | beta |
| **Downtrend Duration Analyzer** (`downtrend-duration-analyzer`) | Analyze historical downtrend durations and generate interactive HTML histograms showing typical correction lengths by sector and market cap. | `fmp` **required** | research_only | production |
| **Exposure Coach** (`exposure-coach`) | Generate a one-page Market Posture summary with net exposure ceiling, growth-vs-value bias, participation breadth, and new-entry-allowed vs cash-priority recommendation by integrating signals from breadth, regime, and flow analysis skills. | `local_calculation` — | workflow_step | production |
| **FTD Detector** (`ftd-detector`) | Detects Follow-Through Day (FTD) signals for market bottom confirmation using William O'Neil's methodology. | `fmp` **required** | standalone | production |
| **IBD Distribution Day Monitor** (`ibd-distribution-day-monitor`) | Detect IBD-style Distribution Days for QQQ/SPY (close down at least 0.2% on higher volume), track 25-session expiration and 5% invalidation, count d5/d15/d25 clusters, classify market risk (NORMAL/CAUTION/HIGH/SEVERE), and emit TQQQ/QQQ... | `fmp` **required** | standalone | production |
| **Macro Regime Detector** (`macro-regime-detector`) | Detect structural macro regime transitions (1-2 year horizon) using cross-asset ratio analysis. | `yfinance` **required**, `fmp` optional | workflow_step | production |
| **Market Breadth Analyzer** (`market-breadth-analyzer`) | Quantifies market breadth health using TraderMonty's public CSV data. | `public_csv` **required** | workflow_step | production |
| **Market Environment Analysis** (`market-environment-analysis`) | Comprehensive market environment analysis and reporting tool. | `websearch` **required**, `chart_image` optional | workflow_step | production |
| **Market News Analyst** (`market-news-analyst`) | This skill should be used when analyzing recent market-moving news events and their impact on equity markets and commodities. | `websearch` **required** | workflow_step | production |
| **Market Top Detector** (`market-top-detector`) | Assesses heuristic market top risk using O'Neil Distribution Days, Minervini Leading Stock Deterioration, and Monty Defensive Sector Rotation. | `fmp` **required**, `public_csv` optional | workflow_step | production |
| **News Reaction Failure Analyzer** (`news-reaction-failure-analyzer`) | Judges whether a market failed to react to news favorable to a crowded speculative position, implementing step 2 of Jason Shapiro's contrarian methodology with a Monte-Carlo-verified drift-significance verdict test. | `fmp` **required**, `websearch` **required** | workflow_step | production |
| **Sector Analyst** (`sector-analyst`) | This skill should be used when analyzing sector rotation patterns and market cycle positioning. | `chart_image` **required** | workflow_step | production |
| **Uptrend Analyzer** (`uptrend-analyzer`) | Analyzes market breadth using Monty's Uptrend Ratio Dashboard data to diagnose the current market environment. | `public_csv` **required** | workflow_step | production |
| **US Market Bubble Detector** (`us-market-bubble-detector`) | Evaluates market bubble risk through quantitative data-driven analysis using the revised Minsky/Kindleberger framework v2.1. | `user_input` **required** | standalone | production |

### コアポートフォリオ（Core Portfolio）

| スキル | サマリ | 依存 | 運用ロール | ステータス |
|---|---|---|---|---|
| **Portfolio Manager** (`portfolio-manager`) | Comprehensive portfolio analysis using Alpaca MCP Server integration to fetch holdings and positions, then analyze asset allocation, risk metrics, individual stock positions, diversification, and generate rebalancing recommendations. | `alpaca` optional | workflow_step | production |
| **US Undervalued Growth Screener** (`us-undervalued-growth-screener`) | Screen and rank US-listed small- and mid-cap undervalued-growth stocks with a generated stable-first FMP client, persistent SQLite cache, adaptive listing enumeration, FY1 estimate normalization, verified 20-day liquidity, deterministic four-lane discovery, forward same-basis valuation, standard and SBC-adjusted FCF, dilution, peer, cycle and LOE controls, strict final evaluation, prepublication audit, and a self-contained evidence bundle. | `fmp` _recommended_, `alternate_market_data` optional, `sec_edgar` **required**, `company_ir` **required**, `official_macro` **required**, `local_calculation` — | standalone | beta |

### 配当インカム（Dividend Income）

| スキル | サマリ | 依存 | 運用ロール | ステータス |
|---|---|---|---|---|
| **Dividend Growth Pullback Screener** (`dividend-growth-pullback-screener`) | Use this skill to find high-quality dividend growth stocks (12%+ annual dividend growth, 1.5%+ yield) that are experiencing temporary pullbacks, identified by RSI oversold conditions (RSI ≤40). | `fmp` **required**, `finviz` _recommended_ | workflow_step | production |
| **Dividend Growth Ranker** (`dividend-growth-ranker`) | Ranks regular dividend growth over four completed calendar years with the fixed G1 rules, auditable exclusions, and up to ten 10% target weights plus a BIL remainder. Offline research screen. | `snapshot_json` **required**, `local_calculation` —, `fmp_mcp` optional | standalone | beta |
| **Japan Trader Tax Guide** (`japan-trader-tax-guide`) | Educational guide for Japan-resident solo traders holding US stocks and ETFs covering New NISA vs tokutei-kouza placement, 10% US dividend withholding and foreign tax credit interplay, and swing-trade capital-gains basics. Not tax advice. | `local_calculation` — | standalone | beta |
| **Kanchi Dividend Review Monitor** (`kanchi-dividend-review-monitor`) | Monitor dividend portfolios with Kanchi-style forced-review triggers (T1-T6) and convert anomalies into OK/WARN/REVIEW states without auto-selling. | `fmp` _recommended_ | workflow_step | production |
| **Kanchi Dividend SOP** (`kanchi-dividend-sop`) | Convert Kanchi-style dividend investing into a repeatable US-stock operating procedure. | `fmp` _recommended_ | workflow_step | production |
| **Kanchi Dividend US Tax Accounting** (`kanchi-dividend-us-tax-accounting`) | Provide US dividend tax and account-location workflow for Kanchi-style income portfolios. | `local_calculation` — | workflow_step | production |
| **Value Dividend Screener** (`value-dividend-screener`) | Screen US stocks for high-quality dividend opportunities combining value characteristics (P/E ratio under 20, P/B ratio under 2), attractive yields (3% or higher), and consistent growth (dividend/revenue/EPS trending up over 3 years). | `fmp` **required**, `finviz` _recommended_ | workflow_step | production |

### スイング候補（Swing Opportunity）

| スキル | サマリ | 依存 | 運用ロール | ステータス |
|---|---|---|---|---|
| **Breakout Trade Planner** (`breakout-trade-planner`) | Generate Minervini-style breakout trade plans from VCP screener output with worst-case risk calculation, portfolio heat management, and Alpaca-compatible order templates (stop-limit bracket for pre-placement, limit bracket for post-confi... | `local_calculation` — | workflow_step | production |
| **CANSLIM Screener** (`canslim-screener`) | Screen US stocks using William O'Neil's CANSLIM growth stock methodology. | `fmp` **required** | workflow_step | production |
| **Finviz Screener** (`finviz-screener`) | Build and open FinViz screener URLs from natural language requests. | `finviz` optional | standalone | production |
| **Relative Strength Ranker** (`relative-strength-ranker`) | Rank a declared US-stock universe using dated adjusted prices, actual cross-sectional percentiles, and auditable coverage. | `snapshot_json` **required**, `local_calculation` —, `fmp` optional, `fmp_mcp` optional | standalone | beta |
| **Stockbee Exhaustion Hammer Screener** (`stockbee-exhaustion-hammer-screener`) | Screen US stocks for Stockbee-style selling-exhaustion hammer candidates using quality/liquidity gates, prior momentum, pullback depth, undercut/reclaim, hammer geometry, volume confirmation, market gate, and risk-distance filters. | `fmp` **required**, `prices_json` optional, `profiles_json` optional, `local_calculation` — | workflow_step | beta |
| **Stockbee Momentum Burst Screener** (`stockbee-momentum-burst-screener`) | Screen US stocks for Stockbee-style 3-5 day momentum burst candidates using 4% breakout, dollar breakout, range expansion, volume expansion, setup quality, and risk-distance filters. | `fmp` **required**, `prices_json` optional, `local_calculation` — | workflow_step | beta |
| **Theme Detector** (`theme-detector`) | Detect and analyze trending market themes across sectors. | `fmp` optional, `finviz` _recommended_ | workflow_step | production |
| **VCP Intraday Entry** (`vcp-intraday-entry`) | Check a frozen daily VCP plan against completed US regular-session 5-minute bars and same-slot relative volume, as offline signal, replay or alert-only live checks. Never submits orders. | `snapshot_json` **required**, `planner_screener_json` optional | standalone | beta |
| **VCP Screener** (`vcp-screener`) | Screen S&P 500 or all US-listed stocks for Mark Minervini's VCP and related bases, with a Focus List and breakouts-today flags. | `fmp` **required** | workflow_step | production |

### トレード計画（Trade Planning）

| スキル | サマリ | 依存 | 運用ロール | ステータス |
|---|---|---|---|---|
| **Contrarian Setup Gate** (`contrarian-setup-gate`) | Offline synthesis gate that combines COT crowding, news-reaction failure, and weekly price-action confirmation into one actionable setup_status via a fail-closed precedence state machine, implementing the decision center of Jason Shapiro's contrarian methodology. | `local_calculation` — | workflow_step | production |
| **Drawdown Circuit Breaker** (`drawdown-circuit-breaker`) | Account-level circuit breaker that reads trader-memory-core state and decides whether new trade risk is allowed today using daily loss limits, losing-streak cooldowns, and weekly/monthly drawdown halts. | `local_calculation` — | workflow_step | production |
| **Exit Manager** (`exit-manager`) | Evaluate exit rules for saved long positions without placing broker orders. Reject invalid snapshots and return decisions with reasons. | `user_input` **required** | standalone | production |
| **Futures Position Sizer** (`futures-position-sizer`) | Calculate contract-based futures position sizes from a direction, entry, and stop-loss, using a verified 23-market contract-spec table (multiplier, tick size, tick value), implementing step 4 of Jason Shapiro's contrarian pipeline. | `local_calculation` — | workflow_step | production |
| **Position Sizer** (`position-sizer`) | Calculate risk-based position sizes for long stock trades. | `local_calculation` — | workflow_step | production |
| **Pre-Trade Discipline Gate** (`pre-trade-discipline-gate`) | Offline manual-execution checklist gate that blocks planless, oversized, revenge-risk, market-regime-blocked, or circuit-breaker-blocked entries and journals the result. | `local_calculation` — | workflow_step | production |
| **Technical Analyst** (`technical-analyst`) | This skill should be used when analyzing weekly price charts for stocks, stock indices, cryptocurrencies, or forex pairs. | `chart_image` **required**, `fmp` optional | workflow_step | production |
| **US Stock Analysis** (`us-stock-analysis`) | Comprehensive US stock analysis including fundamental analysis (financial metrics, business quality, valuation), technical analysis (indicators, chart patterns, support/resistance), stock comparisons, and investment report generation. | `user_input` **required**, `websearch` **required** | standalone | production |
| **Volatility Target Sizer** (`volatility-target-sizer`) | Computes a volatility-targeted holding weight and the trade quantity to reach it from a price CSV, with user-chosen target volatility, cap, no-trade band and optional trend multiplier. Sizing arithmetic only; not a trading signal. | `local_calculation` — | standalone | experimental |

### トレード記録（Trade Memory）

| スキル | サマリ | 依存 | 運用ロール | ステータス |
|---|---|---|---|---|
| **Signal Postmortem** (`signal-postmortem`) | Record and analyze post-trade outcomes for signals generated by edge pipeline and other skills. | `local_calculation` —, `fmp` optional | workflow_step | production |
| **Stockbee Setup Fluency Trainer** (`stockbee-setup-fluency-trainer`) | Build a Stockbee-style setup model book from momentum-burst screener candidates, then update 3-day and 5-day forward outcomes with MFE/MAE, stop-hit status, outcome tags, and cohort statistics. | `prices_json` optional, `fmp` optional, `local_calculation` — | workflow_step | beta |
| **Trade Hypothesis Ideator** (`trade-hypothesis-ideator`) | Rank hypotheses from market data or trade logs, design a strategy from a goal, or validate a research blueprint offline. Only unlinked cards qualify for YAML export. | `local_calculation` — | workflow_step | production |
| **Trade Performance Coach** (`trade-performance-coach`) | Review closed trades, partial exits, and monthly aggregates for process adherence, risk discipline, execution quality, and evidence-based trading behavior patterns, then produce next-session operating rules. | `local_calculation` — | workflow_step | production |
| **Trader Memory Core** (`trader-memory-core`) | Track investment theses across their lifecycle — from screening idea to closed position with postmortem. | `fmp` optional | workflow_step | production |
| **Weekly Performance Digest** (`weekly-performance-digest`) | Generate a weekly performance summary from closed trades with win rate, expectancy, and pattern analysis. | `local_calculation` — | standalone | production |

### 戦略リサーチ（Strategy Research）

| スキル | サマリ | 依存 | 運用ロール | ステータス |
|---|---|---|---|---|
| **Adaptive Position Sizer** (`adaptive-position-sizer`) | Test whether varying risk per trade improves Sharpe after costs without deepening drawdowns. Replay the same stock signals with fixed risk, a simple rule and Ridge regression. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **AI Judgment Backtester** (`ai-judgment-backtester`) | Replay intraday choices under the same capital limits, costs and execution rules. Compare recorded AI judgments with the original rules and a feature-only ranking. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **AI Trade Opportunity Ranker** (`ai-trade-opportunity-ranker`) | Rank a watchlist or shortlist independently for four intraday setups. Compare the original order with each review list using recorded answers or optional Jev judgments. | `user_input` **required**, `jev` optional | research_only | experimental |
| **Backtest Expert** (`backtest-expert`) | Expert guidance for systematic backtesting of trading strategies. | `user_input` **required** | workflow_step | production |
| **Blind Backtest Replication** (`blind-backtest-replication`) | Compare a frozen independent implementation with the author’s backtest after all reviewers submit. Identify the first mismatch and export A1 replay evidence. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Cross-Sectional Edge Miner** (`cross-sectional-edge-miner`) | Compare three equity signals with momentum on matched historical cohorts using rank IC, quintiles, next-open returns, costs and overlap-aware intervals. | `csv_input` **required** | research_only | experimental |
| **Edge Candidate Agent** (`edge-candidate-agent`) | Generate and prioritize US equity long-side edge research tickets from EOD observations, then export pipeline-ready candidate specs for trade-strategy-pipeline Phase I. | `fmp` optional | workflow_step | production |
| **Edge Concept Synthesizer** (`edge-concept-synthesizer`) | Abstract detector tickets and hints into reusable edge concepts with thesis, invalidation signals, and strategy playbooks before strategy design/export. | `local_calculation` — | internal_component | production |
| **Edge Hint Extractor** (`edge-hint-extractor`) | Extract edge hints from daily market observations and news reactions, with optional LLM ideation, and output canonical hints.yaml for downstream concept synthesis and auto detection. | `local_calculation` — | workflow_step | production |
| **Edge Pipeline Orchestrator** (`edge-pipeline-orchestrator`) | Orchestrate the full edge research pipeline from candidate detection through strategy design, review, revision, and export. | `local_calculation` — | research_only | production |
| **Edge Signal Aggregator** (`edge-signal-aggregator`) | Aggregate and rank signals from multiple edge-finding skills (edge-candidate-agent, theme-detector, sector-analyst, institutional-flow-tracker) into a prioritized conviction dashboard with weighted scoring, deduplication, and contradicti... | `local_calculation` — | standalone | production |
| **Edge Strategy Designer** (`edge-strategy-designer`) | Convert abstract edge concepts into strategy draft variants and optional exportable ticket YAMLs for edge-candidate-agent export/validation. | `local_calculation` — | internal_component | production |
| **Edge Strategy Reviewer** (`edge-strategy-reviewer`) | Critically review strategy drafts from edge-strategy-designer for edge plausibility, overfitting risk, sample size adequacy, and execution realism. | `local_calculation` — | internal_component | production |
| **Event Edge Miner** (`event-edge-miner`) | Compare earnings surprises and initial price reactions with industry peers across four horizons using pre-release consensus, busy-day splits and delayed entries. | `csv_input` **required** | research_only | experimental |
| **Execution Feasibility Analyzer** (`execution-feasibility-analyzer`) | Replay orders against available prices, cash and settlement dates. Compare feasible fills with idealized results and export a ledger and A4 fills. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Forward Test Designer** (`forward-test-designer`) | Plan a forward test before it starts. Estimate the independent trades and calendar time needed to detect a worthwhile effect, check error rates with a seeded simulation and fix looks and stop rules. | `local_calculation` —, `user_input` **required** | workflow_step | experimental |
| **Genetic Strategy Search** (`genetic-strategy-search`) | Compare genetic and random searches for daily trading rules with equal trial budgets. Track failed attempts and check frozen finalists on separate validation data. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Intraday Market State Builder** (`intraday-market-state-builder`) | Reconstruct a watchlist from data received by a chosen cutoff. Separate closed and partial bars, flag stale or missing observations and estimate trade flow from quotes. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Lookahead Bias Tester** (`lookahead-bias-tester`) | Check whether removing or changing future data alters earlier decisions, orders or NAV. Report untested inputs and export A2 perturbation evidence. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **manifoldbt Backtester** (`manifoldbt-backtester`) | Runs a declarative strategy spec over OHLCV bars with the manifoldbt Rust engine and emits the eight inputs backtest-expert scores. | `manifoldbt` **required**, `ohlcv_file` **required** | research_only | beta |
| **MT5 Robot Tester** (`mt5-robot-tester`) | Batch-test MetaTrader 5 Expert Advisors through a resumable three-round local pipeline, rank results, and retain deterministic parameter and symbol learnings. | `mt5_local_files` **required**, `local_calculation` — | research_only | beta |
| **Portfolio Complement Search** (`portfolio-complement-search`) | Test one addition at a time against the same portfolio, cash and passive alternatives. Track every allocation and shortlist candidates for independent evaluation after costs. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Portfolio Ledger Reconciler** (`portfolio-ledger-reconciler`) | Rebuild daily cash, holdings and NAV from recorded fills, settlements and corporate actions. Trace the first discrepancy against independent snapshots to the relevant events. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Quant Method Selector** (`quant-method-selector`) | Select statistical, feature-analysis, machine-learning, and validation methods for trading research, with explicit baselines and implementation handoffs. | — | research_only | experimental |
| **Rebound Episode Analyzer** (`rebound-episode-analyzer`) | Group repeat signals within a decline. Compare first entries and add-ons under the same capital limit, match historical controls and check whether a few episodes dominate results. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Research Sequence Runner** (`research-sequence-runner`) | Resume an offline strategy study from verified results, track exclusions and freeze one candidate before releasing a final evaluation to a trusted runner. Review missing audit evidence. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Residual Edge Analyzer** (`residual-edge-analyzer`) | Separate strategy return performance into declared baseline exposure and residual edge using HAC regression, rolling stability, baseline sensitivity, and regime diagnostics. | `local_calculation` — | research_only | beta |
| **Scenario Analyzer** (`scenario-analyzer`) | Analyze 18-month scenarios from news headlines via scenario-analyst agent with strategy-reviewer second opinion; outputs primary/secondary/tertiary impact analysis and stock picks. | `websearch` **required** | workflow_step | production |
| **Stanley Druckenmiller Investment** (`stanley-druckenmiller-investment`) | Druckenmiller Strategy Synthesizer - Integrates 8 upstream skill outputs (Market Breadth, Uptrend Analysis, Market Top, Macro Regime, FTD Detector, VCP Screener, Theme Detector, CANSLIM Screener) into a unified conviction score (0-100),... | `local_calculation` — | workflow_step | production |
| **Start Date Risk Analyzer** (`start-date-risk-analyzer`) | Compare losses, drawdowns and recovery across starting months over 3, 6 and 12 months. Separate ongoing strategy history from independent new-account replays and flag missing observations. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Stockbee 20% Study** (`stockbee-20pct-study`) | Build a daily Stockbee-style +20%/-20% mover event study, classify catalysts and setup context, update forward outcomes, and export evidence-backed edge hints without treating movers as buy/sell signals. | `fmp` **required**, `prices_json` optional, `news_events_json` optional, `websearch` optional, `local_calculation` — | workflow_step | beta |
| **Strategy Ablation Analyzer** (`strategy-ablation-analyzer`) | Measure each rule's contribution by adding or removing it from a strategy. Compare paired net returns and drawdowns against cash and exposure-matched controls, and check interactions between rules. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Strategy Pivot Designer** (`strategy-pivot-designer`) | Detect backtest iteration stagnation and generate structurally different strategy pivot proposals when parameter tuning reaches a local optimum. | `local_calculation` — | research_only | production |
| **Strategy Portfolio Analyzer** (`strategy-portfolio-analyzer`) | Compare explicit fully funded long-only allocations of one capital across strategies with cash and passive controls, redundancy from returns and holdings, risk contributions and a crisis-benefit versus normal-drag split; never optimizes weights or authorizes trading. | `local_calculation` —, `user_input` **required** | research_only | beta |
| **Strategy Research Journal** (`strategy-research-journal`) | Keep an offline append-only journal of hypotheses, revisions, trials, rejections and holdout access across backtest rounds; counts attempts transparently and never authorizes trading. | `local_calculation` —, `user_input` **required** | workflow_step | beta |
| **Strategy Robustness Tester** (`strategy-robustness-tester`) | Compare reruns of a frozen strategy after small parameter changes, delayed fills, price noise and randomized entry timing. Check the baseline and flag missing trials before exporting sensitivity evidence. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Strategy Signal Library** (`strategy-signal-library`) | Evaluate six daily indicators and their conditions using only data available at each decision. Trace the source bars and explain why a result is true, false or unknown. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Trade Signal Monitor** (`trade-signal-monitor`) | Track intraday setups by symbol and strategy in watchlist order. See which candidates just appeared, which persisted and which expired while the feed was silent. | `local_calculation` —, `user_input` **required** | research_only | experimental |
| **Trading Strategy Auditor** (`trading-strategy-auditor`) | Audit a completed backtest by binding evidence files to the run, recomputing metrics from dated series, and ending with one research disposition; never authorizes live trading. | `local_calculation` —, `csv_input` **required** | workflow_step | beta |

### アドバンスト・サテライト（Advanced Satellite）

| スキル | サマリ | 依存 | 運用ロール | ステータス |
|---|---|---|---|---|
| **Earnings Trade Analyzer** (`earnings-trade-analyzer`) | Analyze recent post-earnings stocks using a 5-factor scoring system (Gap Size, Pre-Earnings Trend, Volume Trend, MA200 Position, MA50 Position). | `fmp` **required** | workflow_step | production |
| **Failed Rally Screener** (`failed-rally-screener`) | Track US stocks and ETFs after a heated weekly run-up and correction, flag failed rebounds, and record daily and weekly 20-period SMA breakdowns on completed bars. | `csv_input` optional, `fmp` optional | research_only | experimental |
| **Institutional Flow Tracker** (`institutional-flow-tracker`) | Use this skill to track institutional investor ownership changes and portfolio flows using 13F filings data. | `fmp` **required** | standalone | production |
| **Options Strategy Advisor** (`options-strategy-advisor`) | Options trading strategy analysis and simulation tool. | `fmp` optional | standalone | production |
| **Pair Trade Screener** (`pair-trade-screener`) | Statistical arbitrage tool for identifying and analyzing pair trading opportunities. | `fmp` **required** | standalone | production |
| **Parabolic Short Trade Planner** (`parabolic-short-trade-planner`) | Screen US equities for parabolic exhaustion patterns and generate conditional pre-market short plans, then evaluate intraday trigger fires from live 5-min bars. | `fmp` **required**, `alpaca` optional | standalone | production |
| **PEAD Screener** (`pead-screener`) | Screen post-earnings gap-up stocks for PEAD (Post-Earnings Announcement Drift) patterns. | `fmp` **required** | workflow_step | production |
| **Stockbee Episodic Pivot Analyzer** (`stockbee-episodic-pivot-analyzer`) | Analyze Stockbee-style Day 1 Episodic Pivot candidates from earnings, guidance, M&A, FDA, analyst, contract, product, short-squeeze, and story/theme catalysts using catalyst quality, gap/range expansion, volume shock, neglect/revaluation context, liquidity, and EP-day-low risk. | `catalyst_events_json` **required**, `fmp` optional, `local_calculation` — | workflow_step | beta |

### メタ / 開発ツール（Meta）

| スキル | サマリ | 依存 | 運用ロール | ステータス |
|---|---|---|---|---|
| **Data Quality Checker** (`data-quality-checker`) | Check market analysis documents and point-in-time equity panels, and compare snapshots across providers offline for differences in membership, prices, corporate actions and delistings. | `local_calculation` — | standalone | production |
| **Dual Axis Skill Reviewer** (`dual-axis-skill-reviewer`) | Review skills in any project using a dual-axis method: (1) deterministic code-based checks (structure, scripts, tests, execution safety) and (2) LLM deep review findings. | `local_calculation` — | workflow_step | production |
| **Earnings Calendar** (`earnings-calendar`) | This skill retrieves upcoming earnings announcements for US stocks using the Financial Modeling Prep (FMP) API. | `fmp` **required** | standalone | production |
| **Economic Calendar Fetcher** (`economic-calendar-fetcher`) | Fetch upcoming economic events and data releases using FMP API. | `fmp` **required** | standalone | production |
| **FXMacroData Calendar** (`fxmacrodata-calendar`) | Fetch official-source macro release-calendar events using FXMacroData for trade planning and event-risk filters. | `fxmacrodata` optional | standalone | beta |
| **Skill Designer** (`skill-designer`) | Design new Claude skills from structured idea specifications. | `local_calculation` — | internal_component | production |
| **Skill Idea Miner** (`skill-idea-miner`) | Mine Claude Code session logs for skill idea candidates. | `local_calculation` — | internal_component | production |
| **Skill Integration Tester** (`skill-integration-tester`) | Validate multi-skill workflows defined in CLAUDE.md by checking skill existence, inter-skill data contracts (JSON schema compatibility), file naming conventions, and handoff integrity. | `local_calculation` — | standalone | production |
| **Trading Skills Navigator** (`trading-skills-navigator`) | Recommend the right workflow, skillset, API profile, and setup path from a natural-language trading goal. | `local_calculation` — | standalone | production |
<!-- skills-index:end name="catalog-ja" -->

## 追加ワークフロー例

Core + Satellite の主導線は上記の「おすすめの始め方」にまとめています。以下は、Advanced Satellite やコントリビューター向けを含む追加の組み合わせ例です。

### 日次マーケット監視
1. **経済カレンダー取得**を使用して、今日の高インパクトイベント（FOMC、NFP、CPI発表）をチェック
2. **決算カレンダー**を使用して、今日決算発表する主要企業を特定
3. **マーケットニュースアナリスト**を使用して、夜間の展開と市場への影響をレビュー
4. **ブレッドチャートアナリスト**を使用して、全体的な市場の健全性とポジショニングを評価

### 週次戦略レビュー
1. **セクターアナリスト**でCSVデータを取得しローテーションパターンを識別（オプションでチャート画像を提供可）
2. **テクニカルアナリスト**を主要指数とポジションに使用して、トレンド確認
3. **マーケット環境分析**を使用して、包括的なマクロブリーフィングを実施
4. **米国市場バブル検出器**を使用して、投機的過熱とリスクレベルを評価

### 個別銘柄リサーチ
1. **米国株分析**を使用して、包括的なファンダメンタルおよびテクニカルレビューを実施
2. **決算カレンダー**を使用して、今後の決算日をチェック
3. **マーケットニュースアナリスト**を使用して、最近の企業固有ニュースとセクター展開をレビュー
4. **バックテストエキスパート**を使用して、ポジションサイジング前にエントリー/エグジット戦略を検証

### 戦略的ポジショニング
1. **スタンレー・ドラッケンミラー投資アドバイザー**を使用して、マクロテーマを識別
2. **経済カレンダー取得**を使用して、主要データリリース周辺のエントリータイミングを計る
3. **ブレッドチャートアナリスト**と**テクニカルアナリスト**を使用して、確認シグナルを取得
4. **米国市場バブル検出器**を使用して、リスク管理と利益確定ガイダンスを取得

### 決算モメンタムトレード
1. **決算トレードアナライザー**を使用して、直近決算のリアクション（ギャップ、トレンド、出来高、MA位置）をスコアリング
2. **PEADスクリーナー**（モードB）でアナライザー出力を入力として、PEADセットアップ（赤キャンドルプルバック→ブレイクアウトシグナル）を検出
3. **テクニカルアナリスト**を使用して、週足チャートパターンとサポート/レジスタンスレベルを確認
4. PEADスクリーナーの流動性フィルタでポジションサイジングの実現可能性を確認
5. SIGNAL_READY銘柄を監視し、明確なストップロス（赤キャンドル安値）と2Rターゲットでブレイクアウトエントリー

### かんち式配当ワークフロー（米国株）
1. **かんち式配当SOP**で5ステップ選定と買い条件を作成
2. **かんち式配当レビュー監視**で日次/週次/四半期の異常検知キューを運用
3. **かんち式配当 米国税務・口座配置**で口座配置と税務前提を固定
4. `REVIEW`判定は再度**かんち式配当SOP**へ戻して前提再評価

### スキル品質・自動化

- **データ品質チェッカー** (`data-quality-checker`)
  - マーケット分析ドキュメントやブログ記事の公開前にデータ品質を検証。
  - 5つのチェックカテゴリ: 価格スケール不整合（ETF vs 先物の桁数ヒント）、商品表記一貫性、日付曜日ミスマッチ（英語+日本語対応）、配分合計エラー（セクション限定）、単位不整合。
  - アドバイザリーモード — 問題を警告として表示、検出ありでもexit 0。最終判断は人間。
  - 全角文字（％、〜）、レンジ表記（50-55%）、年なし日付の年推定をサポート。
  - APIキー不要 — ローカルマークダウンファイルでオフライン動作。

- **スキルデザイナー** (`skill-designer`)
  - 構造化されたアイデア仕様から新しいスキルを設計するためのClaude CLIプロンプトを生成。
  - リポジトリ規約（構造ガイド、品質チェックリスト、SKILL.mdテンプレート）をプロンプトに埋め込み。
  - 既存スキル一覧を含めて重複を防止。スキル自動生成パイプラインのdailyフローで使用。
  - APIキー不要。

- **デュアルアクシス・スキルレビュアー** (`dual-axis-skill-reviewer`)
  - デュアルアクシス方式でスキル品質をレビュー: 決定論的オートスコアリング（構造、ワークフロー、実行安全性、成果物、テスト健全性）とオプションのLLMディープレビュー。
  - 5カテゴリ・オートアクシス（0-100）: メタデータ＆ユースケース (20)、ワークフローカバレッジ (25)、実行安全性＆再現性 (25)、サポート成果物 (10)、テスト健全性 (20)。
  - `knowledge_only`スキル（スクリプトなし、リファレンスのみ）を検出し、不公平なペナルティを回避するためにスコアリング基準を調整。
  - オプションのLLMアクシスで定性的レビュー（正確性、リスク、欠落ロジック、保守性）を実施。重み付けブレンドが可能。
  - `--all`で全スキル一括レビュー、`--skip-tests`でクイックトリアージ、`--project-root`で他プロジェクトのレビューに対応。
  - APIキー不要。

- **スキルアイデアマイナー** (`skill-idea-miner`)
  - Claude Codeセッションログからスキルアイデア候補をマイニングし、新規性・実現可能性・トレーディング価値でスコアリングして優先順位付きバックログを管理。
  - 週次スキル自動生成パイプラインで使用。手動実行も可能。
  - APIキー不要。

## コントリビューター向け自動化

自己改善・スキル自動生成パイプラインはメンテナー向けworkflowであり、
初心者向けトレード手順ではありません。挙動、副作用、手動コマンド、macOS定期実行は
[スキル自動化クイックスタート](docs/dev/skill-automation.ja.md)（[English](docs/dev/skill-automation.md)）を参照してください。

## カスタマイズと貢献
- トリガー説明や機能メモを調整する場合は、各フォルダ内の`SKILL.md`を更新してください。ZIP化する際はフロントマター`name`がフォルダ名と一致しているか確認してください。
- 環境構築、テスト、スキル追加の手順は[貢献ガイド](CONTRIBUTING.md)をご覧ください。投稿前に[行動規範](CODE_OF_CONDUCT.md)と[セキュリティ方針](SECURITY.md)もご確認ください。 [コミュニティガイドと手順の共有](docs/dev/community.md) · GitHub Discussions（準備中）
- 変更を配布する場合は、最新の内容を反映した`.skill`ファイルを`skill-packages/`に再生成してください。
  ```bash
  python3 scripts/package_skills.py --skill <skill-name>
  ```

## API要件

いくつかのスキルはデータアクセスのためにAPIキーが必要です：

<!-- skills-index:start name="api-requirements-ja" -->
<!-- Generated by scripts/generate_catalog_from_index.py; do not edit by hand. -->

各スキルの FMP・FINVIZ Elite・Alpaca 要件は、[skills-index.yaml](skills-index.yaml) から生成される[API要件マトリクス](docs/ja/skill-catalog.md#api要件マトリクス)を参照してください。資格情報を設定する前に、[個別スキルガイド](docs/ja/skills/index.md)で実行モード別の前提条件やオフラインの代替経路を確認してください。
<!-- skills-index:end name="api-requirements-ja" -->

### APIキー設定

**Financial Modeling Prep (FMP) API:**
- 無料ティア: 250リクエスト/日。無料プランが提供しないエンドポイントがあり、stock screener、経済カレンダー、13F 保有、一部の気配値エンドポイントを使うスキルは有料プランが必要です。詳細は [FMP プラン](https://tradermonty.github.io/claude-trading-skills/ja/getting-started/#fmp-plans) と API 要件マトリクスを参照してください
- 環境変数を設定: `export FMP_API_KEY=your_key_here`
- または、プロンプト時にコマンドライン引数でキーを提供

**Web検索（任意のバックエンド）:**
- `websearch` を必要とするスキル（`market-news-analyst` や `market-environment-analysis` など）は、デフォルトで組み込みの WebSearch / WebFetch ツールを使います。そのまま使い続けても動作は変わりません
- 代わりに、任意のWeb検索用MCPサーバーやCLIをClaudeの環境に追加することもできます。一例が [Firecrawl](https://www.firecrawl.dev/)（[インストール手順](https://docs.firecrawl.dev/mcp-server)）で、金融系のデータソースは [Firecrawl Alexandria](https://alexandria.firecrawl.dev/categories/finance) に掲載されています。別の例として [SpecStream](https://specstream.ai/)（[インストール手順](https://specstream.ai/docs/mcp/claude)）もあります。[SearchApi](https://www.searchapi.io/)（[インストール手順](https://www.searchapi.io/integrations/mcp)）もその一つです。[TinyFish](https://www.tinyfish.ai/)（[インストール手順](https://docs.tinyfish.ai/mcp-integration)）も同じように使えます。Apify MCPサーバー（[インストール手順](https://docs.apify.com/mcp)）では、[Google News Scraper](https://apify.com/khadinakbar/google-news-scraper) や [Google SERP Scraper](https://apify.com/khadinakbar/scrape-google-serp) などの検索用Actorを実行できます。Apifyアカウントが必要で、これらのActorは従量課金です
- スキルが自動でバックエンドを切り替えることはないため、追加したツールを使うようClaudeに指示してください

## 参考リンク
- Claude Skillsローンチ概要: https://www.anthropic.com/news/skills
- Claude Code Skillsガイド: https://docs.claude.com/en/docs/claude-code/skills
- Financial Modeling Prep API: https://financialmodelingprep.com/developer/docs
- 関連リポジトリ（サードパーティ補完ツール）: 米国株ウォッチリストの定期価格アラートには [us-watchlist-alerts](https://github.com/eli-alvarado/us-watchlist-alerts) も参照できます

質問や改善案があればissueを作成するか、各スキルフォルダにメモを残しておくと、後から利用するユーザーにもわかりやすくなります。

## Star History

<a href="https://www.star-history.com/?repos=tradermonty%2Fclaude-trading-skills&type=date&legend=top-left">
 <picture>
   <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=tradermonty/claude-trading-skills&type=date&theme=dark&legend=top-left" />
   <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/chart?repos=tradermonty/claude-trading-skills&type=date&legend=top-left" />
   <img alt="Star History Chart" src="https://api.star-history.com/chart?repos=tradermonty/claude-trading-skills&type=date&legend=top-left" />
 </picture>
</a>

## ライセンス

このリポジトリのすべてのスキルと参照資料は、教育および研究目的で提供されています。
