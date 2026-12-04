"""The crew trace: an append-only record of what a crew did, one JSON object per line, for later study.

The boardroom keeps the last few hundred lines for people to read; the trace keeps everything, in a stable shape a
script can read: each role turn with its model, tokens and the decision it returned, each gate verdict with its
findings, the security scans, commits, usage readings, state changes, and every human or advisor intervention.
It lives next to the crew's state (``<state>/traces/<crew id>.jsonl``, mode 0600) and never leaves the machine.

Every line has ``v`` (the schema version), ``ts`` (milliseconds since the epoch), ``crew`` and ``kind``; the rest
depends on the kind (see the README's "Crew trace" section).
"""
import json
import os
import threading
import time

VERSION = 1
TEXT_LIMIT = 20000          # a line keeps at most this much of any one text field

_lock = threading.Lock()


def _clip(value):
    if isinstance(value, str):
        return value if len(value) <= TEXT_LIMIT else value[:TEXT_LIMIT] + '…[clipped]'
    if isinstance(value, dict):
        return {k: _clip(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clip(v) for v in value]
    return value


def path(state_dir, crew_id):
    return os.path.join(state_dir, 'traces', crew_id + '.jsonl')


def write(state_dir, crew_id, kind, **data):
    """Append one event. Never raises: a full disk must not stop a crew."""
    line = dict({'v': VERSION, 'ts': int(time.time() * 1000), 'crew': crew_id, 'kind': kind}, **_clip(data))
    try:
        text = json.dumps(line, ensure_ascii=False, default=str, separators=(',', ':')) + '\n'
        target = path(state_dir, crew_id)
        with _lock:
            os.makedirs(os.path.dirname(target), mode=0o700, exist_ok=True)
            fd = os.open(target, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                os.write(fd, text.encode('utf-8'))
            finally:
                os.close(fd)
    except (OSError, TypeError, ValueError):
        pass


def read(state_dir, crew_id):
    """All events of a crew, oldest first (lines that do not parse are skipped)."""
    out = []
    try:
        with open(path(state_dir, crew_id), encoding='utf-8') as f:
            for raw in f:
                try:
                    out.append(json.loads(raw))
                except ValueError:
                    continue
    except OSError:
        pass
    return out
