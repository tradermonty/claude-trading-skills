---
layout: default
title: "AI Trade Opportunity Ranker"
grand_parent: 日本語
parent: スキルガイド
nav_order: 120
lang_peer: /en/skills/ai-trade-opportunity-ranker/
permalink: /ja/skills/ai-trade-opportunity-ranker/
generated: false
---

# AI Trade Opportunity Ranker
{: .no_toc }

反発候補が30銘柄あり、今すぐチャートを確認できるのは5銘柄だけ。元の上位5銘柄と、その時点の値動きで選び直した5銘柄を比較します。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span> <span class="badge badge-optional">Jev任意</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/ai-trade-opportunity-ranker.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/ai-trade-opportunity-ranker){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. 先に確認するチャートを選ぶ

この実験版スキルは、監視銘柄全体や絞り込み済みの候補を、VCPのブレイクアウト、急落後の反発、上昇の継続、緩やかな押し目の4戦略で個別に順位付けします。同じ銘柄が複数の戦略で上位に入ることも、該当銘柄が一つもないこともあります。順位表の横に元の監視リストを登録順で残すと、更新の遅れや判定の欠落にも気づきやすくなります。

## 2. 前提条件

Python 3.9 以上で、リポジトリのルートから実行します。架空のサンプルは標準ライブラリと保存済みの回答を使います。API キー、市場データの購読、証券口座は不要です。

## 3. 架空の監視リストを試す

エージェントには「サンプルの4銘柄を再生して、複数の戦略に該当した銘柄と、判定できなかった銘柄を教えて」と依頼できます。

<!-- exec: offline ci -->
```bash
python3 skills/ai-trade-opportunity-ranker/scripts/rank_opportunities.py --demo
```

結果は JSON で標準出力に表示されます。入力ファイルを確認したり、上位に表示する件数を変更したりするには、次のようにファイルを指定します。

```bash
python3 skills/ai-trade-opportunity-ranker/scripts/rank_opportunities.py \
  --snapshot skills/ai-trade-opportunity-ranker/assets/snapshot.json \
  --recorded skills/ai-trade-opportunity-ranker/assets/recorded.json --top-k 5
```

## 4. 4銘柄の結果を確かめる

| 銘柄 | 判定時点の観測内容 | 保存済みの回答で再現した結果 |
|---|---|---|
| `BREAK` | 確定終値101、ピボット100、出来高は通常の2倍 | `vcp`（92点）と `momentum`（84点）で選出 |
| `BOUNCE` | 直近5本の終値が49、47、45、47、49と推移 | `rebound`（88点）で選出 |
| `STALE` | 直近の確定足が古い | 順位なし |
| `EMPTY` | 確定足がない | 順位なし |

全16件のうち9件を事前条件で除外します。残る7件は2回分の模擬リクエストにまとめ、6件に点数が付き、1件は判定を保留します。押し目を探す `pullback` では、`BREAK` は様子見、`BOUNCE` は判定保留なので、上位リストは空のままです。ピボットを超えたかどうかは確定終値101で確認します。101.50はまだ形成中の足の価格です。

## 5. 元の順位と比較する

`--shortlist candidates.json` で候補を渡すと、元の候補 ID、順位、除外条件が残ります。反発候補なら、事前条件を満たした銘柄の元の順序 `rankings.rebound.source_top_k` と、判定後の順序 `rankings.rebound.top_k` を見比べます。新たに上位に入った銘柄は `promoted`、上位から外れた銘柄は `displaced` です。対応する `matrix` の行で、戦略への適合度が変わったのか、回答が得られなかったのかを確認します。

サンプルの最低点は `vcp` と `momentum` が70点、`rebound` と `pullback` が65点です。最低点以上で `now` の銘柄だけを適合度の高い順に並べます。同点なら元の順位、それも同じなら監視リストの登録順を使います。上限に届かない場合は空き枠を残します。

## 6. 出力の読み方

| 項目 | 確認すること |
|---|---|
| `eligible`、`status` | 事前条件を満たし、期限までに有効な回答が届いたか。高得点でも除外条件が優先されます。 |
| `fit` | 戦略への適合度。0～4の評価を0～100に換算し、同じ戦略と評価基準の中で比較します。 |
| `confidence` | モデルが評価にどれだけ自信を持つか。適合度も確信度も、利益が出る確率を表しません。 |
| `timing` | `now` は今チャートを確認する候補です。`wait`、`reject`、`abstain` は上位リストに入りません。 |
| `evidence`、`missing_inputs` | 判断の根拠になった観測項目と不足しているデータ。 |
| `rank`、`selected` | その戦略内での順位と上位リストに含まれるかどうか。 |

## 7. 銘柄数を増やして試す

<!-- exec: offline ci -->
```bash
python3 skills/ai-trade-opportunity-ranker/scripts/benchmark_ranker.py
```

反発候補30銘柄から5銘柄を選ぶ例では、元の上位から `SIM002` が残り、`SIM007`、`SIM011`、`SIM019`、`SIM027` が加わります。500銘柄を4戦略で評価する例では、全2,000件のうち1,982件に有効な回答があります。残る18件も、遅延、失敗、タイムアウト、利用制限、回答漏れ、形式不正の区別を残します。

処理時間を比較する前に、何件の判定が有効だったかを確認します。費用の試算では、各リクエストの UTF-8 のバイト数を4で割り、端数を切り上げて入力トークン数とします。仮の単価は100万入力トークン当たり0.042米ドルです。外部サービスの応答時間と実際の課金額は別途測定してください。

## 8. 自分のデータを使う

[Intraday Market State Builder]({{ '/ja/skills/intraday-market-state-builder/' | relative_url }}) で、全銘柄を同じ時刻で区切ったスナップショットを作ります。保存済みの回答を使う場合は、当時のスナップショットと評価基準をそろえてください。[VCP Intraday Entry]({{ '/ja/skills/vcp-intraday-entry/' | relative_url }}) が行う、事前に固定した計画と確定5分足の検証は別途必要です。この順位はチャートを確認する優先度です。

有料の外部判定を使う場合は、ローカル環境に `TYPESAFE_API_KEY` を設定し、`--snapshot latest.json --jev` を明示します。Jev には観測値、モデルと質問の識別子、評価基準の文章が送られます。`--rubric criteria.json` で評価基準を変更した場合は、送信前に文章を確認し、口座情報や非公開のルールが含まれないようにします。結果を保存するには `--output ranking.json`、履歴を残すには `--history audit.jsonl` を使います。

## 9. 上位リストが空なら

まず、データの鮮度、計画の期限、事前の除外条件を確認します。次に不足している入力、確認タイミング、回答の状態を調べます。タイムアウトや回答漏れがあった場合は、その時点の判定を欠落として残します。以前の結果は当時の時刻と対応させてください。

## 10. 仕様と入力例

[評価基準](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/ai-trade-opportunity-ranker/assets/criteria.json) · [データ仕様](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/ai-trade-opportunity-ranker/references/contract.md) · [Jev への送信内容と上限](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/ai-trade-opportunity-ranker/references/jev.md) · [スナップショット](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/ai-trade-opportunity-ranker/assets/snapshot.json) · [保存済みの回答例](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/ai-trade-opportunity-ranker/assets/recorded.json) · [利用手順](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/ai-trade-opportunity-ranker/SKILL.md)
