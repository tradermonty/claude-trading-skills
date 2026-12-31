---
layout: default
title: "Trade Signal Monitor"
grand_parent: 日本語
parent: スキルガイド
nav_order: 121
lang_peer: /en/skills/trade-signal-monitor/
permalink: /ja/skills/trade-signal-monitor/
generated: false
---

# Trade Signal Monitor
{: .no_toc }

監視銘柄の並びはそのままに、今チェックしたいチャートの変化を追います。価格配信が止まったときは、時計を進めるだけで古い候補が順位表から外れます。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/trade-signal-monitor.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/trade-signal-monitor){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 前回の確認から何が変わったか

VCPブレイクアウト、急落後の反発、上昇の継続、押し目の4戦略を別々に追います。登録順の一覧とは別に、戦略ごとの確認順位を持ちます。同じ銘柄が複数の戦略で候補になっても、各戦略の候補入りは最初の1回だけ記録します。

## 2. 架空の銘柄で試す

リポジトリのルートで Python 3.9 以降を使います。サンプルはローカルのルールで判定済みです。APIキーや証券口座は不要です。

<!-- exec: offline ci -->
```bash
python3 skills/trade-signal-monitor/scripts/monitor_signals.py --demo
```

エージェントには「反発候補がいつ浮上して、なぜ最後に消えたか、時系列で見せて」と依頼できます。[期待する履歴](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/trade-signal-monitor/assets/expected.json)と結果を比較してください。

| UTC | BOUNCE の状態 | 確認できる変化 |
|---|---|---|
| 14:35:05 | APPROACHING | 反発待ち。全件判定済みで、候補はゼロ。 |
| 14:35:10 | APPROACHING | 1回目の条件成立。 |
| 14:35:15 | CANDIDATE | 2回連続で成立。候補入りを1件記録。 |
| 14:35:20〜30 | CANDIDATE | 3回の更新後も、候補入りの時刻を保持。 |
| 14:35:40 | STALE | 気配の更新が途絶え、期限切れ。候補はゼロで、判定に欠落あり。 |

## 3. 200銘柄の監視を試す

<!-- exec: offline ci -->
```bash
python3 skills/trade-signal-monitor/scripts/monitor_signals.py --benchmark --size 200
```

銘柄数には100、200、500を指定できます。例では SIM027 が反発候補の5位から1位に上がります。登録順の一覧では27行目のままです。候補入りと期限切れはそれぞれ5件です。計測対象は手元での状態更新と表示用データの作成で、相場取得、AI判定、ファイル保存、画面描画の時間は含みません。

## 4. 前段のスキルとつなぐ

[Intraday Market State Builder]({{ '/ja/skills/intraday-market-state-builder/' | relative_url }}) の市場データと、それに一致する [AI Trade Opportunity Ranker]({{ '/ja/skills/ai-trade-opportunity-ranker/' | relative_url }}) の判定を渡します。通常は2回連続の確認が必要です。この例は保存済みの判定が1回分なので、確認回数を1にしています。保存先には新しい作業用ディレクトリを使います。

```bash
python3 skills/ai-trade-opportunity-ranker/scripts/rank_opportunities.py --demo --output ranking.json
python3 skills/trade-signal-monitor/scripts/monitor_signals.py --snapshot skills/intraday-market-state-builder/assets/snapshot.json --decisions ranking.json --now 2025-01-10T14:35:16Z --store local-radar --watchlist-id demo --confirmations 1
python3 skills/trade-signal-monitor/scripts/monitor_signals.py --expire --now 2025-01-10T14:35:18Z --store local-radar --watchlist-id demo --confirmations 1
```

BREAK はVCPと上昇継続の両方で候補になりますが、気配の有効期限に両方から外れます。反発候補には BOUNCE が残ります。同じ入力を再処理してもイベントは重複しません。

## 5. 一覧と履歴の見方

- `current.json` の `watchlist` は登録順です。`rankings` は戦略別の確認順、`recent` は候補入りした時刻と現在の状態です。
- 候補がゼロのときは `coverage` で全件を判定できたか確認します。期限切れやエラーの銘柄で `last_known` に残っている値は過去のものです。
- `events.jsonl` に変化が追記されます。後で検証するため、イベントIDと元の判定結果を全件保存します。順位や適合度はチャートを確認する優先度を示します。勝率や期待収益は別途検証が必要です。

## 6. 監視アプリに組み込む

全銘柄の更新、候補の絞り込み後の更新、時計だけを進める処理は呼び出し側で実行します。通信が止まっている間や表示の直前にも期限を確認してください。監視リストと判定条件ごとに専用の保存先を使います。通知や発注は行いません。[VCP Intraday Entry]({{ '/ja/skills/vcp-intraday-entry/' | relative_url }}) のライブ通知には、従来の独立した条件確認が必要です。

[入出力と保存の仕様](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/trade-signal-monitor/references/contract.md)と[引け後の観察記録への引き継ぎ](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/trade-signal-monitor/references/handoff.md)も参照できます。
