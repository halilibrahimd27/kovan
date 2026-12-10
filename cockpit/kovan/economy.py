"""Round trips: what a role's turn costs beyond the tokens it reads once.

Every tool call is one more request, and every request sends the role's whole context again (from the cache, but
still counted). A Developer turn with a 110k context and 180 tool calls reads about 20M tokens, most of them for
one-line probes: `sed -n` one range, look, `sed -n` the next. Several independent reads in one message — parallel
tool calls, or one shell command with several parts — cost one request.

A session counts its turn's requests that carried tool calls (``trips``: message id -> [tool calls, all read-only]);
``trip_stats`` turns that into what the crew trace and the crew usage keep. The measure needs no transcript: the
message ids come with the stream every session already reads.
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


def count_trip(trips, message_id, name, inp, limit=5000):
    """Note one tool call of the current turn under the request (message) that made it."""
    if message_id is None:
        message_id = 'n%d' % len(trips)        # no id: every call is its own request
    if message_id not in trips and len(trips) >= limit:
        return
    rec = trips.setdefault(message_id, [0, True])
    rec[0] += 1
    rec[1] = rec[1] and read_only(name, inp)


def trip_stats(trips):
    """{'trips': requests with tool calls, 'tools': tool calls, 'read': requests that only read,
    'parallel': requests with more than one tool call} — or None for a turn without tool calls."""
    if not trips:
        return None
    recs = list(trips.values())
    return {'trips': len(recs), 'tools': sum(r[0] for r in recs), 'read': sum(1 for r in recs if r[1]),
            'parallel': sum(1 for r in recs if r[0] > 1)}
