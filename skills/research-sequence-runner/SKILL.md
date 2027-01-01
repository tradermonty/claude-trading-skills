---
name: research-sequence-runner
description: Resume an interrupted offline strategy study, inspect eliminations, freeze one candidate and release one final evaluation for audit. Use when a researcher wants to track trial budgets and avoid reusing a holdout. Research only.
---

# Research Sequence Runner

## Overview

Start with existing strategy returns, a bounded search for new trading rules or one externally frozen rule. See what ran, which candidates failed and whether a final request is still available. This skill never schedules jobs, starts observation, places orders or authorizes trades.

## When to Use

- Resume an overnight study or inspect its evidence before continuing.
- Compare portfolio additions with the same funding assumptions, or carry shortlisted rules into robustness testing.
- For forward observation, use the existing monitoring workflow only after separate human approval.

## Prerequisites

Install the complete backtesting plugin or the eight adjacent skills listed in the [sequence contract](references/sequence.md). Use Python 3.9+ and a local filesystem with working locks. No network or API key is needed.

Require a versioned sequence, an existing [research journal](references/journal.md) with complete holdout history, verified non-final files, quality evidence and a trusted offline evaluator. If any are missing, name the missing inputs and stop. Never create a clean history for a real study. Never request sealed data during planning.

## Workflow

### 1. Preview the plan

Try the [fictional walkthrough](assets/example/walkthrough.md) in a fresh directory. For real work review the [route requirements](references/routes.md), data cutoff, fees, trial cap and final checks. Preserve the generated plan digest separately.

### 2. Run and inspect

Use `scripts/sequence.py` with `plan`, then `run`. After an interruption use `status` before `resume`. Read the durable decisions, validation requests and status. A missing result cannot pass a check. Preserve failures and every access. Stop for reconciliation whenever a dispatch or holdout read is uncertain.

### 3. Freeze and release once

Review the exact frozen claim and journal freshness. Obtain explicit authorization for this claim digest before release. Reuse the existing request if already released. Never choose a second candidate, revise the criteria or repeat the final evaluation after failure. Require the dated final evidence from the trusted evaluator.

### 4. Interpret the audit

Follow the [audit handoff](references/audit.md). Report every blocker, missing check and the original disposition. Only a blocker-free `SHADOW_REVIEW_CANDIDATE` with `human_review: true` permits a suggestion to review the result with `forward-test-designer`.

## Output Format

Summarize the route, completed stages, exclusions, charged runs, holdout status and next permitted step. Read `status.json`, `report.md`, `decisions.jsonl` and the verified `audit/audit.json` if present. Preserve `trade_authorization: NOT_AUTHORIZED` for every outcome.
