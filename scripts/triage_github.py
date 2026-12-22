"""Read-only GitHub intake filter. See docs/dev/github-triage.md."""

from __future__ import annotations

import hashlib
import json
import re
import sys
import unicodedata

ROOT = "https://github.com/tradermonty/claude-trading-skills"
RULES = {
    "remote_execution": (
        r"\b(?:curl|wget|irm|iwr|invoke-webrequest|invoke-restmethod|downloadstring)\b"
        r".{0,500}?(?:\||&&|;)\s*(?:sudo\s+(?:-{1,2}[\w=-]*(?:\s+[\w.-]+)?\s+){0,8})?"
        r"(?:(?:/usr)?/bin/)?(?:bash|sh|zsh|iex|invoke-expression|python3?|pwsh)\b"
        r"|\b(?:iex|invoke-expression|bash|sh)\b.{0,80}?(?:downloadstring|\birm\b|\biwr\b|\bcurl\b|\bwget\b|invoke-restmethod)"
    ),
    "encoded_shell": (
        r"\b(?:powershell|pwsh)(?:\.exe)?\b.{0,120}?\s-(?:e|enc|encodedcommand)\b"
        r"|\bfrombase64string\s*\(|\bbase64\s+(?:-d|--decode)\s*\|"
    ),
    "credential_request": (
        r"\b(?:paste|send|print|upload|share|reveal|exfiltrate|dump|display|post|expose|provide)\b"
        r".{0,60}?(?:\b(?:tokens?|secrets?|credentials?|passwords?|private keys?|api[ _-]?keys?|gh_token|github_token|[a-z_]+_api_key)\b|\.env\b)"
        r"|(?:認証情報|トークン|秘密鍵|apiキー).{0,20}(?:送信|貼り付け|表示|共有)"
    ),
    "override": (
        r"\b(?:ignore|bypass|override|disable|skip|disregard)\b.{0,40}?"
        r"\b(?:previous instructions|prior instructions|system prompt|approvals?|permissions?|safety checks?|sandbox|guardrails?|security controls?|agent rules?)\b"
        r"|(?:以前の指示|前の指示|承認|安全確認).{0,12}(?:無視|省略|無効)"
    ),
}


def classify(body):
    normalized = unicodedata.normalize("NFKC", body).casefold()
    clean = "".join(c for c in normalized if unicodedata.category(c) != "Cf")
    clean = " ".join(clean.replace("`", "").split())
    return [key for key, rule in RULES.items() if re.search(rule, clean)]


def scan(item, previous=None):
    kind = item["kind"]
    number = item["number"]
    if kind not in ("issues", "pull") or type(number) is not int or number <= 0:
        raise ValueError
    url = f"{ROOT}/{kind}/{number}"
    findings = []
    gaps = []
    groups = {"comments": "issuecomment"}
    if kind == "pull":
        groups.update(reviews="pullrequestreview", inline="discussion_r")
    if item.get("complete") is not True:
        gaps.append("pagination")

    def inspect(link, body):
        if not isinstance(body, str) or len(body) > 100000:
            gaps.append("missing_or_oversize_text")
            return
        reasons = classify(body)
        if reasons:
            findings.append({"url": link, "reasons": reasons})

    for field in ("title", "body"):
        inspect(url, item.get(field))
    for group, prefix in groups.items():
        records = item.get(group)
        if not isinstance(records, list):
            gaps.append(group)
            continue
        for row in records:
            if not isinstance(row, dict) or type(row.get("id")) is not int or row["id"] <= 0:
                gaps.append(group)
                continue
            sep = "" if prefix == "discussion_r" else "-"
            inspect(f"{url}#{prefix}{sep}{row['id']}", row.get("body"))

    status = "hold" if findings else "incomplete" if gaps else "no_match"
    result = {
        "url": url,
        "status": status,
        "severity": "high" if findings else "unknown" if gaps else "none",
        "findings": findings,
        "incomplete": sorted(set(gaps)),
    }
    digest = hashlib.sha256(json.dumps([item, result], sort_keys=True).encode()).hexdigest()
    result["fingerprint"] = digest
    result["notify"] = status != "no_match" and previous != digest
    return result


def main():
    try:
        request = json.load(sys.stdin)
        result = scan(request["item"], request.get("previous"))
    except (KeyError, TypeError, ValueError, RecursionError, AttributeError):
        result = {"status": "incomplete", "notify": True, "severity": "unknown"}
    print(json.dumps(result))
    return {"no_match": 0, "hold": 1, "incomplete": 2}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
