---
layout: default
title: "Research Sequence Runner"
grand_parent: 日本語
parent: スキルガイド
nav_order: 122
lang_peer: /en/skills/research-sequence-runner/
permalink: /ja/skills/research-sequence-runner/
generated: false
---

# Research Sequence Runner
{: .no_toc }

夜間の戦略検証が途中で止まったとき、どこまで完了したかを確認して再開できます。最終評価は候補を1件に固定し、明示的に許可したときだけ依頼します。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/research-sequence-runner.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/research-sequence-runner){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>目次</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

## 1. 研究の出発点を選ぶ

試験版のこのスキルでは、あらかじめ決めた試行回数と評価基準で、次の3通りの研究を進められます。各スキルを単独で使うこともできます。

| 手元のデータ | 経路 | 検証する問い |
|---|---|---|
| コスト控除後の日次リターン | `pool` | 既存の株式枠を減らして新戦略に10%配分すると、ポートフォリオは改善するか |
| 日足のシグナル定義 | `genetic` | 遺伝的探索とランダム探索の上位候補は、保有日数を少し変えても有効か |
| 固定済みのルール | `frozen` | 基準値と前後のパラメーターで検証すると、成績はどう変わるか |

## 2. 必要な環境

Python 3.9以降と、リポジトリ一式またはバックテスト用プラグインを使用します。単体パッケージを使う場合は、[仕様書](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/research-sequence-runner/references/sequence.md)に載っている7つの関連スキルも同じ階層に配置してください。外部APIは不要です。ファイルのロックが機能するローカルディスクを使います。

## 3. 研究の記録を準備する

関連する仮説は同じ研究ジャーナルで管理します。品質チェックの結果、データの版、コスト、比較対象、各期間、試行予算、判定基準を用意します。最終評価データは評価担当者が保管し、計画にはSHA-256だけを記録します。仮説名を変えても過去の閲覧履歴は残ります。

## 4. 架空データで試す

リポジトリのルートで実行します。最初のコマンドが新しいディレクトリに設定ファイル、練習用のジャーナル、移動平均ルールの検証データを作成します。

```bash
python3 skills/research-sequence-runner/scripts/rs_demo.py prepare --directory reports/sequence-example
python3 skills/research-sequence-runner/scripts/sequence.py plan --sequence reports/sequence-example/sequence.json --journal reports/sequence-example/journal --work-dir reports/sequence-example/work
python3 skills/research-sequence-runner/scripts/sequence.py run --work-dir reports/sequence-example/work
python3 skills/research-sequence-runner/scripts/sequence.py status --work-dir reports/sequence-example/work
```

## 5. 中断地点を確認する

基準値とその前後の移動平均日数で3回検証し、4回の予算のうち1回を最終評価に残します。`work/decisions.jsonl` で除外理由を、`work/freeze.json` で候補と費用を確認します。`WAITING_FOR_RELEASE` の時点では最終評価期間は未使用です。全候補が失格なら `NO_SURVIVORS` で停止します。

## 6. 練習用の最終評価を許可する

この架空例では固定内容を確認後、下の `REVIEWED_DIGEST` をステータスの `claim_sha256` に置き換えます。閲覧履歴を先にジャーナルへ記録してから依頼を発行します。練習用の評価処理はこの段階で初めて最終期間のデータを生成し、ハッシュ値を照合します。

```bash
python3 skills/research-sequence-runner/scripts/sequence.py resume --work-dir reports/sequence-example/work --release REVIEWED_DIGEST
python3 skills/research-sequence-runner/scripts/rs_demo.py respond --directory reports/sequence-example
python3 skills/research-sequence-runner/scripts/sequence.py resume --work-dir reports/sequence-example/work --result reports/sequence-example/response.json
```

## 7. 監査結果を読む

想定結果は **AUDITED / HOLD**、試行4回、最終期間の閲覧記録1回です。独立した再現検証などの証拠を意図的に省いているため、判定は保留になります。終了コードが0でも、必ず `work/audit/audit.json` の判定理由を確認してください。

## 8. 中断から復旧する

再開前に `status` で最新の状態を確認します。保存済みの結果をジャーナルに反映する場合は、追加指定なしで `resume` を実行します。`WAITING_FOR_INPUT` では元の依頼に対する回答を渡します。閲覧履歴がある一方、依頼が届いたか不明な場合は照合のため停止します。結果ファイルを作り直す目的で最終データを再利用しないでください。

## 9. 実際の研究に適用する

[経路別の設定方法](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/research-sequence-runner/references/routes.md)と[ジャーナルの条件](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/research-sequence-runner/references/journal.md)を確認します。元データと作業ディレクトリは保持します。外部の評価担当者は固定済みのルールに従い、1件の依頼を1度だけ処理します。条件変更時は過去の履歴を残したまま新しい計画を作ります。

## 10. 次の判断

[監査仕様](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/research-sequence-runner/references/audit.md)に沿って不足資料と判定理由を確認します。問題が残っていない `SHADOW_REVIEW_CANDIDATE` で人による確認が許可された場合に限り、フォワードテスト設計の審査に進めます。観察や実売買は開始しません。
