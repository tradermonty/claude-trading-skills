---
layout: default
title: "AI Judgment Backtester"
grand_parent: 日本語
parent: スキルガイド
nav_order: 122
lang_peer: /en/skills/ai-judgment-backtester/
permalink: /ja/skills/ai-judgment-backtester/
generated: false
---

# AI Judgment Backtester
{: .no_toc }

反発候補30銘柄から5銘柄を選ぶとき、AIの判断を加える価値はあるでしょうか。銘柄の選び方と、エントリーを待った効果を分けて検証します。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/ai-judgment-backtester.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/ai-judgment-backtester){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. オフラインで試す

Python 3.9以上を使い、リポジトリのルートで実行します。架空の銘柄、気配値、AI判定を同梱しているので、APIキーもネット接続も不要です。

<!-- exec: offline ci -->
```bash
python3 skills/ai-judgment-backtester/scripts/backtest_judgments.py --demo
```

各方式に5万ドルを用意し、1銘柄1万ドル、最大5枠で比較します。判定を2秒待ち、さらに250ミリ秒の遅延を加えた後、最初の売り気配で買いを試します。60秒後以降の最初の買い気配で手仕舞いし、片道2bpのスリッページと1bpの手数料を反映します。

## 2. どの判断が差を生んだか

| 架空のケース | 比較した内容 | 費用控除後の結果 |
|---|---|---|
| 1月6日の銘柄選択 | 元の順番のSIM001を外し、特徴量上位のSIM005も外した | SIM001の995.64ドルの損失を避けた一方、SIM005の587.88ドルの利益も逃した。特徴量だけの場合と比べて当日は494.85ドルのマイナス |
| 1月7日のSIM002 | 同じ銘柄を5分待って再判定 | −401.82ドルから＋513.85ドルに改善 |
| 1月7日のSIM007 | 同じく5分待って再判定 | 買い上限の102ドルを超えて未約定。すぐに入った場合は＋389.94ドル |

1月8日は対象なし、9日はタイムアウト、10日はAIが明示的に判断を見送りました。8日と10日はAI側の損益がゼロです。9日は比較に必要な記録が欠けています。

5日中4日、延べ35件の対象で、AIを加えた方式は元のルールに対して＋1,026.53ドル、特徴量だけの方式に対して＋36.82ドルでした。後者の1日平均は＋9.21ドル、日単位の差を再標本化した95%区間は−369.65〜＋394.30ドルです。架空の4日分なので実際のJevの優位性は判定できません。

## 3. 自分の記録を取り込む

実データと出力先はリポジトリの外に置いてください。リポジトリのルートから実行する例です。単体パッケージを展開した場合は、展開先でコマンド中の `skills/ai-judgment-backtester/` を省きます。出力先には新しい名前を指定します。

```bash
python3 skills/ai-judgment-backtester/scripts/backtest_judgments.py --demo --output-dir sample
python3 skills/ai-judgment-backtester/scripts/backtest_judgments.py --input sample/experiment.json --output-dir replay
```

- `experiment.json` に実験条件、全候補、判定時刻、事後の売買気配を保存します。架空データは `simulation`、後から作った判定は `retrospective`、その時点で実際に記録した判定は `recorded` として区別します。
- `results.json` の `comparisons.ai_vs_features` でAIによる上乗せを確認します。`selection_only_vs_features` は順位付け、`timing_only_vs_fixed_features` は最初の候補と優先順位を固定した場合の待機・見送りを比較します。各比較は独立しているため、差額の単純合算はできません。
- `report.md` には採用・除外銘柄、日別損益差、最大ドローダウン、資金の稼働率、約定率、見送り率、保有中の逆行・順行幅、応答時間をまとめます。約定した取引だけの成績と全機会の成績を分けて読みます。

[市場スナップショット]({{ '/ja/skills/intraday-market-state-builder/' | relative_url }})と[AIの判定一覧]({{ '/ja/skills/ai-trade-opportunity-ranker/' | relative_url }})を使う場合は、同梱の `assets/radar-manifest.json` をひな形にします。`references/import.md` に従って `--radar` で読み込めます。監視イベントは当時の状態の照合に使い、約定価格には別途気配値が必要です。

## 4. 検証で混ぜないもの

- VCPは確定した5分足の判定と比較します。1分足で見る効果は同じ方式のまま頻度だけを変えて測ります。分足から秒単位の約定を推測しません。
- 推定オーダーフローの有無を調べる場合は、同じ時刻・銘柄で入力だけを変えた2組の判定が必要です。
- 同じ下落局面には共通の `episode_id` を付けます。独立した局面の数を確認し、スコアの調整に使った期間と評価期間を分けます。発注機能はありません。
