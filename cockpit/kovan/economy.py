"""Round trips: what a role's turn costs beyond the tokens it reads once.

Every tool call is one more request, and every request sends the role's whole context again (from the cache, but
still counted). A Developer turn with a 110k context and 180 tool calls reads about 20M tokens, most of them for
one-line probes: `sed -n` one range, look, `sed -n` the next. Several independent reads in one message — parallel
tool calls, or one shell command with several parts — cost one request.

A session counts its turn's requests that carried tool calls (``trips``: message id -> [tool calls, all read-only,
context, kind]); ``trip_stats`` turns that into what the crew trace and the crew usage keep. The measure needs no
transcript: the message ids and each request's token counts come with the stream every session already reads.

Where the context goes (``spend``): every request resends the role's context, so a request costs its context size,
whatever it asked for. Grouping the requests by what they did (searched, printed a file, edited, ran a command, a
subagent…) shows which habit the tokens pay for: in a Developer turn on a large Java service more than half of the
resent context went to requests that each made one search.
"""
import re
import shlex

READ_TOOLS = {'Read', 'Grep', 'Glob', 'LS', 'NotebookRead'}
# programs that only print: a command made of these (and cd) changes nothing in the workspace
READ_PROGRAMS = {'cat', 'head', 'tail', 'wc', 'ls', 'find', 'nl', 'rg', 'grep', 'egrep', 'fgrep', 'tree', 'less',
                 'more', 'bat', 'file', 'stat', 'jq', 'cut', 'sort', 'uniq', 'column', 'awk', 'du', 'pwd', 'echo',
                 'basename', 'dirname', 'realpath', 'readlink', 'which', 'type', 'diff', 'cd', 'true'}
READ_GIT = {'grep', 'log', 'show', 'diff', 'status', 'blame', 'ls-files', 'rev-parse', 'branch', 'cat-file'}
_QUIET = re.compile(r'\d?>\s*/dev/null|\d?>&\d')
SEARCH_PROGRAMS = {'rg', 'grep', 'egrep', 'fgrep', 'find', 'ls', 'tree'}
SEARCH_GIT = {'grep', 'log', 'ls-files', 'blame'}
# a shell command that writes files: in-place edits, redirection into a file, tee, an interpreter writing
_WRITES = re.compile(r'\bsed\s+(-[a-zA-Z]*\s+)*-i|\bperl\s+-[a-zA-Z]*i|(?<![<>&\d])>{1,2}\s*[\w./~"\'$]|\btee\b|'
                     r'\.write(_text|_bytes)?\(|\bopen\([^)]*[\'"][wa]\+?[\'"]|\bwriteFileSync\b|\bcp\b|\bmv\b')
# what a request did, for ``spend``: the order the views list them in
KINDS = ('search', 'read', 'edit', 'run', 'agent', 'web', 'mixed', 'other')


def read_only(name, inp):
    """True when a tool call only reads: Read, Grep, Glob, or a shell command whose every part is a printing program
    (``sed`` only with ``-n``, ``git`` only with a reading subcommand, ``awk`` without redirection). Anything that
    redirects into a file, edits in place or runs an interpreter counts as work."""
    if name in READ_TOOLS:
        return True
    if name != 'Bash':
        return False
    cmd = _QUIET.sub('', str((inp or {}).get('command') or ''))
    if not cmd.strip() or '$(' in cmd or '`' in cmd:
        return False
    parts = _commands(cmd.replace('\n', ' ; '))
    if parts is None:
        return False
    for words in parts:
        while words and re.match(r'^[A-Za-z_][A-Za-z0-9_]*=', words[0]):      # FOO=bar cmd
            words = words[1:]
        if not words:
            continue
        prog = words[0].rsplit('/', 1)[-1]
        if prog == 'sed':
            if '-n' not in words or any(w.startswith('-i') or w == '--in-place' for w in words):
                return False
        elif prog == 'git':
            sub = next((w for w in words[1:] if not w.startswith('-')), '')
            if sub not in READ_GIT:
                return False
        elif prog == 'find' and any(w in ('-delete', '-exec', '-execdir', '-ok', '-fprint') for w in words):
            return False
        elif prog not in READ_PROGRAMS:
            return False
    return True


