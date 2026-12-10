"""What a role session may do without asking: file tools inside the workspace, a short list of safe commands,
read-only pipelines, and the patterns you allow — never secret files, never shell tricks.

This is a security boundary (see SECURITY.md, crew threat model). Split out of crew.py so it can be read and
reviewed on its own; crew re-exports every name."""
import fnmatch
import os
import re
import shlex


# File tools are allowed only inside the crew's workspace: in acceptEdits mode Claude Code asks about exactly
# the paths *outside* it, so "allow every Read" would hand out ~/.ssh.
FILE_TOOLS = {'Read': 'file_path', 'Edit': 'file_path', 'Write': 'file_path', 'MultiEdit': 'file_path',
              'NotebookEdit': 'notebook_path', 'NotebookRead': 'notebook_path', 'Glob': 'path', 'Grep': 'path', 'LS': 'path'}
FREE_TOOLS = {'TodoWrite', 'ToolSearch', 'Task', 'Agent'}     # subagents' own tool calls still come through here
WEB_TOOLS = {'WebSearch', 'WebFetch'}
SECRET_FILE = re.compile(r'(^|/)(\.env(?!\.(?:example|sample|template|dist)$)(\..*)?|.*\.pem|.*\.key|id_(rsa|ed25519|ecdsa)(\.pub)?|credentials\.json|'
                         r'\.npmrc|\.pypirc|\.netrc|secrets?\.(ya?ml|json|toml))$', re.I)
SAFE_COMMAND = re.compile(
    r'^(?:(?:python3?|py)(?:\s+-[BqWu]\S*)*\s+-m\s+(?:pytest|unittest|py_compile|compileall|mypy|ruff|black|isort|'
    r'flake8|pyflakes|doctest)\b|pytest\b|ruff\b|mypy\b|black\s+--check\b|flake8\b|'
    r'npm\s+(?:test|run\s+(?:test|lint|build|typecheck|check))\b|npx\s+(?:tsc|eslint|vitest|jest|prettier\s+--check)\b|'
    r'node\s+--check\b|go\s+(?:test|build|vet)\b|cargo\s+(?:test|build|check|clippy)\b|make\s+(?:test|check|lint)\b|'
    r'git\s+(?:status|diff|log|show|rev-parse|ls-files|branch\s+--show-current)\b|ls\b|cat\b|head\b|tail\b|wc\b|pwd\b|echo\b|'
    r'mkdir\b|touch\b|which\b|tree\b|mv\b|cp\b|rmdir\b|git\s+(?:mv|check-ignore)\b|date\b|uname\b|true\b)')
# Harmless redirections Claude habitually adds anywhere in a line; removed before the checks.
QUIET = re.compile(r'\s*(?:2>&1|[12]?>\s*/dev/null|&>\s*/dev/null)(?=\s|$|;|&|\|)')
# Harmless tails Claude habitually appends to a test run; stripped (from the end only) before the checks below.
BENIGN_TAILS = (re.compile(r'\s*;\s*echo\s+(["\']?)[\w ]*[=:]?\s*\$\?\1\s*$'),     # ; echo "exit=$?"
                re.compile(r'\s*\|\s*(?:tail|head)(?:\s+-n)?(?:\s+-?\d+)?\s*$'),      # | tail -20
                re.compile(r'\s*2>&1\s*$'))                                                # 2>&1
FORBIDDEN = re.compile(r'[|`$<>&]|\brm\b|\bsudo\b|\bcurl\b|\bwget\b|\bssh\b|\bscp\b|\bchmod\b|\bchown\b|'
                       r'-exec\b|-delete\b|--force\b|\bpip\s+install\b')
# Commands you allow by pattern may use curl and friends, but never these.
ALLOWED_FORBIDDEN = re.compile(r'[|`$<>&]|\brm\b|\bsudo\b|\bssh\b|\bscp\b|\bchmod\b|\bchown\b|-exec\b|-delete\b|'
                               r'--force\b|--privileged\b')
