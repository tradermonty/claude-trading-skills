---
layout: default
title: CANSLIM Screener
grand_parent: 日本語
parent: スキルガイド
nav_order: 2
lang_peer: /en/skills/canslim-screener/
permalink: /ja/skills/canslim-screener/
---

# CANSLIM Screener
{: .no_toc }

William O'NeilのCANSLIM手法で米国成長株を7コンポーネントスコアリングするスキルです。
{: .fs-6 .fw-300 }

<span class="badge badge-api">FMP必須</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/canslim-screener.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/canslim-screener){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 概要

CANSLIM Screenerは、William O'Neilが著書「How to Make Money in Stocks」で体系化した成長株選定手法を実装したスキルです。過去数十年の歴史的大化け銘柄に共通する7つの特徴を定量的にスコアリングし、次のマルチバガー候補を識別します。

**Phase 3（現行バージョン）** では7コンポーネント全てを実装しており、CANSLIM手法の**100%カバレッジ**を達成しています。

### 7つのCANSLIMコンポーネント

| コンポーネント | 説明 | ウェイト |
|---------------|------|---------|
| **C** - Current Earnings | 四半期EPS/売上成長（前年同期比） | 15% |
| **A** - Annual Growth | 3年間のEPS CAGR（複合年間成長率） | 20% |
| **N** - Newness | 52週高値からの距離、ブレイクアウト検出 | 15% |
| **S** - Supply/Demand | 出来高ベースの蓄積/分配分析 | 15% |
| **L** - Leadership | マルチ期間 RS（3m/6m/12m vs 設定可能 benchmark、デフォルト ^GSPC） | 20% |
| **I** - Institutional | 機関投資家保有率、スーパーインベスター検出 | 10% |
| **M** - Market Direction | S&P 500 vs 50日EMAのトレンド判定 | 5% |

**解決する問題:**
- O'NeilのCANSLIM条件を手動でチェックする手間を自動化
- 主観を排除した定量的スコアリングで成長株を客観的に評価
- ベアマーケット保護（Mコンポーネント）により不適切なタイミングでの買いを防止

---

### 評価カバレッジ

JSON・Markdown の `evaluation_coverage` は `--top` 適用前の対象銘柄全体を集計します。
`complete` は設定された全必須コンポーネントを全銘柄で評価できた場合に限ります。
従来の代替スコアを使った銘柄が順位表に残る場合も、JSON の
`evaluation_unavailable` に未評価のコンポーネントと理由を記録します。
順位が表示されても、不完全な結果は判定不能として読んでください。
実測された年次 EPS の非正値は評価済みです。明示的な `--disable-rs` は L を
必須対象から除外し、Finviz による対応済みの機関保有比率の補完は有効な証拠として扱います。
L はベンチマーク比で採点された場合（`rs_scoring_path` が `weighted_relative` または
`legacy_relative`）のみ評価済みです。ペナルティ付きの絶対リターンによる代替採点では未評価のままです。

13F の保有機関数が欠測または不正な場合、`num_holders` は null、I は未評価となり、
総合スコアには暫定値として0点を使います。確認できた保有比率や機関の情報は残ります。
保有機関数が明示的に0で保有者一覧も空の場合は、実測値として扱います。

N は有効な quote の `avgVolume` を優先します。欠測・不正値の場合は S 用の90本の履歴を再利用し、
未完了の可能性がある最新足を除いた次の50本の出来高を平均します。これは定義済みの参照平均で、
プロバイダーの平均値の再現ではありません。追加のAPI呼び出しは行いません。
50本すべてが有限・非負の数値で、平均が正であることを要求します。JSON の
`avg_volume_source` は `quote` または `history_50_excluding_newest` を記録します。
当日の出来高が欠測、または平均を計測できない場合は breakout を不明（`null`）とし、N を未評価にします。
平均を計測できる場合、実測ゼロ出来高は評価済みの非ブレイクアウトです。ブレイクアウトには出来高比が1.4を厳密に超える必要があります。

A は4年分の売上のどれかが不明、または開始年の売上がゼロの場合に売上検証を未評価とします。
売上 CAGR は `null` とし、EPSだけの点数を保持して根拠のない買戻しペナルティは付けず、
カバレッジ上の A を未評価にします。実測の横ばい売上や終了年のゼロ売上には通常のペナルティを適用します。
Markdown に不足する検証を表示します。EPSだけの高得点を完全な評価と解釈せず、影響のある過去レポートは再実行してください。


## 2. 前提条件

> FMP APIキーが必要です。利用枠が残っていても機関投資家の保有データにアクセスできない場合があります。[FMP プラン]({{ '/ja/getting-started/' | relative_url }}#fmp-plans) でリクエスト上限と利用可能なエンドポイントをそれぞれ確認してください。
{: .api_required }

| 項目 | 要否 | 説明 |
|------|------|------|
| FMP APIキー | 必須 | 決算データ、株価、機関投資家データの取得 |
| Python 3.7+ | 必須 | スクリプト実行用 |
| `requests` | 必須 | FMP API通信 |
| `beautifulsoup4` | 必須 | Finviz機関投資家データのフォールバック取得 |
| `lxml` | 必須 | HTML解析 |

**インストール:**

```bash
pip install requests beautifulsoup4 lxml
```

**APIキー設定:**

```bash
export FMP_API_KEY=your_key_here
```

### FMPリクエスト数の見積もり

キャッシュが空で銘柄に重複がなく、直近の13F対象四半期を含め、すべてのリクエストが初回で成功する場合の目安です。

| 設定 | リクエスト数の見積もり |
|---|---:|
| 35銘柄、標準のRS | 3 + 35 × 8 = 283回 |
| 40銘柄、標準のRS | 3 + 40 × 8 = 323回 |
| 35銘柄、`--disable-rs` | 3 + 35 × 7 = 248回 |
| 35銘柄、`--rs-benchmark QQQ` | 4 + 35 × 8 = 284回 |

全銘柄で共用する市場データはS&P 500とVIXの現在値、S&P 500の価格履歴の計3回です。各銘柄では企業情報、現在値、四半期・年次の損益計算書、90本・365本の価格履歴、機関投資家の保有状況の集計と上位保有者一覧の計8回を見込みます。別のRSベンチマークを指定すると全体で1回増えます。RSを無効にするとこの追加取得と各銘柄の365本分の取得を省き、Lは50点に固定されます。

過去の四半期の照会、代替エンドポイントへの切り替え、再試行で回数が増え、キャッシュの再利用や途中終了で減る場合があります。CLIは実行前に見積もり、終了時にFMPへの実際のリクエスト試行回数を表示します。両方のレポートにも記録されます（JSONの `metadata.fmp_requests`）。試行回数には失敗を含み、Finvizへのリクエストは除きます。課金上の利用量はFMPのアカウントで、評価できなかった項目は `evaluation_coverage` で確認してください。

---

## 3. クイックスタート

### 最小限の実行

```bash
# デフォルト設定（S&P 500 トップ40銘柄、上位20件をレポート）
python3 skills/canslim-screener/scripts/screen_canslim.py --output-dir reports/
```

### カスタム設定

```bash
# 銘柄数を絞って実際のリクエスト数を確認
python3 skills/canslim-screener/scripts/screen_canslim.py \
  --max-candidates 20 --output-dir reports/
```

### Claudeへの自然言語

```
CANSLIM手法で成長株をスクリーニングして。S&P 500のトップ銘柄を分析してほしい。
```

---

## 4. 仕組み

### 3ステージパイプライン

```
Stage 1: データ取得（FMP API + Finviz）
  ↓
Stage 2: 7コンポーネント計算
  ↓
Stage 3: 複合スコアリング・ランキング・レポート生成
```

**Stage 1: データ取得**
- FMP APIから決算データ（四半期・年次）、株価履歴、機関投資家データを取得
- FMPの情報だけで機関投資家保有率が分からない場合、Finvizからの取得を試みる

**Stage 2: 7コンポーネント計算**

各コンポーネントは0-100のスコアで評価されます：

- **C (Current Earnings):** EPS YoY成長率50%以上=100点、30-49%=80点、18-29%=60点
- **A (Annual Growth):** 3年EPS CAGR 40%以上=90点、30-39%=70点、25-29%=50点
- **N (Newness):** 52週高値から5%以内+ブレイクアウト=100点
- **S (Supply/Demand):** 上昇日出来高/下落日出来高比率 2.0以上=100点
- **L (Leadership):** マルチ期間重み付け RS（0.40 × rel_3m + 0.30 × rel_6m + 0.30 × rel_12m）。RS 90以上=100点。デフォルト benchmark `^GSPC`、`--rs-benchmark` で SPY/QQQ/IWM 等に変更可。データ欠損時の fallback 階層: ①benchmark 欠落 → 重み付き絶対リターン + 20% ペナルティ。②全期間欠損だが 50+ bars あり → 365 日全データの絶対リターンに fallback（benchmark 欠落時はさらに 20% ペナルティ）。③50 bars 未満 → score=0（error 設定）。
- **I (Institutional):** 50-100機関+30-60%保有率=100点
- **M (Market Direction):** 強い上昇トレンド=100点、ベアマーケット=0点

**Stage 3: 複合スコアリング**

```
複合スコア = C×15% + A×20% + N×15% + S×15% + L×20% + I×10% + M×5%
```

### Finvizフォールバック

FMPの情報だけで機関投資家保有率が分からない場合、Finviz.comからの取得を試みます。どちらからも取得できない場合、レポートではIを未評価として扱います。

---

## 5. 使用例

### 例1: デフォルトS&P 500スクリーニング

**プロンプト:**
```
CANSLIM手法でS&P 500銘柄をスクリーニングして
```

**Claudeの動作:**
- デフォルトユニバース（S&P 500トップ40銘柄）を使用
- 全7コンポーネントを計算し複合スコアでランキング
- Markdown + JSONレポートを `reports/` に保存

**期待される出力:** 上位20銘柄のスコアと各コンポーネント詳細の一覧

---

### 例2: 半導体セクター特化

**プロンプト:**
```
半導体セクターの銘柄でCANSLIMスクリーニングをして。
NVDA, AMD, QCOM, AVGO, TXN, INTC, MU, MRVL, AMAT, LRCX を分析して。
```

**Claudeの動作:**
```bash
python3 skills/canslim-screener/scripts/screen_canslim.py \
  --universe NVDA AMD QCOM AVGO TXN INTC MU MRVL AMAT LRCX \
  --output-dir reports/
```

**なぜ有用か:** 特定セクター内でCANSLIM基準を満たすリーダー銘柄を識別できます。

---

### 例3: リクエスト数を抑える

**プロンプト:**
```
FMPの残りが250回なので、銘柄数を絞ってCANSLIMスクリーニングを試したい
```

**Claudeの動作:**
```bash
python3 skills/canslim-screener/scripts/screen_canslim.py \
  --max-candidates 20 --top 10 --output-dir reports/
```

20銘柄で初回取得に成功した場合の見積もりは163回です。残り250回なら追加の照会に余裕がありますが、実際の回数は見積もりを超える場合があります。`--top 10` はレポートの表示件数だけを制限します。

---

### 例4: コンポーネント詳細の解読

**プロンプト:**
```
NVDAのCANSLIMスコアの各コンポーネントを詳しく解説して
```

**Claudeの動作:**
- レポートからNVDAのエントリを抽出し、各コンポーネントの意味と評価基準を解説
- 例: 「C=100は四半期EPS成長率50%超を意味し、AI需要の爆発的な成長を反映しています」

**なぜ有用か:** スコアの背景にある投資判断の根拠を理解できます。

---

### 例5: ベアマーケットシナリオ

**プロンプト:**
```
Mコンポーネントが0（ベアマーケット）のとき、CANSLIMスクリーニングはどう解釈すべき？
```

**Claudeの動作:**
- M=0の場合の明確な警告を出力
- O'Neilの教え: 「4銘柄中3銘柄は市場トレンドに従う」を引用
- 推奨: 80-100%のキャッシュポジション、買い推奨なし

**なぜ有用か:** ベアマーケットでの過大なリスクテイクを防止できます。

---

### 例6: スコア解釈とポジションサイジング

**プロンプト:**
```
CANSLIMスコアが85の銘柄と72の銘柄、それぞれどれくらいのポジションで買うべき？
```

**Claudeの動作:**
- レーティングバンドに基づく推奨を提示：
  - **Exceptional (80-89):** 強い買い推奨、ポートフォリオの10-15%
  - **Strong (70-79):** 買い推奨、ポートフォリオの8-12%
- 最も弱いコンポーネントのリスク要因も解説

**なぜ有用か:** スコアに応じた適切なポジションサイズの指針を得られます。

---

## 6. 出力の読み方

### レーティングバンド

| レーティング | スコア範囲 | 意味 | 推奨アクション |
|-------------|----------|------|---------------|
| **Exceptional+** | 90-100 | 全コンポーネント近完璧 | 即時買い、積極的サイジング（15-20%） |
| **Exceptional** | 80-89 | 優れたファンダメンタル + モメンタム | 強い買い、標準サイジング（10-15%） |
| **Strong** | 70-79 | 全コンポーネント堅実 | 買い、標準サイジング（8-12%） |
| **Above Average** | 60-69 | 最低基準クリア、一部弱み | プルバック買い、保守的サイジング（5-8%） |

### レポート構造

```
# CANSLIM Stock Screening Results
├── Market Condition Summary（市場環境サマリー）
├── Top N CANSLIM Candidates（上位銘柄一覧）
│   ├── 各銘柄のComposite Score & Rating
│   ├── Component Breakdown（C, A, N, S, L, I, M）
│   ├── Interpretation（解釈・推奨）
│   └── Warnings（品質警告）
└── Summary Statistics（レーティング分布）
```

### 注意すべき品質警告

| 警告メッセージ | 意味 |
|--------------|------|
| `Revenue declining despite EPS growth` | EPS成長が自社株買いに依存している可能性 |
| `Using Finviz institutional ownership` | FMPのデータが不足し、Finvizから機関投資家保有率を取得 |
| `Bear market detected (M=0)` | 全銘柄の買い推奨を停止すべき |

---

## 7. Tips & ベストプラクティス

### 効果的なユニバース選定

- **デフォルト（S&P 500トップ40）** は安定した結果を得られますが、大型株に偏ります
- **セクター特化** で半導体やバイオテク等のハイグロースセクターに集中すると、より高スコアの候補が見つかりやすいです
- **カスタムユニバース** で他のスクリーナー（FinViz等）の出力を入力として使えます

### API予算の管理

- 1日に複数回実行する場合は `--max-candidates` を小さく設定
- 最初に少数銘柄でテスト実行し、結果を確認してからフルスクリーニング
- FMPのアカウントで利用枠の残りとリセット時刻を確認

### ベアマーケットでの使い方

- M=0の場合、スコアが高い銘柄でも**買わない**のがO'Neilの鉄則
- ウォッチリストとして保存し、市場回復後にエントリーを検討
- 市場回復の確認には FTD Detector スキルが有用

---

## 8. 他スキルとの連携

### CANSLIM → VCP Screener

CANSLIMで高スコアの銘柄群をVCP Screenerに渡し、ブレイクアウトタイミングを評価：

```
1. CANSLIM: 上位10銘柄を取得
2. VCP: --universe で銘柄を指定、VCPパターンの有無とピボットポイントを分析
```

### CANSLIM → Technical Analyst

CANSLIMスコア80以上の銘柄について、週足チャートのテクニカル分析を実施：

```
1. CANSLIM: Exceptional以上の銘柄を特定
2. Technical Analyst: チャートパターン、サポート/レジスタンス、エントリータイミングを評価
```

### FinViz → CANSLIM（プレスクリーニング）

FinVizで粗い絞り込みを行い、CANSLIM用のカスタムユニバースを構築：

```
1. FinViz: fa_epsqoq_o25,ta_sma200_pa で候補リスト取得
2. CANSLIM: --universe で渡して7コンポーネント詳細分析
```

### 決算モメンタムパイプライン

```
1. Earnings Trade Analyzer: 直近決算の反応をスコアリング
2. CANSLIM: 高グレード銘柄のファンダメンタル検証
3. PEAD Screener: プルバック→ブレイクアウトパターンを監視
```

---

## 9. トラブルシューティング

### FMP APIレートリミット

```
ERROR: 429 Too Many Requests - Rate limit exceeded
```

**対処:**
1. スクリプトは自動で60秒後にリトライ
2. `--max-candidates` で銘柄数を減らし、再試行の余裕を確保
3. アカウントの利用状況とリセット時刻を確認

### 依存パッケージ不足

```
ERROR: required libraries not found. Install with: pip install beautifulsoup4 requests lxml
```

**対処:**
```bash
pip install requests beautifulsoup4 lxml
```

### Finviz 403 エラー

```
WARNING: Finviz request failed with status 403 for NVDA
```

**対処:**
- 一時的なレートリミット。数分後に再試行
- スクリプトはFMPデータのみで継続（Iスコアは上限70/100に制限）
- Finviz障害時も完全に失敗することはなく、品質警告付きで結果を出力

### スコアが全体的に低い

**原因:** ベアマーケット（M=0）か、ユニバースに成長株が少ない

**対処:**
1. Mコンポーネントを確認 → 0ならベアマーケットで正常動作
2. グロースセクター（Technology, Healthcare）の銘柄でリトライ
3. CANSLIM手法はブルマーケットで最も効果を発揮

---

## 10. リファレンス

### CLIオプション一覧

```bash
python3 skills/canslim-screener/scripts/screen_canslim.py [OPTIONS]
```

| オプション | 説明 | デフォルト |
|-----------|------|-----------|
| `--api-key` | FMP APIキー | `$FMP_API_KEY` 環境変数 |
| `--max-candidates` | 分析する最大銘柄数 | 40 |
| `--top` | レポートに含める上位件数 | 20 |
| `--output-dir` | レポート出力ディレクトリ | `reports/` |
| `--universe` | カスタム銘柄リスト（スペース区切り） | S&P 500トップ40 |
| `--rs-benchmark` | L コンポーネント用 RS ベンチマーク（SPY, QQQ, IWM 等）。M コンポーネントは EMA スケール一貫性のため `^GSPC` を継続使用。 | `^GSPC` |
| `--disable-rs` | L コンポーネント計算をスキップ（銘柄ごとの 365 日 fetch とカスタムベンチマーク fetch を節約）。L は中立 50 で固定。 | `false` |
| `--observations-dir` | 指定した全銘柄の `--top` 適用前の評価を、別のローカル JSON にも保存 | なし |

### 銘柄ごとの観測記録

`--observations-dir ./private-observations` を付けると、レポートに載る銘柄と載らない銘柄を
後から比較できるように、指定した全銘柄の評価を `canslim_observations_<run_id>.json`
（`canslim-observations/v1`）へ1銘柄1行で保存します。通常のレポートと API の照会数は変わりません。

| `status` | 意味 | `reason` |
|---|---|---|
| `ranked` | 設定された全コンポーネントを実測 | `thresholds_met` または `below_thresholds` |
| `ranked_with_fallback` | 順位はあるが、未評価のコンポーネントがある | カバレッジの理由 |
| `unavailable` | 順位なし | カバレッジの理由 |
| `not_screened` | `--max-candidates` を超えた指定銘柄 | `max_candidates` |

- `rank` は `--top` 適用前の順位です。レポートに載るのは `display_limit` 位までです。同点はレポートと同じ順です。
  行と `content_sha256`（`[config, rows]` のキー順 JSON）は `--top` に左右されません。
- `ranking_score` はレポートの順位付けに使った点数です。`composite_score` は全コンポーネントを実測した場合だけ同じ値になり、それ以外は null です。
- 順位がある銘柄の未評価コンポーネントは点数が null で、理由は `component_reasons` にあります。順位のない行の点数はすべて null です。`--disable-rs` では L が null（理由は `disabled`）になり、合成点には中立の 50 が含まれます。
- `evaluation_coverage` はレポートと同じ内容です。`not_screened` の行は含まず、別に数えます。
- `session` は取得済みの日足の最終日で、不明なら null です。`retrieved_at`・`observed_at`・`available_at` はこの実行の UTC 時刻です。
  提供元の公表時刻は不明なため `provider_published_at` は null です。判断には `available_at` と実際の受領時刻の遅い方を使ってください。

RS の価格欠損で停止した実行では、レポートは出力されませんが、このファイルは保存されます。S&P 500 の気配値が取得できずに停止した場合は、どちらも出力されません。
書き込みに失敗すると警告を表示し、レポートは残ります。ファイルはローカルに置き、ソース管理に含めないでください。

### Phase 3.1 出力スキーマ

L コンポーネントの新規フィールド（既存フィールドはすべて後方互換維持）:

| フィールド | 説明 |
|------------|------|
| `rs_3m_return` / `rs_6m_return` / `rs_12m_return` | 銘柄の 63 / 126 / 252 取引日リターン (%) |
| `benchmark_3m_return` / `benchmark_6m_return` / `benchmark_12m_return` | ベンチマークの同期間リターン (%) |
| `rel_3m` / `rel_6m` / `rel_12m` | 銘柄 − ベンチマーク（期間別）。ベンチマーク欠落時は null |
| `weighted_stock_performance` | 重み付き絶対リターン（ベンチマーク欠落時の scoring 入力） |
| `weighted_relative_performance` | 重み付き相対リターン（ベンチマークありの scoring 入力） |
| `benchmark_52w_performance` | symbol 中立な後継フィールド（`sp500_52w_performance` の代替） |
| `rs_benchmark` | 使用したベンチマーク symbol |
| `rs_benchmark_relative_return` | `rel_12m`（252 bars）と同値。**注意**: legacy `relative_performance`（365 日全データ）とは別値 |
| `rs_rating` | `Market Leader` / `Strong` / `Above Average` / `Average` / `Laggard` / `Weak` |
| `rs_component_score` | `score` の alias（0-100） |
| `rs_rank_percentile` | 相対パフォーマンスの閾値ベースで推定した percentile。**screening 内 cross-sectional percentile ではない**点に注意 |

非推奨注記:

- `sp500_52w_performance` は後方互換のため維持。`--rs-benchmark` で `^GSPC` 以外を指定した場合、フィールド名と内容が乖離する（中身は当該ベンチマークの 52w return）。新規利用は `benchmark_52w_performance` を推奨。
- `relative_performance` は 365 日全データの相対 return で、`rs_benchmark_relative_return`（252 bars）や `weighted_relative_performance`（重み付き）とは別値。

### コンポーネントスコア基準

| コンポーネント | 100点 | 80点 | 60点 | 40点 | 0点 |
|---------------|-------|------|------|------|------|
| **C** | EPS≥50%, Rev≥25% | EPS≥30%, Rev≥15% | EPS≥18%, Rev≥10% | EPS≥10% | EPS<10% |
| **A** | CAGR≥40%, 安定 | - | CAGR≥30% | CAGR≥25% | CAGR<25% |
| **N** | 高値5%以内+BO | 高値5%以内 | 高値10%以内+BO | 高値10%以内 | 高値25%超 |
| **S** | Vol比≥2.0 | Vol比≥1.5 | Vol比≥1.0 | Vol比≥0.8 | Vol比<0.8 |
| **L** | RS≥90+outperf | RS≥80 | RS≥70 | RS≥60 | RS<60 |
| **I** | 50-100機関+30-60%保有 | 条件一部 | 条件一部 | 少数 | データなし |
| **M** | 強い上昇トレンド | 上昇トレンド | 横ばい | 弱い | ベアマーケット |

### 出力ファイル

| ファイル | 形式 | 用途 |
|----------|------|------|
| `canslim_screener_YYYY-MM-DD_HHMMSS.json` | JSON | プログラマティック利用 |
| `canslim_screener_YYYY-MM-DD_HHMMSS.md` | Markdown | 人間向けレポート |

### 関連ファイル

| ファイル | 説明 |
|----------|------|
| `skills/canslim-screener/SKILL.md` | スキル定義 |
| `skills/canslim-screener/references/canslim_methodology.md` | CANSLIM手法の完全解説（27KB） |
| `skills/canslim-screener/references/scoring_system.md` | スコアリング仕様（21KB） |
| `skills/canslim-screener/references/interpretation_guide.md` | 結果解釈ガイド（18KB） |
| `skills/canslim-screener/references/fmp_api_endpoints.md` | API統合ガイド（18KB） |
| `skills/canslim-screener/scripts/screen_canslim.py` | メインスクリプト |
| `skills/canslim-screener/scripts/calculators/` | 各コンポーネント計算モジュール |
