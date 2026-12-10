"""Providers: the coding-agent CLIs a crew role can run on, each plugged in the same way.

A role's model setting names its provider and model together: ``opus`` (or ``claude:opus``) runs on Claude Code,
``codex:gpt-5.5`` on OpenAI's Codex CLI. Claude Code roles are long-lived sessions in the holder (server.py). A Codex
role is a ``CodexSession``: every turn runs ``codex exec --json`` (the first one starts a thread, the next ones
``resume`` it), so the role keeps its context across turns like a Claude Code session does. It offers the attributes
and methods the crew engine uses on a session (``send``, ``status``, ``last_result``, ``last_usage``, ``turn_trips``,
``interrupt``, ``release``), and the crew finds it with ``owned`` before the holder's sessions.

What differs on Codex: no permission prompts (Codex's sandbox decides: read-only for roles that do not write code,
workspace-write for those that do, wider only with the Trusted policy), no Claude Code hooks (read guard, batching
reminder), no scout subagent, and no deny rules for secret files: a Codex role can read a .env file in the workspace.
Its usage counts toward your OpenAI plan, not Claude's limits.

Adding a provider means a session class with the same surface and an entry in PROVIDERS.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid

from . import economy, server

PROVIDERS = {
    'claude': {'title': 'Claude Code', 'binary': 'claude', 'login': 'claude'},
    'codex': {'title': 'Codex', 'binary': 'codex', 'login': 'codex login'},
}
PREFIX_RE = re.compile(r'^([a-z][a-z0-9-]{0,20}):(.*)$')
# kovan's effort names in Codex's order; a model that lacks one gets the nearest it has below (catalog())
CODEX_EFFORT = ('low', 'medium', 'high', 'xhigh', 'max')
CATALOG_TTL = 3600
# a Codex command comes wrapped in a login shell: bash -lc 'sed -n 1,20p a.py'
SHELL_WRAP = re.compile(r'''^(?:\S*/)?(?:ba|z)?sh\s+-l?c\s+(['"])(.*)\1\s*$''', re.S)
STATUS_TTL = 60

SESSIONS = {}
LOCK = threading.Lock()
_status = {'at': 0, 'value': None}
_catalog = {'at': 0, 'value': None}


def split_model(spec):
    """'codex:gpt-5.5' -> ('codex', 'gpt-5.5'); 'opus' or 'claude:opus' -> ('claude', 'opus'); '' -> ('claude', '')."""
    m = PREFIX_RE.match(str(spec or ''))
    if m and m.group(1) in PROVIDERS:
        return m.group(1), m.group(2)
    return 'claude', str(spec or '')


def provider_of(crew, role):
    return split_model(((crew.get('options') or {}).get('models') or {}).get(role))[0]


def label(spec):
    """How a model setting reads in the views: 'Codex · gpt-5.5', 'opus'."""
    provider, model = split_model(spec)
    if provider == 'claude':
        return model
    return PROVIDERS[provider]['title'] + (' · ' + model if model else '')


def find_codex():
    explicit = os.environ.get('KOVAN_CODEX')
    if explicit:
        return explicit if os.path.isfile(explicit) and os.access(explicit, os.X_OK) else None
    found = shutil.which('codex')
    if found:
        return found
    for path in ('/opt/homebrew/bin/codex', '/usr/local/bin/codex', os.path.expanduser('~/.local/bin/codex'),
                 os.path.expanduser('~/.npm-global/bin/codex')):
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def catalog(fresh=False):
    """Codex's own model list (``codex debug models``): the models it offers in its picker, best first, with the
    reasoning efforts each one takes. The refreshed list needs a login; the one shipped with the binary does not."""
    now = time.time()
    if not fresh and _catalog['value'] is not None and now - _catalog['at'] < CATALOG_TTL:
        return _catalog['value']
    codex, out = find_codex(), []
    for extra in ([], ['--bundled']) if codex else ():
        try:
            r = subprocess.run([codex, 'debug', 'models'] + extra, capture_output=True, text=True, timeout=20)
            models = json.loads(r.stdout).get('models') if r.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired, ValueError, AttributeError):
            models = None
        if models:
            for m in sorted((m for m in models if isinstance(m, dict) and m.get('visibility') == 'list' and m.get('slug')),
                            key=lambda m: m.get('priority') or 999):
                out.append({'id': str(m['slug'])[:80], 'title': str(m.get('display_name') or m['slug'])[:80],
                            'efforts': [x.get('effort') for x in m.get('supported_reasoning_levels') or []
                                        if isinstance(x, dict) and x.get('effort') in CODEX_EFFORT],
                            'context': m.get('context_window')})
            break
    _catalog.update(at=now, value=out)
    return out


def codex_effort(model, effort):
    """kovan's effort for a Codex model: as it is when the model takes it, else the nearest one below that it does."""
    if effort not in CODEX_EFFORT:
        return None
    known = next((m['efforts'] for m in catalog() if m['id'] == model), None) if model else None
    if not known:
        return effort if effort != 'max' else 'xhigh'
    for e in reversed(CODEX_EFFORT[:CODEX_EFFORT.index(effort) + 1]):
        if e in known:
            return e
    return None


