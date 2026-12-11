"""A PreToolUse hook for a role that writes code and has the scout (crew option ``scout_first``): a long run of its own
searches goes to the scout instead.

Every request a role makes sends its whole context again, and a search's output then stays in that context for every
later request of the milestone. On Developer turns in a large service about half of the resent context went to
requests that each made a search, and the Developer asked the scout 4 times in 8,000 tool calls. The scout answers the
same questions on a cheaper model, in a context of its own, with a short digest. So once the role has made RUN
searches since it last changed something, ran a command or asked the scout, its next search is refused with a note
that says why and points it to the scout. Reading a file (Read, ``sed -n``, ``cat``) is never refused: the role reads
what it edits.

Claude Code runs it as ``python3 scoutguard.py`` with the tool call as JSON on stdin. A subagent's calls (the scout's
own searches) carry an ``agent_id`` and are never refused. The hook keeps no state: it counts in the session's
transcript (subagent lines left out). It fails open: on any error it prints nothing and the search goes ahead."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from economy import call_kind  # noqa: E402
from tripguard import context_tokens, tail  # noqa: E402

RUN = 4                             # searches that go ahead after a change, a command or a scout answer
MARK = 'kovan: ask the scout'
RESETS = ('edit', 'run', 'agent')   # what a role does between two stretches of searching


def requests(lines):
    """The main session's tool-calling requests in order: [(message id, [(tool, input, tool use id)], usage)]."""
    order, calls, usage = [], {}, {}
    for line in lines:
        if '"assistant"' not in line:
            continue                      # most lines are tool results: skip them unparsed
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get('type') != 'assistant' or d.get('isSidechain'):
            continue
        m = d.get('message') or {}
        blocks = [b for b in m.get('content') or [] if isinstance(b, dict) and b.get('type') == 'tool_use']
        mid = m.get('id')
        if not mid or not blocks:
            continue
        if mid not in calls:
            order.append(mid)
            calls[mid] = []
        calls[mid].extend((b.get('name'), b.get('input') or {}, b.get('id')) for b in blocks)
        if m.get('usage'):
            usage[mid] = m['usage']
    return [(mid, calls[mid], usage.get(mid)) for mid in order]


def searches(reqs):
    """Requests with a search since the role last edited, ran a command or asked the scout. Requests that only read
    neither count nor end the stretch."""
    n = 0
    for _, calls, _ in reversed(reqs):
        kinds = {call_kind(name, inp) for name, inp, _ in calls}
        if kinds.intersection(RESETS):
            break
        n += 'search' in kinds
    return n


def decide(event, lines):
    """The hook's answer for one PreToolUse event, or None to let the call through."""
    if event.get('agent_id') or event.get('agent_type'):
        return None                       # the scout's own search, or another subagent's
    if call_kind(event.get('tool_name'), event.get('tool_input')) != 'search':
        return None
    reqs = requests(lines)
    me = event.get('tool_use_id')
    for i, (_, calls, _) in enumerate(reqs):
        if me and any(c[2] == me for c in calls):
            reqs = reqs[:i]               # the request making this call (its other parallel calls get the same answer)
            break
    n = searches(reqs)
    if n < RUN:
        return None
    size = context_tokens(reqs[-1][2]) // 1000 if reqs else 0
    reason = ('%s. You have made %d searches since you last changed something, ran a command or asked the scout. Each '
              'one sends your whole context again%s, and its output stays in that context for the rest of the milestone. '
              'Put what you are still looking for to the scout in one question (Agent tool, subagent_type "scout", '
              'run_in_background false): it '
              'searches on a cheaper model in a context of its own and answers with a short digest and file:line '
              'references. Then read the exact ranges you need yourself: reading a file is never refused.'
              % (MARK, n, ' (about %dk tokens now)' % size if size else ''))
    return {'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                   'permissionDecisionReason': reason}}


def main():
    try:
        event = json.load(sys.stdin)
        answer = decide(event, tail(event['transcript_path']))
    except Exception:   # noqa: BLE001 - a broken guard must never stop the role
        return
    if answer:
        sys.stdout.write(json.dumps(answer))


if __name__ == '__main__':
    main()
