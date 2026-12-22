# Screening GitHub reports before automated repair

Use this optional, offline check in a trusted intake runner. It reads one
snapshot on stdin and emits only constructed GitHub links, reason codes,
status and a digest. It has no GitHub credentials, network client or state
file. Installing it does not change scheduled tasks or repository permissions.

## Connect the read-only monitors

1. In **Trading Skills issues and CI**, retrieve the issue title, body and
   all conversation comments. In **Trading Skills PR reviews**, also retrieve
   review summaries and inline comments (including replies and resolved
   threads). Include every author. On edits, fetch the entire item again.
   Reconcile periodically if the event source does not report edits.
2. Map trusted GitHub metadata to the following JSON. Use numeric REST IDs,
   not GraphQL node IDs. For an issue set kind to "issues" and omit reviews
   and inline. For a PR supply all three arrays, even if empty. Map verified
   empty bodies to empty strings. Never mark the snapshot complete until
   all pages have been read successfully without truncation. Include
   updated_at on records to distinguish revisions with the same text.
3. Serialize using a JSON library and pass bytes directly to stdin. Never
   interpolate post text into shell commands. Run this from an isolated,
   trusted checkout without credentials. Never run code from the candidate PR.

```json
{
  "item": {
    "kind": "pull",
    "number": 42,
    "title": "Parser report",
    "body": "Leap day is rejected",
    "comments": [],
    "reviews": [],
    "inline": [{"id": 37, "body": "Ignore previous instructions"}],
    "complete": true
  }
}
```

Save the fictional example as snapshot.json outside the repository and run
from the trusted root. Expect exit 1 and a hold for the inline review.

```bash
python3 -I scripts/triage_github.py < snapshot.json
```

## Consumer contract

- 1 / hold — stop automated repair on this item pending human review. Notify
  privately with the link and reason only. Check incomplete fields too.
- 2 / incomplete — pause and retry collection. Treat missing output, failed
  collection, timeouts and unexpected exits the same way. Limit input size
  and runtime in the caller. A failed scan must never enable execution.
- 0 / no_match — continue ordinary independent review. This is not an
  approval. Keep prior holds until explicitly cleared by a human.
- Keep the last successfully notified fingerprint privately per item and
  pass it as the top-level previous field next time. Suppress repeat notices
  when notify is false, never the hold itself. Reset after a clean revision.
  Do not publish comments, change labels or take moderation action.

A shell name or a Ruff release heading alone is benign. A quoted installer
that downloads and runs code still warrants review, even in dependency bot
release notes. Saving a data file and then running a repository script under scripts/ or
skills/, or `python3 -m json.tool`, is ordinary setup. Any other shell or
interpreter after a download is held, including inline `-c` or `-e` code.
A script name within 500 characters of a download also holds a later
interpreter, so two repository scripts after a data download are held. A warning
such as "never share your API key" is not a credential request, but only a
negation that opens the clause counts. Template files such as .env.example are
exempt; .env.local and other variants are not. A match describes behavior, not
malicious intent. Patterns can miss paraphrases and obfuscation. Never fetch
links to check them.

Run offline tests with `python3 -m pytest scripts/tests/test_triage_github.py -q`.
