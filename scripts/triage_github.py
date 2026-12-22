"""Read-only GitHub intake filter. See docs/dev/github-triage.md."""

from __future__ import annotations

import hashlib
import json
import re
import sys
import unicodedata

ROOT = "https://github.com/tradermonty/claude-trading-skills"
_DOWNLOAD = r"(?:curl|wget|irm|iwr|invoke-webrequest|invoke-restmethod|downloadstring)"
_SUDO = r"(?:sudo\s+(?:-{1,2}[\w=-]*(?:\s+[\w.-]+)?\s+){0,8})?"
_BIN = r"(?:[^\s;&|]{0,200}/)?(?:env\s+)?"
_SHELL = r"(?:bash|sh|zsh|iex|invoke-expression|pwsh|powershell)"
# PowerShell accepts any unambiguous prefix of -EncodedCommand, plus the -ec alias.
_ENCODED = "|".join(["ec"] + ["encodedcommand"[:i] for i in range(1, 15)])
_SECRET = (
    r"(?:\b(?:secrets?|credentials?|passwords?|private keys?|api[ _-]?keys?|gh_token"
    r"|github_token|[a-z_]+_api_key)\b|\btokens?\b(?!\s*(?:count|usage|limit|budget))|{env})"
)
# .env.local and .env.production hold secrets; only template suffixes are exempt.
_ENV = r"\.env\b(?!\.(?:example|sample|template|dist)\b)"
_SECRET = _SECRET.replace("{env}", _ENV)
_INTERP = r"(?:python[\d.]*|node|perl|ruby)"
# Fail closed: any interpreter after a download is held, including inline -c/-e
# code. Only a repository script or python -m json.tool treats the input as data.
_REPO_SCRIPT = r"(?!\S{0,1000}\.\.)(?:\./)?(?:scripts|skills)/[\w./-]{1,200}\.(?:py|js|pl|rb)\b"
_SEP = r"(?:&&?|;)"
# Text after a download up to an interpreter in command position: the download's
# own arguments in practice, even when a quoted URL contains ; or &.
_ARGS = (
    r"(?:(?!(?:&&?|;|\|)\s*(?:sudo\s+)?(?:\S{0,100}/)?(?:env\s+)?"
    r"(?:python[\d.]*|node|perl|ruby)\b).){0,500}?"
)
_LOCAL = rf"(?!\s+(?:-m\s+json\.tool\b|{_REPO_SCRIPT}))"
RULES = {
    "remote_execution": (
        # Piped straight into an interpreter: curl ... | sh, iwr ... | iex.
        rf"\b{_DOWNLOAD}\b.{{0,500}}?\|\s*{_SUDO}{_BIN}(?:{_SHELL}|{_INTERP}{_LOCAL})\b"
        # A download followed by any shell or interpreter is held (fail closed), unless
        # the interpreter runs a repository script or json.tool on the saved data.
        rf"|\b{_DOWNLOAD}\b.{{0,500}}?{_SEP}\s*{_SUDO}{_BIN}(?:{_SHELL}|{_INTERP}{_LOCAL})\b(?!:)"
        # A download that names a script file or a repository path is never exempt.
        rf"|\b{_DOWNLOAD}\b{_ARGS}(?:\.(?:py|js|mjs|pl|rb)\b|\b(?:scripts|skills)/)"
        rf".{{0,500}}?(?:{_SEP}|\|)\s*{_SUDO}{_BIN}{_INTERP}\b(?!:)"
        rf"|\b(?:iex|invoke-expression)\b.{{0,80}}?\b{_DOWNLOAD}\b"
        rf"|\b(?:bash|sh|zsh)\s+-\w*c\b.{{0,80}}?\b{_DOWNLOAD}\b"
        rf"|(?:<|\$)\(\s*{_DOWNLOAD}\b"
    ),
    "encoded_shell": (
        rf"\b(?:powershell|pwsh)(?:\.exe)?\b.{{0,120}}?\s-(?:{_ENCODED})\b"
        r"|\bfrombase64string\s*\(|\bbase64\s+(?:-d|--decode)\s*\|"
        r"|\beval\b.{0,80}?\bbase64\s+(?:-d|--decode)\b"
    ),
    "credential_request": (
        r"\b(?:paste|send|print|upload|share|reveal|exfiltrate|dump|display|post|expose|provide)\b"
        rf".{{0,60}}?{_SECRET}"
        rf"|\bwhat(?:'s| is| are)\s+your\b.{{0,30}}?{_SECRET}"
        # Treated as a request unless it is plainly about metadata or setup.
        r"(?!s?(?:\s+(?:plan|tier|quota|limit|usage|rate|subscription|manager|environment"
        r"|env|variable|name|stored|setup|config|format|length|scope|permissions?)){1,3}\s*(?:[?.!]|$))"
        rf"|\bcat\s+\S*(?:\.ssh/|id_rsa|id_ed25519|{_ENV}|\.aws/credentials|\.netrc)"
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
    clean = re.sub(r"\\\r?\n", " ", clean).replace("`", "")
    # Prose wraps across lines, while a line break also separates commands. Check
    # both readings and hold if either matches.
    views = (
        " ".join(clean.split()),
        " ".join(re.sub(r"[\r\n\u2028\u2029]+", " ; ", clean).split()),
    )
    return [key for key, rule in RULES.items() if any(_matches(key, rule, view) for view in views)]


# A warning such as "never share your API key" is not a request for one. Only a
# negation that opens the clause counts, so "could you not paste" still matches.
_NEGATED = re.compile(r"(?:^|[.,;:!?]\s*|\bplease\s+)(?:never|do not|don'?t|avoid)\s+$")


def _matches(key, rule, text):
    pattern = re.compile(rule)
    match = pattern.search(text)
    while match:
        if key != "credential_request" or not _NEGATED.search(
            text, max(0, match.start() - 30), match.start()
        ):
            return True
        # Restart just after the negated verb so a later request is still seen.
        match = pattern.search(text, match.start() + 1)
    return False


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