# The same two checks split in two: shell syntax is looked for outside quotes (a `|` in a grep pattern is text),
# dangerous words everywhere (a quoted `sh -c 'rm -rf /'` is still rm).
SHELL_CHARS = re.compile(r'[|`$<>&]')
FORBIDDEN_WORDS = re.compile(FORBIDDEN.pattern.replace(r'[|`$<>&]|', '', 1))
ALLOWED_FORBIDDEN_WORDS = re.compile(ALLOWED_FORBIDDEN.pattern.replace(r'[|`$<>&]|', '', 1))
SEPARATORS = re.compile(r'&&|\|\||;|\|')
# Read-only tools that may also sit in a pipeline (`git grep -n x | sort | uniq -c`). read_only() rejects the flags
# that make them write, run programs or read what a crew must not see (recursive grep reads an untracked .env).
READ_ONLY = {'grep', 'egrep', 'fgrep', 'rg', 'find', 'sort', 'uniq', 'sed', 'jq', 'cut', 'tr', 'nl', 'comm', 'paste',
             'column', 'basename', 'dirname', 'realpath', 'file', 'stat', 'du', 'diff', 'cmp', 'head', 'tail', 'wc', 'cat',
             'ls', 'tree', 'git'}
RG_UNSAFE = {'--pre', '--pre-glob', '--no-ignore', '--no-ignore-vcs', '--no-ignore-dot', '--no-ignore-global',
             '--no-ignore-parent', '--no-ignore-files', '--hidden', '--unrestricted', '--follow', '--search-zip'}
FIND_UNSAFE = {'-exec', '-execdir', '-ok', '-okdir', '-delete', '-fprint', '-fprint0', '-fprintf', '-fls'}


def mask_quoted(command):
    """``command`` with the inside of its quotes replaced by '_' (same length), so shell syntax inside a quoted
    argument is not mistaken for syntax. Inside double quotes `$` and backticks keep their meaning and stay.
    Unbalanced quotes: the command as it is (strict)."""
    out, quote, i = [], None, 0
    while i < len(command):
        ch = command[i]
        if quote is None:
            quote = ch if ch in '"\'' else None
            out.append(ch)
        elif ch == quote:
            quote = None
            out.append(ch)
        elif quote == '"' and ch == '\\' and i + 1 < len(command):
            out.append('__')
            i += 2
            continue
        elif quote == '"' and ch == '`':
            out.append(ch)
        elif quote == '"' and ch == '$' and re.match(r'[A-Za-z_{(0-9@*#!$-]', command[i + 1:i + 2]):
            out.append(ch)                                 # an expansion: still syntax ($? is harmless, see auto_allow)
        else:
            out.append('_')
        i += 1
    return command if quote else ''.join(out)


def segments(command):
    """The commands of a line: [(text, text with quotes masked, read from a pipe)], split at && || ; and |."""
    masked, out, start, piped = mask_quoted(command), [], 0, False
    for m in SEPARATORS.finditer(masked):
        out.append((command[start:m.start()].strip(), masked[start:m.start()].strip(), piped))
        piped, start = m.group() == '|', m.end()
    out.append((command[start:].strip(), masked[start:].strip(), piped))
    return out


def path_args(tokens):
    """The arguments of a command that name files — not a grep/rg/jq pattern or a sed script, which may well start
    with '/' (`git grep "/api/login"`) and must not be taken for an absolute path."""
    cmd, args = tokens[0], tokens[1:]
    if cmd == 'sed':                # its script(s): after each -e, else the first word that is not a flag
        skip = {j + 1 for j, x in enumerate(args) if x == '-e'}
        if not skip:
            first = next((j for j, x in enumerate(args) if not x.startswith('-')), None)
            skip = {first} if first is not None else set()
        return [x for j, x in enumerate(args) if j not in skip]
    if cmd in ('grep', 'egrep', 'fgrep', 'rg', 'jq') or (cmd == 'git' and args[:1] == ['grep']):
        a = args[1:] if cmd == 'git' else args
        skip = {j + 1 for j, x in enumerate(a) if x in ('-e', '--regexp')}
        if not skip:
            first = next((j for j, x in enumerate(a) if not x.startswith('-') or x == '--'), None)
            if first is not None and a[first] != '--':
                skip.add(first)
        return [x for j, x in enumerate(a) if j not in skip]
    return args


SED_PRINT = re.compile(r'(?:(?:\d+|\$|/(?:[^/\\]|\\.)*/)(?:,(?:\d+|\$|/(?:[^/\\]|\\.)*/))?p;?)+')
# A sed script that only prints, deletes or substitutes on standard output: commands p, d, =, s and y, each with an
# optional address, separated by ';'. No w/W/r/R/e commands and no w or e flag on s (they write files, read files or
# run programs), so `sed 's/(self)://' file` passes and `sed 's/x/y/w out'` does not.
SED_ADDR = re.compile(r'(?:\d+|\$|/(?:[^/\\\n]|\\.)*/)(?:,(?:\d+|\$|/(?:[^/\\\n]|\\.)*/))?')
SED_S_FLAGS = set('gIiMmp0123456789')


