---
layout: default
title: "Event Edge Miner"
grand_parent: 日本語
parent: スキルガイド
nav_order: 103
lang_peer: /en/skills/event-edge-miner/
permalink: /ja/skills/event-edge-miner/
generated: false
---

# Event Edge Miner

決算発表前の市場予想と実績の差に対し、初動が小さかった銘柄や逆方向に動いた銘柄を調べます。決算集中日と通常日を分け、同業他社と比較します。

## 決算後の収益差を集計する

Python 3.11 以上を使用します。取引日ごとの実際の引け時刻 close_at をカレンダーに加えてからデータを検査し、検査時のハッシュを CHECK_HASH に設定します。初回発表値と発表前に利用可能だった予想履歴を用意し、リポジトリ直下で実行します。

```bash
python3 skills/event-edge-miner/scripts/mine_events.py --manifest panel/manifest.json --report panel/check.json --check-hash "$CHECK_HASH" --events events.json
```

発表後最初の引けで初動を判定し、翌寄りから1・5・20・60営業日の収益差を集計します。さらに1営業日遅らせた場合や費用を増やした場合も確認します。予想・約定価格の欠落、期間の重複、観測日数を確認してから区間を解釈してください。

各決算の `release_timing` はニューヨーク時間の発表時刻で判定します。保有期間・約定の遅延・費用をそろえて寄り前（`before_open`）と引け後（`after_close`）を比較します。休場日（`non_session`）の発表は別に集計します。

[Methodology](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/event-edge-miner/references/methodology.md) · [JSON](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/event-edge-miner/assets/events.json)