def _commands(cmd):
    """The simple commands of a shell line, split at ``|``, ``&&``, ``||`` and ``;`` outside quotes; None when the line
    redirects output into a file, opens a subshell or cannot be parsed."""
    lex = shlex.shlex(cmd, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    out, cur = [], []
    try:
        for tok in lex:
            if tok and set(tok) <= set('|&;'):
                out.append(cur)
                cur = []
            elif tok and set(tok) <= set('<>()'):
                if '>' in tok or '(' in tok or ')' in tok:
                    return None
                cur.append(tok)
            else:
                cur.append(tok)
    except ValueError:
        return None
    out.append(cur)
    return out


def call_kind(name, inp):
    """What one tool call did: search (Grep, Glob, a shell search such as rg, grep, git grep, find, ls), read (Read, or
    a shell command that only prints: sed -n, cat, head…), edit (Edit, Write, or a shell command that writes files),
    run (any other command: builds, tests, containers), agent (a subagent), web, other."""
    if name in ('Grep', 'Glob', 'LS'):
        return 'search'
    if name in ('Read', 'NotebookRead'):
        return 'read'
    if name in ('Edit', 'Write', 'MultiEdit', 'NotebookEdit'):
        return 'edit'
    if name in ('Agent', 'Task'):
        return 'agent'
    if name in ('WebFetch', 'WebSearch'):
        return 'web'
    if name != 'Bash':
        return 'other'
    cmd = str((inp or {}).get('command') or '')
    if read_only(name, inp):
        for words in _commands(_QUIET.sub('', cmd).replace('\n', ' ; ')) or []:
            while words and (re.match(r'^[A-Za-z_][A-Za-z0-9_]*=', words[0]) or words[0] == 'cd'):
                words = words[2:] if words[0] == 'cd' else words[1:]
            prog = words[0].rsplit('/', 1)[-1] if words else ''
            if prog in SEARCH_PROGRAMS or (prog == 'git' and next((w for w in words[1:] if not w.startswith('-')), '')
                                           in SEARCH_GIT):
                return 'search'
        return 'read'
    return 'edit' if _WRITES.search(_QUIET.sub('', cmd)) else 'run'


def _context(usage):
    """The context one request sent: its fresh input plus what it read from and wrote to the cache."""
    u = usage or {}
    try:
        return int(u.get('input_tokens') or 0) + int(u.get('cache_read_input_tokens') or 0) + \
            int(u.get('cache_creation_input_tokens') or 0)
    except (TypeError, ValueError):
        return 0


def count_trip(trips, message_id, name, inp, limit=5000, usage=None):
    """Note one tool call of the current turn under the request (message) that made it; ``usage`` is that request's
    token counts from the stream (a subagent's requests never come here: their stream is not the role's)."""
    if message_id is None:
        message_id = 'n%d' % len(trips)        # no id: every call is its own request
    if message_id not in trips and len(trips) >= limit:
        return
    rec = trips.setdefault(message_id, [0, True, 0, None])
    rec[0] += 1
    rec[1] = rec[1] and read_only(name, inp)
    rec[2] = max(rec[2], _context(usage))
    kind = call_kind(name, inp)
    rec[3] = kind if rec[3] in (None, kind) else 'mixed'


def trip_stats(trips):
    """{'trips': requests with tool calls, 'tools': tool calls, 'read': requests that only read,
    'parallel': requests with more than one tool call, 'context': the context those requests resent (tokens),
    'spend': {kind: [requests, context]}} — or None for a turn without tool calls."""
    if not trips:
        return None
    recs = list(trips.values())
    spend = {}
    for r in recs:
        if len(r) > 3 and r[3]:
            row = spend.setdefault(r[3], [0, 0])
            row[0] += 1
            row[1] += r[2]
    return {'trips': len(recs), 'tools': sum(r[0] for r in recs), 'read': sum(1 for r in recs if r[1]),
            'parallel': sum(1 for r in recs if r[0] > 1), 'context': sum(r[2] for r in recs if len(r) > 2),
            'spend': spend}


def weighted(u):
    """Tokens weighted by their price ratio (input 1, output 5, cache read 0.1, cache write 1.25): a proxy for the share
    of the usage window a role took (the office's Finance desk uses the same weights)."""
    u = u or {}
    return (u.get('in') or 0) + 5 * (u.get('out') or 0) + 0.1 * (u.get('cache_read') or 0) + 1.25 * (u.get('cache_write') or 0)


def kilo(n):
    """12345 -> '12k', 1234567 -> '1.2M'."""
    n = n or 0
    if n >= 1e6:
        return '%.1fM' % (n / 1e6)
    if n >= 1e3:
        return '%dk' % round(n / 1e3)
    return str(int(n))


def top_spend(spend, total=None):
    """The kind that took the largest share of the resent context: (kind, percent) or None."""
    total = total if total is not None else sum(v[1] for v in (spend or {}).values())
    if not spend or total <= 0:
        return None
    kind, row = max(spend.items(), key=lambda kv: kv[1][1])
    return kind, round(100 * row[1] / total)
