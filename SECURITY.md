# Security policy

Read the [privacy and data handling policy](docs/en/privacy.md)
([日本語](docs/ja/privacy.md)) before using personal trading data or session mining.
It documents local storage, external providers, redaction limits, retention and
[tested backup/restore](docs/dev/thesis-backup-restore.md).

## Automated triage

See [agent instructions](AGENTS.md) for handling untrusted reports and
suspicious fixes. Enforce credential and network limits in the runner.

## Reporting a vulnerability

GitHub private vulnerability reporting was **disabled** for this repository
when checked on 2026-12-19. There is no documented private security mailbox.
Do not post vulnerability details, exploit payloads, credentials or personal data
in public Issues or PRs.

If GitHub's private reporting form is available when you report, use it.
Otherwise, if you are comfortable making a public request, use the
[contact request form](https://github.com/tradermonty/claude-trading-skills/issues/new?template=contact_request.yml)
to ask how to reach a maintainer privately. The request and your username are
public. Keep details out of the title, body and comments. Share them only through
an agreed private channel. Private reporting setup remains separate work (#611).
This process does not guarantee a response time.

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
update and revalidate before use. No GitHub Releases were listed at the
2026-11-14 check. This observation does not imply a maintained version line.

The canonical [Python support configuration](config/python-support.json) defines
root development/CI as Python `>=3.11.5,<3.14` and standalone skill compatibility
with a Python 3.9 minimum. Compatibility is not a promise
of upstream security maintenance for every Python version. Choose a runtime still
receiving upstream security updates and follow the canonical configuration for
actual tested versions. CI is evidence for the tested snapshot, not a guarantee
that an integration, credential, or broker operation is safe.

## Contribution controls and limits

[Code owners](docs/dev/codeowners.md) lists the security-sensitive paths. A
read-only CI job shows which of them a pull request changes. Neither one makes
a review mandatory.

Install both repository pre-commit and pre-push hooks. The private-path guard
checks the whole active Git index, including forced additions and alternate
indexes; root CI tests also audit the checkout index. It permits only the two
empty regular `state` placeholders. It does not scan arbitrary contents or protect
private data placed in public fixture paths. Secret-scanning exclusions and
external model/tool disclosures are described in the privacy policy.

Use fictional fixtures in public tests and reviews. Never attach real account
exports, session transcripts, provider payloads or recovery copies to a PR.
