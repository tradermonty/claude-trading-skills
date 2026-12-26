---
layout: default
title: "Japan Trader Tax Guide"
grand_parent: 日本語
parent: スキルガイド
nav_order: 39
lang_peer: /en/skills/japan-trader-tax-guide/
permalink: /ja/skills/japan-trader-tax-guide/
generated: false
---

# Japan Trader Tax Guide
{: .no_toc }

日本居住者の米国株・ETF取引に関する学習用ガイドです。個別の税務判断は税理士等にご確認ください。
{: .fs-6 .fw-300 }

<span class="badge badge-free">API不要</span>

[スキルパッケージをダウンロード (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/japan-trader-tax-guide.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[GitHubでソースを見る](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/japan-trader-tax-guide){: .btn .fs-5 .mb-4 .mb-md-0 }

## 年分と円換算の基準日

[SBI証券の特定口座年間取引報告書](https://faq.sbisec.co.jp/answer/5ed9ebde50df500012206ba6/)では受渡日で年分を判定します。12月に約定し、翌年1月に受け渡す売却は翌年分です。

[SBI証券の特定口座で外国株式を現物・外貨決済で取引する場合](https://search.sbisec.co.jp/v2/popwin/attention/trading/stock_gai_24.html)、買付には国内約定日の同社適用TTS、売却には国内約定日の同社適用TTBを使います。例えば売却額が1,000米ドル、国内約定日のTTBが1ドル150円なら、手数料控除前の譲渡収入は15万円です。受渡日の152円で計算すると15万2,000円となり、2,000円過大です。取引報告書と年間取引報告書を照合し、他社や円貨決済では適用方法を個別に確認してください。

## 配当の源泉徴収と外国税額控除

国内の証券会社を通じて受け取る課税対象の米国株配当は、特定口座の譲渡益について「源泉徴収なし」を選んでも、原則として国内で[配当の源泉徴収](https://www.nta.go.jp/taxes/shiraberu/taxanswer/shotoku/1330.htm)があります。分配の種類と支払通知書の控除額を確認してください。源泉徴収額と申告後の税額は異なる場合があります。

外国税額控除の所得税の限度額は、その年分の所得税額に調整国外所得金額を所得総額で割った割合を掛けて算出します。各金額の定義と繰越要件は[国税庁 No.1240](https://www.nta.go.jp/taxes/shiraberu/taxanswer/shotoku/1240.htm)をご確認ください。

## 配当との損益通算と繰越控除

[国税庁 No.1474](https://www.nta.go.jp/taxes/shiraberu/taxanswer/shotoku/1474.htm)によると、確定申告で上場株式等の譲渡損失を上場株式等の配当所得から差し引けるのは、その配当について申告分離課税を選んだ場合です。当年の損益通算にも、翌年以後3年間の繰越控除にも同じ条件が適用されます。

譲渡益も口座内の自動通算もなく、対象の配当所得が5万円、当年または繰越分の対象損失が3万円とします。申告分離課税なら差引後は2万円です。総合課税なら損失を差し引けず、5万円のままです。

源泉徴収あり・配当金受入ありの特定口座では、同じ口座で受け入れた対象配当と当年の損失を証券会社が自動通算できます。証券会社をまたぐ通算には確定申告が必要です。繰越控除には損失発生年から取引のない年も含めて連続して申告が必要です。NISAの損失は通算・繰越とも対象外です。

---

[English版ガイドを見る]({{ '/en/skills/japan-trader-tax-guide/' | relative_url }}){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