def status(fresh=False):
    """What the settings page and the doctor show: is each provider's CLI there, and is Codex logged in."""
    now = time.time()
    if not fresh and _status['value'] and now - _status['at'] < STATUS_TTL:
        return _status['value']
    out = {'claude': {'title': 'Claude Code', 'installed': bool(server.find_claude()), 'logged_in': None}}
    codex = find_codex()
    entry = {'title': 'Codex', 'installed': bool(codex), 'logged_in': None, 'version': None, 'login': 'codex login'}
    if codex:
        for args, key in ((['--version'], 'version'), (['login', 'status'], 'logged_in')):
            try:
                r = subprocess.run([codex] + args, capture_output=True, text=True, timeout=15)
                text = ((r.stdout or '') + (r.stderr or '')).strip()
            except (OSError, subprocess.TimeoutExpired):
                continue
            if key == 'version':
                entry['version'] = server.clip(text.splitlines()[0] if text else '', 60) or None
            else:
                entry['logged_in'] = r.returncode == 0 and not re.search(r'not logged in', text, re.I)
    entry['models'] = catalog(fresh)
    out['codex'] = entry
    _status.update(at=now, value=out)
    return out


def sid_provider(sid):
    """Which CLI a role's session id belongs to: Codex roles get a ``codex-`` id, Claude Code keeps its own."""
    return 'codex' if (sid or '').startswith('codex-') else 'claude'


def owned(sid):
    s = SESSIONS.get(sid)
    return s if s and s.status != 'closed' else None


def views(roles):
    """The live state of a crew's Codex roles for the views (their sessions are not in the holder's session list)."""
    out = {}
    for sid in roles.values():
        if sid_provider(sid) == 'codex':
            s = owned(sid)
            out[sid] = {'provider': 'codex', 'status': ('working' if s.status == 'working' else 'idle') if s else 'closed',
                        'model': s.launch_model if s else 'codex'}
    return out


def _threads_path():
    return os.path.join(server.STATE_DIR, 'codex-threads.json')


def _threads():
    try:
        with open(_threads_path(), encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _remember(sid, thread):
    """A Codex role's thread id outlives kovan: after a restart the role resumes the same thread."""
    with LOCK:
        data = _threads()
        data[sid] = {'thread': thread, 'at': int(time.time())}
        if len(data) > 500:
            data = dict(sorted(data.items(), key=lambda kv: kv[1].get('at', 0))[-500:])
        os.makedirs(server.STATE_DIR, exist_ok=True)
        tmp = _threads_path() + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, _threads_path())


def start_codex(sid=None, name=None, directory=None, model=None, effort=None, sandbox='workspace-write'):
    """A Codex role session: a new one, or the one ``sid`` names (its thread resumes)."""
    with LOCK:
        if sid and owned(sid):
            return owned(sid)
    if not find_codex():
        raise server.KovanError('the Codex CLI is not installed (brew install --cask codex, then codex login)')
    if status().get('codex', {}).get('logged_in') is False and not status(fresh=True)['codex']['logged_in']:
        raise server.KovanError('Codex is not logged in: run `codex login` in a terminal, then retry')
    thread = (_threads().get(sid) or {}).get('thread') if sid else None
    s = CodexSession(sid or 'codex-' + uuid.uuid4().hex, name, directory, model, effort, sandbox, thread)
    with LOCK:
        SESSIONS[s.sid] = s
    return s


def unwrap(command):
    m = SHELL_WRAP.match(command or '')
    return m.group(2) if m else (command or '')


