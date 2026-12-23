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
so two repository scripts after a data download are held.

### After a download, at any distance

Line breaks are read as command separators. These forms are held however long
the text in between:

- A shell, an interpreter (including `java`, `cscript` and `wscript`), `eval`,
  `source` or `.` of a file, or `chmod` with an execute bit. A bare `source
  setup` is held when `setup` was named after the download.
- A command that runs a file by path or a Windows executable by name, including
  `$HOME/`, `$env:TEMP\`, `%TEMP%\` and drive paths.
- Inline `-c` or `-e` code, or `iex`, before a download in the same clause. A
  quoted operand reaches its closing quote across separators, or the end of the
  text when it holds escapes or joined quoted segments.

The following do not hide a command:

- quotes, parentheses and `$SHELL`
- shell keywords such as `if`, `while` and `!`
- wrappers such as `env`, `timeout`, `setsid` or `sudo` with their options
- variable assignments, quoted or not
- `>(...)` and `find -exec`

An assignment followed by a shell or interpreter in the same command is held,
whether or not its value can be parsed.

Downloads include `curl`, `wget`, `wget2`, `aria2c`, `fetch -o`, the PowerShell
web cmdlets, `DownloadString`, `DownloadFile`, `Start-BitsTransfer`, `bitsadmin`
and `certutil -urlcache`. `mshta`, `msiexec`, `regsvr32` or `rundll32` with a URL
is held.

### Decoding

`base64` with a decode flag, `openssl base64|enc -d`, `xxd -r` or `certutil
-decode` is held when any shell or interpreter command appears in the same text,
before or after it. The decode flag must be in the same command as the decoder,
with any number of options or operands between them. For base64 a sentence end
also ends the command unless the flag is piped on, so `base64 in the report. Use
date -d` is prose. A quote between a command and its flag may hide a separator,
so they still pair. A shell named anywhere that
reads a substitution or here-string with a decoder inside it is held, including
nested substitutions.

### Exemptions and conservative holds

- Inside a URL, an `&` that starts a `name=value` parameter, as in `?a=1&b=2`,
  does not start a command. The value may hold a variable such as
  `$FMP_API_KEY`, but no substitution, quote, separator or path. The last
  parameter counts only when the command ends after the URL, optionally after a
  closing quote and one redirect, since `?q=1&A=1 ./a` runs `./a`. A body with a
  backtick inside a URL, or with a non-ASCII character that normalizes to a
  quote, `&`, `$`, a parenthesis or a backslash, is checked without this rule.
- `fetch` is a download when an option, a path or a quote follows it, or at a
  command position with a URL.
- `python3 -m json.tool` and repository scripts are exempt, unless a script name,
  a name built from a variable, an archive extraction or a patch appears after
  the download.
- A name followed by a version number, such as `Python 3.12`, is not a command
  unless that number appears after the download, where it could be a saved file.
- Activating a virtual environment is exempt only when nothing was downloaded.
- These are not treated as commands:
  - a path followed by `:` or `?`
  - a single-segment path such as a `/compact` slash command
  - an API path such as `/stable/profile`
  - a path in a Markdown table cell
  - a bare relative path such as `dir/tool`
- Prose that names a command after a download is held, for example
  `python3 -m pytest` at the start of a line or `'python3' is not recognized`.
  The next word is an argument the author controls, so it cannot prove prose.

### Known gaps

The following are not detected:

- Code that fetches or decodes inside an interpreter, such as
  `python3 -c "exec(urlopen(...).read())"`.
- Other decoders, such as `uudecode` or `gzip -d`, piped to a shell.
- Runners outside the lists above, such as `make` or `awk -f`.
- Installers that fetch by themselves, such as `npx`, `pip install <url>`,
  `git clone` or `gh release download`.
- Line breaks other than `\n`, `\r`, U+2028 and U+2029.
- A wrapper option whose value is an absolute path or a variable, such as
  `env -C /tmp bash r` or `sudo -D $HOME sh r`. A relative or home path value,
  and the `--opt=value` form, are read.
- A backtick command substitution inside an argument, such as a URL or a
  wrapper option value like `` env -C `dirname x` ./a ``. Backticks are removed
  before matching, as Markdown code spans.
- A command name split by quotes or escapes, such as `b''ash` or `ba\sh`, or run
  through a variable, such as `r=./r && $r` or `PATH=. r`.

### Other rules

A warning such as "never share your API key" is not a credential request, but only a
negation that opens the clause counts. Template files such as .env.example are
exempt; .env.local and other variants are not. A match describes behavior, not
malicious intent. Patterns can miss paraphrases and obfuscation. Never fetch
links to check them.

Run offline tests with `python3 -m pytest scripts/tests/test_triage_github.py -q`.