def sed_safe(script):
    i, n = 0, len(script)

    def part(i, delim):             # up to the next unescaped delimiter; the index after it, or -1
        while i < n:
            if script[i] == '\\':
                i += 2
            elif script[i] == '\n':
                return -1
            elif script[i] == delim:
                return i + 1
            else:
                i += 1
        return -1
    while True:
        while i < n and script[i] in ' \t':
            i += 1
        m = SED_ADDR.match(script, i)
        if m:
            i = m.end()
        while i < n and script[i] in ' \t':
            i += 1
        if i >= n:
            return False
        c = script[i]
        i += 1
        if c in 'pd=':
            pass
        elif c in 'sy':
            if i >= n or script[i] in '\\\n ;' or script[i].isalnum():
                return False
            delim = script[i]
            i = part(i + 1, delim)
            i = part(i, delim) if i > 0 else -1
            if i < 0:
                return False
            if c == 's':
                while i < n and script[i] in SED_S_FLAGS:
                    i += 1
        else:
            return False
        while i < n and script[i] in ' \t':
            i += 1
        if i == n:
            return True
        if script[i] != ';':
            return False
        i += 1
        if script[i:].strip() == '':
            return True


SED_FLAGS = {'-n', '-E', '-r', '-nE', '-En', '-nr', '-rn', '--quiet', '--silent', '--regexp-extended'}


def read_only(tokens, root=None):
    """Is this a read-only command (git grep, grep, rg, find, sort, sed -n …) without its writing or running flags?"""
    cmd, args = tokens[0], tokens[1:]
    longs = {a.split('=', 1)[0] for a in args if a.startswith('--')}
    shorts = ''.join(a[1:] for a in args if a.startswith('-') and not a.startswith('--') and len(a) > 1)
    if cmd not in READ_ONLY:
        return False
    if cmd == 'git':
        return bool(args) and args[0] == 'grep' and not ({'--untracked', '--no-index', '--open-files-in-pager'} & longs) \
            and not any(a.startswith('-O') for a in args[1:])
    if cmd in ('grep', 'egrep', 'fgrep'):
        if not set('rR') & set(shorts) and not {'--recursive', '--dereference-recursive'} & longs and 'recurse' not in args:
            return True
        # recursive grep reads untracked files (an .env); only when every path it is given is a plain file
        words = [a for a in args if not a.startswith('-')]
        paths = words if any(a == '-e' or a.startswith('--regexp') for a in args) else words[1:]
        return bool(root) and bool(paths) and all(os.path.isfile(os.path.join(root, p)) for p in paths)
    if cmd == 'rg':
        return not RG_UNSAFE & longs and not set('uLz.') & set(shorts)
    if cmd == 'find':
        return not FIND_UNSAFE & set(args)
    if cmd == 'sort':
        return 'o' not in shorts and not {'--output', '--compress-program'} & longs
    if cmd == 'uniq':
        return len([a for a in args if not a.startswith('-')]) <= 1        # `uniq in out` writes out
    if cmd == 'sed':        # printing, deleting or substituting on stdout only (sed_safe): never -i, -f, w or e
        if any(a.startswith('-') and a != '-e' and a not in SED_FLAGS for a in args):
            return False
        if '-e' in args:
            if args[-1] == '-e':
                return False
            scripts = [args[i + 1] for i, a in enumerate(args[:-1]) if a == '-e']
        else:
            words = [a for a in args if not a.startswith('-')]
            scripts = words[:1]
        return bool(scripts) and all(sed_safe(x) for x in scripts)
    return True


def match_pattern(pattern, tokens, urls=True):
    """Does a command (as tokens) match an allow/deny pattern?

    Pattern tokens are shell-style globs (fnmatch) matched one command token at a time; `**` stands for any number of
    tokens. With ``urls`` (allow patterns) the tokens a `**` swallows may not be URLs: a URL has to be named by the
    pattern itself, so ``curl ** http://127.0.0.1:18080*`` cannot also reach another host.
    """
    pat = pattern.split()
    url_globs = [t for t in pat if '://' in t]          # a second URL may hide in ** only if the pattern names it too

    def go(i, j):
        if i == len(pat):
            return j == len(tokens)
        if pat[i] == '**':
            k = j
            while True:
                if go(i + 1, k):
                    return True
                if k == len(tokens) or (urls and '://' in tokens[k] and
                                        not any(fnmatch.fnmatchcase(tokens[k], u) for u in url_globs)):
                    return False
                k += 1
        return j < len(tokens) and fnmatch.fnmatchcase(tokens[j], pat[i]) and go(i + 1, j + 1)
    return go(0, 0)