class CodexSession:
    """One crew role on the Codex CLI (see the module docstring)."""
    provider = 'codex'

    def __init__(self, sid, name, directory, model, effort, sandbox, thread=None):
        self.sid, self.name, self.directory = sid, name, directory
        self.codex_model = model or None
        self.model = self.launch_model = 'codex:' + model if model else 'codex'
        self.launch_effort = effort or None
        self.sandbox = sandbox
        self.thread = thread
        self.status = 'ready'
        self.permissions = {}
        self.last_result, self.last_result_at = '', None
        self.last_usage = self.last_meta = None
        self.turn_tools, self.turn_trips = [], {}
        self.proc = self.pid = None
        self._message, self._errors, self._usage = '', [], None

    def command(self):
        args = [find_codex() or 'codex', 'exec', '--json', '--skip-git-repo-check', '-C', self.directory,
                '-s', self.sandbox]
        if self.codex_model:
            args += ['-m', self.codex_model]
        effort = codex_effort(self.codex_model, self.launch_effort)
        if effort:
            args += ['-c', 'model_reasoning_effort=%s' % effort]
        if self.thread:
            args += ['resume', self.thread]
        return args + ['-']

    def send(self, text, images):
        if self.status == 'working':
            raise server.KovanError('this Codex role is still working', 409)
        self.turn_tools, self.turn_trips = [], {}
        self._message, self._errors, self._usage = '', [], None
        self.status = 'working'
        threading.Thread(target=self._run, args=(text, time.time()), daemon=True,
                         name='codex-' + self.sid[-6:]).start()

    def _run(self, text, started):
        code = None
        try:
            with tempfile.TemporaryFile(mode='w+') as err:
                proc = subprocess.Popen(self.command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err,
                                        text=True, cwd=self.directory, env=dict(os.environ, NO_COLOR='1'))
                self.proc, self.pid = proc, proc.pid
                try:
                    proc.stdin.write(text)
                    proc.stdin.close()
                except OSError:
                    pass
                for line in proc.stdout:
                    try:
                        self.handle(json.loads(line))
                    except ValueError:
                        continue
                proc.stdout.close()
                code = proc.wait()
                err.seek(0)
                tail = err.read()[-1500:].strip()
            if code and not self._message and tail:
                self._errors.append(tail)
        except OSError as e:
            self._errors.append('could not run codex: %s' % e)
        finally:
            u = self._usage or {}
            cached = int(u.get('cached_input_tokens') or 0)
            self.last_usage = {'in': max(0, int(u.get('input_tokens') or 0) - cached), 'cache_read': cached,
                               'cache_write': int(u.get('cache_write_input_tokens') or 0),
                               'out': int(u.get('output_tokens') or 0), 'ms': int((time.time() - started) * 1000)}
            self.last_meta = {'provider': 'codex', 'model': self.model, 'thread': self.thread, 'exit': code,
                              'reasoning': int(u.get('reasoning_output_tokens') or 0)}
            self.last_result = self._message or ('Codex failed: ' + '; '.join(self._errors)[-1500:] if self._errors
                                                 else 'Codex returned no message.')
            self.proc = self.pid = None
            self.last_result_at = time.time()
            if self.status != 'closed':
                self.status = 'ready'
            if server.BUS:
                server.BUS.publish({'type': 'changed', 'sessions': []})

    def handle(self, ev):
        """One event of ``codex exec --json``."""
        kind = ev.get('type')
        if kind == 'thread.started' and ev.get('thread_id'):
            if ev['thread_id'] != self.thread:
                self.thread = ev['thread_id']
                try:
                    _remember(self.sid, self.thread)
                except OSError:
                    pass
        elif kind == 'item.completed':
            item = ev.get('item') or {}
            t = item.get('type')
            if t == 'agent_message':
                self._message = str(item.get('text') or '')
            elif t == 'command_execution':
                cmd = unwrap(str(item.get('command') or ''))
                economy.count_trip(self.turn_trips, None, 'Bash', {'command': cmd})
                if len(self.turn_tools) < 400:
                    self.turn_tools.append({'name': 'Bash', 'input': {'command': cmd[:2000]}})
            elif t == 'file_change':
                paths = [str(c.get('path') or '') for c in item.get('changes') or [] if isinstance(c, dict)]
                economy.count_trip(self.turn_trips, None, 'Edit', {'file_path': paths[0] if paths else ''})
                for p in paths[:20]:
                    if len(self.turn_tools) < 400:
                        self.turn_tools.append({'name': 'Edit', 'input': {'file_path': p}})
            elif t == 'web_search':
                economy.count_trip(self.turn_trips, None, 'WebSearch', {})
            elif t == 'mcp_tool_call':
                economy.count_trip(self.turn_trips, None, 'mcp', {})
            elif t == 'error' and item.get('message'):
                self._errors.append(str(item['message']))
        elif kind == 'turn.completed':
            self._usage = ev.get('usage') or {}
        elif kind in ('turn.failed', 'error'):
            msg = (ev.get('error') or {}).get('message') if kind == 'turn.failed' else ev.get('message')
            if msg:
                self._errors.append(str(msg))

    def interrupt(self):
        proc = self.proc
        if proc and proc.poll() is None:
            proc.terminate()

    def answer_permission(self, *args, **kwargs):
        """Codex asks nothing in exec mode: its sandbox decides."""

    def release(self):
        self.interrupt()
        self.status = 'closed'
        with LOCK:
            SESSIONS.pop(self.sid, None)
