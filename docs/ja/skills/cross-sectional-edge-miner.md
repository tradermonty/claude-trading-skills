---
layout: default
title: "Cross-Sectional Edge Miner"
grand_parent: 日本語
parent: スキルガイド
nav_order: 102
lang_peer: /en/skills/cross-sectional-edge-miner/
permalink: /ja/skills/cross-sectional-edge-miner/
generated: false
---

# Cross-Sectional Edge Miner

過去の同じ月末・同じ銘柄群で、上昇日数の多さ、残差モメンタム、相場下落日の強さを単純モメンタムと比較します。

## 月末ごとの比較

検査済みの research_panel 1.0 を使用します。各行に当時の時価総額 market_cap と市場指数終値 market_close を加えてから検査し、検査時のハッシュを CHECK_HASH に設定してください。Python 3.11 以上と NumPy を使い、リポジトリ直下で実行します。

チェッカー 1.2.0 を使用してください。分析には在籍期間中の欠損がなく、各観測日の米国東部時間16時以降、日付が変わる前に利用可能なデータが必要です。翌朝の公開データは受け付けません。対象は過去の計測期間を通じて在籍していた銘柄に限ります。結果を解釈する前に生存者バイアスの警告を確認してください。

```bash
python3 skills/cross-sectional-edge-miner/scripts/mine_edges.py --manifest panel/manifest.json --report panel/check.json --check-hash "$CHECK_HASH" --horizon 21 --trials 3
```

上位20%と単純モメンタム上位20%の収益差、業種などを調整した順位相関、モメンタム順位も調整した相関を確認します。翌営業日の寄り付きから標準で21営業日保有し、期間の重複を考慮します。試行数と費用を記録してください。区間が算出できない場合は統計的な判断を保留します。

[Methodology](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/cross-sectional-edge-miner/references/methodology.md)
