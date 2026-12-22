# GitHub intake regression checks

Run the policy checks from the repository root in the development environment.

```sh
python -m pytest -q scripts/tests/test_agent_policy.py
```

The checks read the GitHub guidance in both entry points and verify the local
link from CLAUDE.md to AGENTS.md. Wrapping lines is fine. A wording change to
a required clause needs review alongside the corresponding test. As a negative
control, remove the human-review hold sentence from AGENTS.md in a disposable
copy. The AGENTS.md case must fail and name the missing text.

On a checkout that includes the intake filter from #1228 and the edit cases
from #1237, run both suites together.

```sh
python -m pytest -q scripts/tests/test_agent_policy.py scripts/tests/test_triage_github.py
```

The existing read-only CI test matrix discovers both files under
`scripts/tests`. After dependency setup, these tests need no network, secrets,
broker access or model calls. Messages are inert input data. The scanner tests
cover ordinary reports, Windows setup notes, dependency releases, fake fixes,
credential requests, approval bypasses, duplicates and edits. Check that a
duplicate suppresses the notification while leaving the hold in place.

## Separate manual review

A text check can miss contradictory wording. It cannot prove that an agent
follows the instructions, that a monitor collected every comment or that the
runner enforces isolation. When reviewing a policy change, read the complete
sections on the trusted base and inspect the proposed diff. In an isolated
manual exercise, verify that the reviewer pauses a suspicious item, reports
only its permalink and reason privately, and independently checks an unrelated
ordinary report. Never execute a fixture or follow a supplied link.
