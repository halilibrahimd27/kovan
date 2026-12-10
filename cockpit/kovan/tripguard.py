"""A PostToolUse hook for crew roles: when a role has spent its last few requests on one read each, it is reminded
inside the turn, where it can act on it, that every request sends its whole context again, with the size of that
context. Several reads in one message cost one request (see economy.py).

Claude Code runs it as ``python3 tripguard.py`` with the tool call as JSON on stdin. The hook reads the tail of the
session's transcript: assistant messages (one line per content block, grouped by message id), the subagent lines
left out. The message that made the current call is not counted, because its other parallel calls may not be
written yet. A reminder is due when the current call only reads and the RUN requests before it each made one
read-only call; after one, the next waits QUIET requests (the reminder itself is in the transcript, so the hook keeps
no state). It fails open: on any error it prints nothing."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from economy import read_only  # noqa: E402

RUN = 4                 # earlier requests in a row that each made one read-only call
QUIET = 20              # requests between two reminders
TAIL = 600000           # bytes of the transcript looked at
MARK = 'kovan: batch your reads'


def requests(lines):
    """The tool-calling requests of the main session in order, as [(message id, [(tool, input)], usage)], and how
    many of them came before the latest reminder (None when there is none)."""
    order, calls, usage, marked = [], {}, {}, None
    for line in lines:
        if '"assistant"' not in line and 'hook_additional_context' not in line:
            continue                      # most lines are tool results: skip them unparsed
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get('isSidechain'):
            continue
        if d.get('type') == 'attachment':
            a = d.get('attachment') or {}
            if a.get('type') == 'hook_additional_context' and MARK in json.dumps(a.get('content'), ensure_ascii=False):
                marked = len(order)
            continue
        if d.get('type') != 'assistant':
            continue
        m = d.get('message') or {}
        blocks = [b for b in m.get('content') or [] if isinstance(b, dict) and b.get('type') == 'tool_use']
        mid = m.get('id')
        if not mid or not blocks:
            continue
        if mid not in calls:
            order.append(mid)
            calls[mid] = []
        calls[mid].extend((b.get('name'), b.get('input') or {}) for b in blocks)
        if m.get('usage'):
            usage[mid] = m['usage']
    return [(mid, calls[mid], usage.get(mid)) for mid in order], marked


def context_tokens(u):
    u = u or {}
    return sum(int(u.get(k) or 0) for k in ('input_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens'))


def decide(event, lines):
    """The hook's answer for one PostToolUse event, or None."""
    if not read_only(event.get('tool_name'), event.get('tool_input')):
        return None
    reqs, marked = requests(lines)
    done = reqs[:-1]                      # the request that made this call may still be writing its other calls
    run = 0
    for _, calls, _ in reversed(done):
        if len(calls) != 1 or not read_only(*calls[0]):
            break
        run += 1
    if run < RUN or (marked is not None and len(reqs) - marked <= QUIET):
        return None
    size = context_tokens(reqs[-1][2]) // 1000
    text = ('%s. Your last %d requests each made a single read, and every request sends your whole context again%s. '
            'Decide now which files, line ranges and searches you still need and ask for them together: several tool '
            'calls in one message, or one shell command with several parts.'
            % (MARK, run, ' (about %dk tokens now)' % size if size else ''))
    return {'hookSpecificOutput': {'hookEventName': 'PostToolUse', 'additionalContext': text}}


def tail(path, size=TAIL):
    with open(path, 'rb') as f:
        f.seek(0, os.SEEK_END)
        end = f.tell()
        f.seek(max(0, end - size))
        data = f.read().decode('utf-8', errors='replace')
    lines = data.splitlines()
    return lines[1:] if end > size else lines     # the first line of a cut tail is partial


def main():
    try:
        event = json.load(sys.stdin)
        answer = decide(event, tail(event['transcript_path']))
    except Exception:   # noqa: BLE001 - a broken reminder must never stop the role
        return
    if answer:
        sys.stdout.write(json.dumps(answer))


if __name__ == '__main__':
    main()
