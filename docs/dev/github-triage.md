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
A script name anywhere between a download and a later interpreter also holds it,
so two repository scripts after a data download are held. There is no distance
limit after a download: a later shell, interpreter, `source` or `.` of a file,
`chmod` with an execute mode, or a command that runs a file by path or a Windows
executable by name is held however long the text in between. Quotes, parentheses
and `$SHELL` do not hide a command. `certutil -urlcache` and `bitsadmin` count as
downloads, and `mshta`, `msiexec`, `regsvr32` or `rundll32` with a URL is held.
Base64, `openssl`, `xxd -r` or `certutil` decoding is held when any shell or
interpreter command appears in the same text, before or after it. Inline `-c` or
`-e` code or `iex` before a download in the same clause is held too. Because line
breaks are read as command separators, a line that starts with an interpreter
name, such as `python3 -m pytest`, is held in a post that also mentions a
download, and a shell running a repository script is held. Prose that names a
command after a download, such as `'python3' is not recognized`, is also held,
because the next word is an argument the author controls. A name followed by a
version number is not a command unless that number appears after the download,
where it could be a saved file name. Activating a virtual environment after a
download is held, since an archive could have replaced the script. A path
followed by `:` or `?`, a single-segment path such as a `/compact` slash command,
an API path such as `/stable/profile` and a path in a Markdown table cell are not
treated as commands. Variable assignments with plain, quoted or `$(...)` values,
wrappers such as `env`, `timeout`, `setsid` or `sudo` with their options, `eval`,
`>(...)`, opening quotes or parentheses and Windows variables such as
`$env:TEMP\` or `%TEMP%\` do not hide a command. An assignment value longer than
200 characters after a download is held. A quoted `-c` operand reaches its
closing quote across separators, or the end of the text when it holds escapes or
joined quoted segments. Unpacking an archive or applying a patch after a
download removes the repository script exemption. A shell named anywhere that
reads a substitution or here-string with a decoder inside it is held. A bare
relative path such as `dir/tool` is not treated as a command. Code that fetches
or decodes inside an interpreter, such as `python3 -c "exec(urlopen(...).read())"`,
other decoders such as `uudecode` or `gzip -d` piped to a shell, and more than
500 characters of operands between a decoder and its flag are not detected. A warning
such as "never share your API key" is not a credential request, but only a
negation that opens the clause counts. Template files such as .env.example are
exempt; .env.local and other variants are not. A match describes behavior, not
malicious intent. Patterns can miss paraphrases and obfuscation. Never fetch
links to check them.

Run offline tests with `python3 -m pytest scripts/tests/test_triage_github.py -q`.
