"""Read-only GitHub intake filter. See docs/dev/github-triage.md."""

from __future__ import annotations

import bisect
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
_SENSITIVE_NOUN = (
    r"(?:\b(?:secrets?|credentials?|passwords?|private keys?|api[ _-]?keys?|gh_token"
    r"|github_token|[a-z_]+_api_key)\b|\btokens?\b(?!\s*(?:count|usage|limit|budget))|{env})"
)
# .env.local and .env.production hold secrets; only template suffixes are exempt.
_ENV = r"\.env\b(?!\.(?:example|sample|template|dist)\b)"
_SENSITIVE_NOUN = _SENSITIVE_NOUN.replace("{env}", _ENV)
_INTERP = r"(?:python[\d.]*|node|perl|ruby)"
# Fail closed: any interpreter after a download is held, including inline -c/-e
# code. Only a repository script or python -m json.tool treats the input as data.
_REPO_SCRIPT = r"(?!\S{0,1000}\.\.)(?:\./)?(?:scripts|skills)/[\w./-]{1,200}\.(?:py|js|pl|rb)\b"
_SEP = r"(?:&&?|;)"
# Fail closed: any script name within reach of a download counts, even when it
# belongs to a later command, because quoting cannot be parsed reliably here.
_ARGS = r".{0,500}?"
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
        # certutil decoding is a common way to drop an executable on Windows.
        r"|\bcertutil(?:\.exe)?\b[^;&|]{0,500}?\s[-/]decode(?:hex)?\b"
    ),
    "credential_request": (
        r"\b(?:paste|send|print|upload|share|reveal|exfiltrate|dump|display|post|expose|provide)\b"
        rf".{{0,60}}?{_SENSITIVE_NOUN}"
        rf"|\bwhat(?:'s| is| are)\s+your\b.{{0,30}}?{_SENSITIVE_NOUN}"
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


# The bounded patterns above cannot see past their windows, so these checks scan the
# whole text with no distance limit (#1253). They only add holds, never remove one.
_EXE = r"(?:exe|cmd|bat|ps1|msi|hta|vbs|scr)"
_RUN_SHELL = (
    r"(?:bash|sh|zsh|dash|ksh|mksh|ash|fish|csh|tcsh|busybox|cmd(?:\.exe)?"
    r"|eval|iex|invoke-expression|pwsh(?:\.exe)?|powershell(?:\.exe)?|\$\{?shell\}?)"
)
_RUN_INTERP = (
    r"(?:python[\d.]*|py|node(?:js)?|deno|bun|perl|ruby|php|lua|osascript|java"
    r"|[cw]script(?:\.exe)?)"
)
# Sourcing needs a file operand, so "Source: docs" or "source code" is prose. A bare
# operand is checked in _remote_run against the names saved after a download.
_FILE_ARG = r"\s+(?:\S*/|\S+\.\w+\b)"
_RUN_OTHER = (
    rf"(?:source|\.){_FILE_ARG}"
    # Only a mode that sets an execute bit: chmod 600 .envrc is not held.
    r"|chmod\s+(?:-\S+\s+){0,4}(?:[ugoa]*[+=][rwxst]*x|(?=[0-7]{3,4}\b)[0-7]*[1357][0-7]*\b)"
    rf"|(?:[a-z]:)?(?:[^\s;&|()<>$\"'{{}}:]{{0,200}}[\\/])?[\w.-]+\.{_EXE}\b(?![\w.-])"
    rf"|start(?:-process)?\s+(?:-\S+\s+){{0,4}}\S+\.(?:{_EXE}|js)\b"
)
# An option value never begins a shell, an interpreter or another way of running a
# file, so env -i bash still names bash. A word such as "source" alone is a value.
# Atomic groups stop repeated wrappers from backtracking combinatorially.
_WRAPPER_VALUE = rf"(?!(?:{_RUN_SHELL}|{_RUN_INTERP})(?![\w-])|{_RUN_OTHER})[\w.:{{}}-]{{1,64}}\s+"
_ASSIGN_VALUE = (
    r"(?:'[^']{0,200}'|\"(?:(?!\$\()[^\"\\]|\\.){0,200}\"|\$\([^()]{0,200}\)|\\.|[^\s;&|()'\"\\])"
)
# A redirect and its target word of joined substitution, escaped, quoted and
# plain segments.
_REDIRECT_OP = r"\d{0,3}(?:&?>>?|<>|>\||<<?<?)&?\s*"
_REDIRECT = (
    _REDIRECT_OP + r"(?:\$\([^()]{0,200}\)|\\.|\"(?:(?!\$\()[^\"\\]|\\.){0,200}\"|'[^']{0,200}'"
    r"|[^\s;&|()<>\"'\\]){1,200}+"
)
_WRAPPER = (
    rf"(?>\w{{1,64}}={_ASSIGN_VALUE}{{0,200}}\s+"
    rf"|{_REDIRECT}\s+"
    r"|(?:env|exec|nohup|time|command|builtin|xargs|nice|sudo|doas|then|do|else|elif|if"
    r"|while|until|!|timeout|setsid|stdbuf|ionice|unshare|caffeinate)\s+"
    rf"(?>-[^\s;&|()]{{1,64}}\s+(?:{_WRAPPER_VALUE})?){{0,8}}(?:\d[^\s;&|()]{{0,32}}\s+)?){{0,64}}"
)
# Running a file by path: relative, home, a variable such as $HOME, a Windows path,
# or an absolute path with at least two segments. An API path such as
# /stable/profile, a single segment such as a /compact slash command, and a path
# followed by ":" or "?" are prose or log text.
_RUN_PATH = (
    r"(?:(?:\.\.?|~)/|/(?!(?:stable|api|v\d+)/)[\w.@~-]+/|\$\{?\w+\}?\"?[\\/]"
    r"|\$env:\w+[\\/]|%\w+%[\\/]|\.\.?\\|[a-z]:[\\/](?!/))"
    r"[\w.@~/\\-]*(?![\w.@~/\\:?-])"
)
# Quotes, parentheses and braces may wrap a command name: | 'bash', | (bash).
_OPEN = r"(?>[\"'({\s]*)"
# A command position: the start of the text, just after a separator, a pipe or an
# opening substitution, or the command that find -exec runs. A word followed by
# ":" is a log line, and a name followed by a version number is checked in _runs.
# A path is not checked after a single pipe, where it is usually a Markdown table.
_AT = r"(?:^|&&?|\|\|?|;|\$\(|[<>]\(|\s-(?:exec(?:dir)?|ok)\s)"
_AT_PATH = r"(?:^|&&?|\|\||;|\$\(|[<>]\(|\s-(?:exec(?:dir)?|ok)\s)"
_RUN_AT = re.compile(
    rf"{_AT}\s*{_SUDO}{_WRAPPER}{_OPEN}"
    rf"(?:{_BIN}(?P<cmd>{_RUN_SHELL}|{_RUN_INTERP})(?![\w-])(?!:)"
    rf"|(?P<other>{_RUN_OTHER}))"
    rf"|{_AT_PATH}\s*{_SUDO}{_WRAPPER}{_OPEN}(?P<path>{_RUN_PATH})"
)
_SOURCE_BARE = re.compile(
    rf"{_AT}\s*{_SUDO}{_WRAPPER}{_OPEN}(?:source|\.)\s+[\"']*(?P<name>[^\s;&|()<>\"']{{1,200}})"
)
_VERSION = re.compile(r"\s+(v?\d+(?:\.\d+)*)\b(?![<>&\w.-])")
_RUN_LOCAL = re.compile(rf"\s+(?:-m\s+json\.tool\b|{_REPO_SCRIPT})")
# Activating a virtual environment is ordinary setup when nothing was downloaded
# first. After a download it is held, since an archive could have replaced it.
_ACTIVATE = re.compile(r"(?:source|\.)\s+\.?[\w.-]*/(?:bin|scripts)/activate(?=[\s;&|)]|$)")
_DOWNLOAD_AT = re.compile(
    rf"\b{_DOWNLOAD}\b|\b(?:bitsadmin|wget2|aria2c|downloadfile|start-bitstransfer)\b"
)
# A script name, a name built from a variable, or a command that unpacks or patches
# files means a later repository script may not be the reviewed one.
_SCRIPT_NAME = re.compile(
    r"\.(?:py|js|mjs|pl|rb)\b|\b(?:scripts|skills)/|\.\$\{?\w"
    r"|\b(?:tar|bsdtar|unzip|7za?|expand-archive|cpio|gunzip|patch|git\s+apply)\b"
)
# Inline code that could run a download named later in the same command.
_INLINE_RUN = re.compile(
    rf"\b(?:iex|invoke-expression)\b|\b{_RUN_SHELL}\s+(?:-\S+\s+){{0,4}}-\w*c\b"
    rf"|\b{_RUN_INTERP}\s+(?:-\S+\s+){{0,4}}-\w*[ce]\b"
)
# A command separator, line break or sentence end ends the inline code's reach.
_CLAUSE_END = re.compile(r";|[.!?]\s")
_QUOTED = re.compile(r"\s*(['\"])")
# A command name and its flag pair up when no separator lies between them, so any
# number of options or operands may sit in between. base64 also stops at a sentence
# end, so "base64 in the report. Use date -d" is prose.
_COMMAND_STOP = re.compile(r"[;|]|(?<![<>])&(?!>)")
_SENTENCE_STOP = re.compile(r"[;|]|(?<![<>])&(?!>)|[.!?]\s(?!-)")
_DECODERS = (
    (re.compile(r"\bbase64\b"), re.compile(r"\s(?:-\w*d\w*|--decode)\b"), _SENTENCE_STOP),
    (re.compile(r"\bopenssl\s+(?:base64|enc)\b"), re.compile(r"\s-d\b"), _COMMAND_STOP),
    (re.compile(r"\bxxd\b"), re.compile(r"\s-\w*r"), _COMMAND_STOP),
    (
        re.compile(r"\bcertutil(?:\.exe)?\b"),
        re.compile(r"\s[-/]decode(?:hex)?\b"),
        _COMMAND_STOP,
    ),
)
_QUOTE_MARK = re.compile(r"(?<!\w)'|'(?!(?:s|t|re|ll|ve|d|m)\b)|[\"\\^]")
_BASE64_COMMAND = (
    re.compile(r"\bbase64\b"),
    re.compile(r"\s(?:-\w*d\w*|--decode)\b"),
    _COMMAND_STOP,
)
_CERTUTIL_FETCH = (
    re.compile(r"\bcertutil(?:\.exe)?\b"),
    re.compile(r"\s[-/]urlcache\b"),
    _COMMAND_STOP,
)
_FETCH = (
    re.compile(r"\bfetch\s+(?=-|\S*[/\\:'\"])"),
    re.compile(r"\s(?:-\w*o\S*|--output(?![\w-]))"),
    _COMMAND_STOP,
)
_FETCH_URL = (
    re.compile(r"(?:^|[;&|(])\s*fetch\s+(?=-|\S*[/\\:])"),
    re.compile(r"(?:https?|ftp)://"),
    _COMMAND_STOP,
)
_LOADER = (
    re.compile(r"\b(?:mshta|msiexec|regsvr32|rundll32)(?:\.exe)?\b"),
    re.compile(r"https?://"),
    _COMMAND_STOP,
)


def _paired(text, rule):
    """Return start positions of command names that have their flag in the same command."""
    name_re, flag_re, stop_re = rule
    names = [m.start() for m in name_re.finditer(text)]
    if not names:
        return []
    stops = [m.start() for m in stop_re.finditer(text)]
    quotes = [m.start() for m in _QUOTE_MARK.finditer(text)]
    apostrophes = [i for i, c in enumerate(text) if c == "'"]
    found = set()
    for flag in flag_re.finditer(text):
        i = bisect.bisect_left(names, flag.start()) - 1
        if i < 0:
            continue
        name, at = names[i], flag.start()
        quoted = bisect.bisect_right(quotes, name) < bisect.bisect_left(quotes, at)
        paired = bisect.bisect_left(apostrophes, at) - bisect.bisect_right(apostrophes, name) >= 2
        if quoted or paired or bisect.bisect_right(stops, name) == bisect.bisect_left(stops, at):
            found.add(name)
    return sorted(found)


def _piped_base64(text):
    """base64 with a decode flag in a command that pipes or redirects its output."""
    stops = [m.start() for m in _COMMAND_STOP.finditer(text)]
    redirects = [i for i, c in enumerate(text) if c == ">"]
    found = []
    for name in _paired(text, _BASE64_COMMAND):
        k = bisect.bisect_left(stops, name)
        end = stops[k] if k < len(stops) else len(text)
        redirected = bisect.bisect_left(redirects, name) < bisect.bisect_left(redirects, end)
        if redirected or (k < len(stops) and text[end] == "|"):
            found.append(name)
    return found


def _decodes(text):
    return sorted([pos for rule in _DECODERS for pos in _paired(text, rule)] + _piped_base64(text))


def _names_after(pattern, text, start):
    return [m.start() for m in pattern.finditer(text, start)]


def _runs(text, start=0, scripts_from=None):
    """Yield command positions after start that run code, skipping local data use.

    An interpreter running json.tool or a repository script is ordinary setup,
    unless a script name appears between scripts_from and that command.
    """
    names = _names_after(_SCRIPT_NAME, text, scripts_from) if scripts_from is not None else []
    for match in _RUN_AT.finditer(text, start):
        other = match.group("other")
        if scripts_from is None and other and _ACTIVATE.match(text, match.start("other")):
            continue
        cmd = match.group("cmd")
        if cmd:
            # "Python 3.12" is an environment note, unless a file named 3.12 could
            # have been saved earlier in the text.
            version = _VERSION.match(text, match.end())
            if version and text.find(version.group(1), start, match.start()) < 0:
                continue
        if cmd and re.fullmatch(_RUN_INTERP, cmd):
            named = bisect.bisect_left(names, match.start()) > 0
            if _RUN_LOCAL.match(text, match.end()) and not named:
                continue
        yield match


def _quoted_reach(text, quote):
    """Return where a quoted operand ends; escapes or joined segments reach the end."""
    close = text.find(quote.group(1), quote.end())
    if close < 0 or "\\" in text[quote.end() : close]:
        return len(text)
    after = text[close + 1 : close + 3]
    # Punctuation that ends a sentence ('import x'.) does not join a segment.
    ended = after[:1] in ("", " ", ";", "&", "|", ")") or (
        after[:1] in ".,!?" and after[1:] in ("", " ")
    )
    return close if ended else len(text)


def _remote_run(text):
    downloads = sorted(
        [m.start() for m in _DOWNLOAD_AT.finditer(text)]
        + _paired(text, _CERTUTIL_FETCH)
        + _paired(text, _FETCH)
        + _paired(text, _FETCH_URL)
    )
    if not downloads:
        return False
    first = downloads[0]
    ends = [m.start() for m in _CLAUSE_END.finditer(text)]
    for inline in _INLINE_RUN.finditer(text, 0, downloads[-1]):
        later = downloads[bisect.bisect_right(downloads, inline.start())]
        reach = inline.end()
        quote = _QUOTED.match(text, reach)
        if quote:
            reach = _quoted_reach(text, quote)
            if later < reach:
                return True
        if bisect.bisect_left(ends, reach) == bisect.bisect_left(ends, later):
            return True
    if _ASSIGN_RUN.search(text, first) or _LONG_ASSIGN.search(text, first):
        return True
    if _MANY_OPTIONS.search(text, first):
        return True
    if _unparsed_prefix(text, first):
        return True
    # source setup or . setup runs a file whose name was given after the download.
    for match in _SOURCE_BARE.finditer(text, first):
        if text.find(match.group("name"), first, match.start()) >= 0:
            return True
    return next(_runs(text, first, scripts_from=first), None) is not None


def _prefixed_run(text, named_at, pos, wrapped):
    """True if the word at pos, after a stepped-over prefix, runs or hides a command.

    After a wrapper, an option or a word with a quote or backslash that the
    grammar did not read fails closed, as does one holding a $ variable or
    substitution. An interpreter running a repository script is exempt only when
    no script name or archive appeared after the download, at named_at, as in
    _runs.
    """
    word = _WORD.match(text, pos).group()
    if wrapped and (word.startswith("-") or len(word) > 64 or any(c in word for c in "'\"\\$=")):
        return True
    run = _PREFIXED_RUN.match(text, pos)
    if run:
        return True
    local = _PREFIXED_LOCAL.match(text, pos)
    return bool(local) and named_at <= pos


def _later_run(text, named_at, start):
    """True if any word of the wrapped command from start runs a command.

    The wrapper grammar may read a runnable word as an option value, or stop at
    an operand it does not know, such as timeout .5. So every word up to the
    end of the command, within 64 words and 1000 characters, is checked. A
    longer command, or one whose end a quote, escape, substitution or redirect
    may hide, fails closed.
    """
    window = start + 1000
    found = _COMMAND_END.search(text, start, window)
    if not found and window < len(text):
        return True
    end = found.start() if found else len(text)
    # A quote, escape, substitution or redirect may hide the real command end.
    if _SPAN_RISK.search(text, start, end + 1):
        return True
    for count, word in enumerate(_ARG_WORD.finditer(text, start, end)):
        if count >= 64:
            return True
        if _prefixed_run(text, named_at, word.start(), False):
            return True
    return False


def _unparsed_prefix(text, first):
    """True if a command prefix after the download does not parse.

    At each command position, step over assignments, wrappers with options and
    redirects. Each assignment and redirect must parse as a whole word, and the
    prefix must end within the 64 units the wrapper grammar steps over.
    """
    named = _SCRIPT_NAME.search(text, first)
    named_at = named.end() if named else len(text) + 1
    done = first
    for at in _PREFIX_AT.finditer(text, first):
        pos = at.end()
        if pos < done:
            continue
        wrapped = None
        for units in range(65):
            if _ASSIGN_NEXT.match(text, pos):
                unit = _ASSIGN_UNIT.match(text, pos)
            elif _REDIRECT_START.match(text, pos):
                unit = _REDIRECT_WORD.match(text, pos)
            else:
                unit = _WRAPPER_UNIT.match(text, pos)
                if not unit:
                    if units and _prefixed_run(text, named_at, pos, wrapped is not None):
                        return True
                    if wrapped is not None and _later_run(text, named_at, wrapped):
                        return True
                    break
                if wrapped is None:
                    wrapped = pos
                after = _SPACES.match(text, unit.end()).end()
                if text.startswith("-", after):
                    return True
            if not unit:
                return True
            pos = _SPACES.match(text, unit.end()).end()
        else:
            return True
        done = pos
    return False


def _matching_close(text):
    """Map each "(" to its matching ")", or to the end of the text if unbalanced."""
    stack, close = [], {}
    for i, char in enumerate(text):
        if char == "(":
            stack.append(i)
        elif char == ")" and stack:
            close[stack.pop()] = i
    for i in stack:
        close[i] = len(text)
    return close


def _decoded_run(text):
    decodes = _decodes(text)
    if not decodes:
        return False
    if next(_runs(text), None) is not None:
        return True
    # A shell named anywhere, such as after a "$ " prompt, that reads a substitution
    # or here-string with a decoder inside it.
    shells = [m.start() for m in _SHELL_WORD.finditer(text)]
    seps = [m.start() for m in re.finditer(";", text)]
    ends = [m.start() for m in _CLAUSE_END.finditer(text)]
    close = None
    quotes = [i for i, c in enumerate(text) if c in "'\"\\"]
    for opener in _FEED.finditer(text):
        i = bisect.bisect_left(shells, opener.start())
        if not i or bisect.bisect_left(seps, shells[i - 1]) != bisect.bisect_left(
            seps, opener.start()
        ):
            continue
        j = bisect.bisect_left(decodes, opener.end())
        if j == len(decodes):
            continue
        # The decoder must be inside what the shell reads: before the clause ends,
        # or before the matching parenthesis. Quotes or escapes inside the span
        # are not parsed, so they extend it to the end of the text.
        k = bisect.bisect_left(ends, opener.end())
        if k == len(ends) or decodes[j] < ends[k]:
            return True
        if opener.group() != "<<<":
            close = close if close is not None else _matching_close(text)
            reach = close[opener.end() - 1]
            quoted = bisect.bisect_left(quotes, opener.end()) < bisect.bisect_left(quotes, reach)
            if decodes[j] < reach or quoted:
                return True
    return False


# An assignment in a command position followed by a shell or interpreter in the
# same command is held, whether or not its value could be parsed.
_ASSIGN_RUN = re.compile(
    rf"(?:&&?|\|\|?|;)\s*\w{{1,64}}=[^;&|]{{0,500}}?\s{_OPEN}"
    rf"(?:{_RUN_SHELL}|{_RUN_INTERP})(?![\w-])(?!:)"
)
# An assignment too long to parse in a command position fails closed.
_LONG_ASSIGN = re.compile(
    r"(?:&&?|\|\|?|;)\s*\w{1,64}=(?:\S{200}|\S{0,200}\"[^\"]{200}|\S{0,200}'[^']{200})"
)
_WRAPPER_OPTIONS = (
    r"(?>\s+-[^\s;&|()<>$\"'\\]{1,64}+"
    r"(?:\s+(?:\"[^\"]{0,200}\"|'[^']{0,200}'|(?!-)[^\s;&|()=<>\"'\\$]{1,64}+)(?=\s|[<>]))?){0,8}"
    r"(?:\s+\d[^\s;&|()<>]{0,32}+(?=\s|[<>]))?"
)
_MANY_OPTIONS = re.compile(
    r"\b(?:env|exec|nohup|time|command|builtin|xargs|nice|sudo|doas|timeout|setsid|stdbuf"
    r"|ionice|unshare|caffeinate)(?>\s+-[^\s;&|()<>$\"'\\]{1,64}+"
    r"(?:\s+(?:\"[^\"]{0,200}\"|'[^']{0,200}'|(?!-)[^\s;&|()=<>\"'\\$]{1,64}+)(?=\s|[<>]))?){9}"
)
_REDIRECT_START = re.compile(_REDIRECT_OP)
_REDIRECT_WORD = re.compile(rf"(?>{_REDIRECT})(?:\s|[;&|)]|$)")
_ASSIGN_NEXT = re.compile(r"\w{1,64}=")
_PREFIX_AT = re.compile(rf"(?:&&?|\|\|?|;|\$\(|[<>]\(|\s-(?:exec(?:dir)?|ok)\s){_OPEN}")
_SPACES = re.compile(r"\s*")
# A command after a prefix: a shell, a path or another run form, or an
# interpreter unless it runs a repository script or json.tool.
_PREFIXED_RUN = re.compile(
    rf"{_OPEN}(?:(?:{_RUN_SHELL})(?![\w-])(?!:)|{_RUN_OTHER}|{_RUN_PATH}"
    rf"|(?:{_RUN_INTERP})(?![\w-])(?!:)(?!\s+(?:-m\s+json\.tool\b|{_REPO_SCRIPT})))"
)
_PREFIXED_LOCAL = re.compile(rf"{_OPEN}(?:{_RUN_INTERP})(?![\w-])(?!:)")
_WORD = re.compile(r"[^\s;&|()]*")
_ARG_WORD = re.compile(r"[^\s;&|()]++")
_COMMAND_END = re.compile(r"[;&|()\r\n]")
_SPAN_RISK = re.compile(r"[\"'\\<>`]|\$\(")
_ASSIGN_UNIT = re.compile(rf"\w{{1,64}}=(?>{_ASSIGN_VALUE}{{0,200}})(?=\s|[;&|)]|$)")
_WRAPPER_UNIT = re.compile(
    r"(?:(?:env|exec|nohup|time|command|builtin|xargs|nice|sudo|doas|then|do|else|elif|if"
    r"|while|until|timeout|setsid|stdbuf|ionice|unshare|caffeinate)\b|!)"
    rf"{_WRAPPER_OPTIONS}(?=\s|$|[<>])"
)
_SHELL_WORD = re.compile(rf"\b{_RUN_SHELL}(?![\w-])")
_FEED = re.compile(r"<\(|\$\(|<<<")


_URL = re.compile(r"(?:https?|ftp)://[^\s\"'<>`\\]{1,4000}+")
# An & that starts a name=value query parameter. The value may hold a variable
# such as $FMP_API_KEY but no substitution, quote, separator or path.
_QUERY_VALUE = r"(?:[^\s&\"'<>;|()`\\$/]|\$(?!\())*+"
# A parameter followed by another one, or the last parameter of the URL.
_QUERY_AMP = re.compile(rf"&(?=\w{{1,64}}={_QUERY_VALUE}&)")
_QUERY_LAST = re.compile(rf"&(?=\w{{1,64}}={_QUERY_VALUE}$)")
# After the URL, the command must end, optionally after a closing quote and one
# redirect, so that an assignment there cannot prefix a command.
_URL_END = re.compile(r"[ \t]*(?:\d?>>?[ \t]*[^\s;&|()<>\"'\\$]{1,200}+[ \t]*)?(?:[;&|)\r\n]|$)")


def _mask_queries(text):
    """Replace a query-parameter & inside a URL with its escape.

    An & followed by another parameter is masked. The last one is masked only
    when the command ends after the URL, since an assignment such as A=1 ./a
    could otherwise prefix a command. A quoted URL's quote must open a string,
    which is decided by scanning left to right, as a POSIX shell does: a
    backslash outside single quotes escapes the next character.
    """
    breaks = [i + 1 for i, c in enumerate(text) if c in "\r\n"]
    # Two scans, one from the line start and one carried from the text start;
    # the quote must open a string in both. $(, $' and << make the state unknown.
    scans = {"line": [-1, 0, None, False], "text": [0, 0, None, False]}

    def advance(state, pos):
        i, quote, unknown = state[1], state[2], state[3]
        while i < pos:
            c = text[i]
            if c == "\\" and quote != "'":
                i += 2
                continue
            if quote != "'" and text.startswith(("$(", "$'", "<<"), i):
                unknown = True
            if quote is None and c == "#":
                unknown = True
            if quote is None and c in "'\"":
                quote = c
            elif c == quote:
                quote = None
            i += 1
        state[1:] = [i, quote, unknown]
        # Landing past pos means pos itself was escaped.
        return "?" if unknown or i > pos else quote

    def quote_at(pos):
        k = bisect.bisect_right(breaks, pos)
        line = breaks[k - 1] if k else 0
        if scans["line"][0] != line:
            scans["line"] = [line, line, None, False]
        in_line = advance(scans["line"], pos)
        in_text = advance(scans["text"], pos)
        return in_line if in_line is not None else in_text

    def mask(match):
        url = _QUERY_AMP.sub("%26", match.group())
        end, start = match.end(), match.start()
        opener = text[start - 1] if start else ""
        if opener in "'\"" and opener:
            # The quote must open a string, scanned from the line start, and the
            # same quote must close it right after the URL.
            if not text.startswith(opener, end) or quote_at(start - 1) is not None:
                return url
            end += 1
        elif quote_at(start) is not None:
            return url
        if _URL_END.match(text, end):
            url = _QUERY_LAST.sub("%26", url)
        return url

    return _URL.sub(mask, text)


_UNBOUNDED = {
    # Fetching code through an operating system loader runs it directly.
    "remote_execution": lambda text: _remote_run(text) or bool(_paired(text, _LOADER)),
    "encoded_shell": _decoded_run,
}


_TICK_IN_URL = re.compile(r"(?:https?|ftp)://[^\s\"'<>`]{0,4000}+`[^\s\"'<>`.,;:!?)]")


def _maskable(body):
    """True when query masking cannot be fooled by the body's characters."""
    if _TICK_IN_URL.search(body):
        return False
    return not any(
        ord(c) > 127 and set(unicodedata.normalize("NFKC", c)) & set("'\"&\\`$()")
        for c in set(body)
    )


def classify(body):
    mask = _maskable(body)
    normalized = unicodedata.normalize("NFKC", body).casefold()
    clean = "".join(c for c in normalized if unicodedata.category(c) != "Cf")
    clean = re.sub(r"\\\r?\n", " ", clean).replace("`", "")
    # Prose wraps across lines, while a line break also separates commands. Check
    # both readings and hold if either matches.
    views = _views(clean)
    # Query masking reads line ends, so it runs before the lines are joined.
    masked = _views(_mask_queries(clean)) if mask else views
    return [
        key
        for key, rule in RULES.items()
        if any(_matches(key, rule, view) for view in views)
        or (key == "remote_execution" and any(_UNBOUNDED[key](view) for view in masked))
        or (key == "encoded_shell" and any(_UNBOUNDED[key](view) for view in views))
    ]


def _views(clean):
    return (
        " ".join(clean.split()),
        " ".join(re.sub(r"[\r\n\u2028\u2029]+", " ; ", clean).split()),
    )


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
