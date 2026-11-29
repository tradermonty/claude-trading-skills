# Security policy

Read the [privacy and data handling policy](docs/en/privacy.md)
([日本語](docs/ja/privacy.md)) before using personal trading data or session mining.
It documents local storage, external providers, redaction limits, retention and
[tested backup/restore](docs/dev/thesis-backup-restore.md).

## Reporting a vulnerability

At the 2026-11-14 capability check, GitHub private vulnerability reporting was
**disabled** for this repository. There is no documented private security mailbox.
Do not post vulnerability details, exploit payloads, credentials or personal data
in public Issues or PRs. If GitHub's private reporting form is available when you
report, use it; otherwise open only a minimal contact request without sensitive
details to arrange a private channel with the maintainer. That request is public
and is not itself a confidential report. Private reporting/scanning setup remains
separate work (#611); this document does not enable it or promise a response SLA.

If a key has leaked, revoke/rotate it with its provider promptly. Removing a file
from the latest commit does not erase copies, Git history or published artifacts.
Do not include the key in a report.

## Supported code and runtimes

| Code line | Security-fix policy |
| --- | --- |
| Current `main` | Target for fixes; validate the exact updated snapshot |
| Historical commits / copied skill packages | No separate maintained fix branch; update and revalidate |

Security fixes target the current `main` branch. Older snapshots and independently
copied skill packages have no separate maintained security-fix branch commitment;
update and revalidate before use. No GitHub Releases were listed at the above
check; do not infer a maintained version line from that observation.

The canonical [Python support configuration](config/python-support.json) defines
root development/CI as Python `>=3.11.5,<3.14` and standalone skill compatibility
with a Python 3.9 minimum. Compatibility is not a promise
of upstream security maintenance for every Python version. Choose a runtime still
receiving upstream security updates and follow the canonical configuration for
actual tested versions. CI is evidence for the tested snapshot, not a guarantee
that an integration, credential, or broker operation is safe.

## Contribution controls and limits

Install both repository pre-commit and pre-push hooks. The private-path guard
checks the whole active Git index, including forced additions and alternate
indexes; root CI tests also audit the checkout index. It permits only the two
empty regular `state` placeholders. It does not scan arbitrary contents or protect
private data placed in public fixture paths. Secret-scanning exclusions and
external model/tool disclosures are described in the privacy policy.

Use fictional fixtures in public tests and reviews. Never attach real account
exports, session transcripts, provider payloads or recovery copies to a PR.

## Hardening controls and their limits

- **Redaction.** `skills/skill-idea-miner/scripts/redact.py` masks key shapes
  (`sk-`, `ghp_`, AWS, Alpaca, Slack, JWT), `key=value` / query-string secrets,
  private key blocks, emails, IBANs, UK sort codes + account numbers and card-like
  numbers. The miner applies it to extracted log text, `claude -p` prompts, logged
  CLI output and every file it writes; the scorer applies it to its inputs. It is
  pattern-based and over-redacts digit runs, but misses names, addresses, free-text
  identifiers and unusual key formats. Mining is opt-in (`--project` or
  `SKILL_IDEA_MINER_OPT_IN=1`); `--list-logs` previews which files would be read.
  Review output before sharing it.
- **Permission declarations.** Each skill's `SKILL.md` declares a `permissions:`
  block: `network` (hosts its scripts may contact), `links` (URLs only shown to the
  user) and `env` (variables read). `scripts/check_skill_permissions.py --strict`
  enforces it in CI and the `skill-frontmatter` hook. It is a lint, not a boundary:
  it sees only literal URLs and `os.getenv` / `os.environ` names in Python scripts.
- **Sandbox.** `Dockerfile.sandbox` (digest-pinned base images, tracked by
  Dependabot) runs skills and unattended automation as a non-root user; run it with
  `--read-only --cap-drop ALL --security-opt no-new-privileges --network none` (the
  full command is in the file header). Network-using skills need an egress allowlist
  limited to their declared `network` hosts. The container is the boundary only if
  personal data, broker keys and the host home directory are not mounted into it.
- **Static analysis.** `.github/workflows/codeql.yml` runs CodeQL with actions
  pinned to commit SHAs.

Report a problem in these controls the same way as any other vulnerability (see
above); never include real keys or session content in the report.
