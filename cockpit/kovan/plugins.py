"""Environment plugins: what a crew needs to work with the tools around a project (Docker, GitHub, GitLab, Jenkins,
Sentry…), in one package.

A plugin is a folder with a ``plugin.json``, and optionally a ``skills/`` folder of skills (the SKILL.md format of
skills.py). kovan ships a few (``kovan/plugins/``); yours live in ``<config dir>/plugins/`` and win over a bundled one
of the same name. A plugin may give:

- ``allow`` / ``deny``: command patterns (match_pattern) the crew's roles may run without asking / that always ask you;
- ``skills``: role key -> skill names (its own or the library's) for the roles that use the tool;
- ``notes``: role key (or ``*``) -> a line for that role's charter (where the tool is, what not to do with it);
- ``egress``: domains a sandboxed crew may reach for the tool (copied when the crew is created);
- ``options``: first settings for a new crew (``push_command``, ``request_command``, ``scan_command``,
  ``idle_command``), only where you left them empty — you can change them later;
- ``detect``: files (or ``{"file": …, "contains": …}``) and ``remote``: a git remote host, by which kovan suggests the
  plugin for a folder; ``tools``: the programs it uses (the doctor checks them).

A crew lists its plugins in the option ``plugins``. Commands, skills and notes are read from the plugin when they are
used, so a plugin you edit applies from the next turn. Nothing in a plugin runs by itself: it only lets the roles run
the listed commands without asking you, and tells them where things are. Read a plugin before you add it.
"""
import json
import os
import re
import shutil

from . import server

BUNDLED = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'plugins')
NAME_RE = re.compile(r'^[a-z0-9][a-z0-9-]{0,39}$')
OPTION_KEYS = ('push_command', 'request_command', 'scan_command', 'idle_command')
MAX_PLUGINS = 8
LIST_LIMIT = 40             # patterns, domains per plugin


def user_dir():
    return os.path.join(server.CONFIG_DIR, 'plugins')


def _strings(value, limit=LIST_LIMIT, size=300):
    return [str(x).strip()[:size] for x in (value or []) if isinstance(x, str) and str(x).strip()][:limit] \
        if isinstance(value, list) else []


def _role_map(value, size=600):
    out = {}
    if isinstance(value, dict):
        for role, v in list(value.items())[:20]:
            role = str(role).strip()
            if role == '*' or re.match(r'^[a-z0-9_-]{1,40}$', role):
                out[role] = v
    return out


def read_plugin(folder, source):
    path = os.path.join(folder, 'plugin.json')
    if os.path.islink(path):
        return None
    try:
        with open(path, encoding='utf-8') as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    name = str(raw.get('name') or os.path.basename(folder))
    if not NAME_RE.match(name):
        return None
    detect = []
    for d in (raw.get('detect') or [])[:20] if isinstance(raw.get('detect'), list) else []:
        if isinstance(d, str) and d.strip():
            detect.append({'file': d.strip()[:200]})
        elif isinstance(d, dict) and isinstance(d.get('file'), str):
            detect.append({'file': d['file'][:200], 'contains': str(d.get('contains') or '')[:200]})
    options = {k: v for k, v in (raw.get('options') or {}).items() if k in OPTION_KEYS} \
        if isinstance(raw.get('options'), dict) else {}
    return {'name': name, 'source': source, 'dir': folder,
            'description': server.clip(re.sub(r'\s+', ' ', str(raw.get('description') or '')), 300),
            'allow': _strings(raw.get('allow')), 'deny': _strings(raw.get('deny')),
            'egress': _strings(raw.get('egress'), size=200),
            'skills': {r: _strings(v, 12, 64) for r, v in _role_map(raw.get('skills')).items()},
            'notes': {r: server.clip(re.sub(r'\s+', ' ', str(v)), 600) for r, v in _role_map(raw.get('notes')).items()
                      if isinstance(v, str) and v.strip()},
            'options': options, 'detect': detect, 'remote': str(raw.get('remote') or '')[:100],
            'tools': _strings(raw.get('tools'), 8, 40)}


def available():
    """Every plugin: bundled ones, then yours (yours win on a name clash). Sorted by name."""
    found = {}
    for root, source in ((BUNDLED, 'kovan'), (user_dir(), 'yours')):
        try:
            names = sorted(os.listdir(root))
        except OSError:
            continue
        for entry in names:
            folder = os.path.join(root, entry)
            if os.path.isdir(folder) and not entry.startswith('.'):
                p = read_plugin(folder, source)
                if p:
                    found[p['name']] = p
    return [found[k] for k in sorted(found)]


def by_name():
    return {p['name']: p for p in available()}


def of_crew(crew):
    """The crew's plugins that exist (names that do not are left out)."""
    names = ((crew.get('options') or {}).get('plugins') or [])
    if not names:
        return []
    have = by_name()
    return [have[n] for n in names if n in have][:MAX_PLUGINS]


def allow(crew):
    """The crew's allowed command patterns: its own, then its plugins'."""
    own = list((crew.get('options') or {}).get('allow') or [])
    return own + [p for x in of_crew(crew) for p in x['allow'] if p not in own]


def deny(crew):
    own = list((crew.get('options') or {}).get('deny') or [])
    return own + [p for x in of_crew(crew) for p in x['deny'] if p not in own]


def skill_names(crew, role):
    out = []
    for x in of_crew(crew):
        for n in x['skills'].get(role) or []:
            if n not in out:
                out.append(n)
    return out


def skill_roots():
    """(folder, source) of every plugin's own skills, for the skill library."""
    return [(os.path.join(p['dir'], 'skills'), 'plugin:' + p['name']) for p in available()
            if os.path.isdir(os.path.join(p['dir'], 'skills'))]


def note(crew, role):
    """The charter's lines from the crew's plugins for this role ('' without any)."""
    lines = []
    for x in of_crew(crew):
        text = x['notes'].get(role) or x['notes'].get('*')
        if text:
            lines.append('- %s: %s' % (x['name'], text))
    return ('\n\nThe project\'s environment (kovan plugins):\n' + '\n'.join(lines)) if lines else ''


def _remote_host(directory):
    try:
        with open(os.path.join(directory, '.git', 'config'), encoding='utf-8', errors='replace') as f:
            text = f.read(20000)
    except OSError:
        return ''
    m = re.search(r'\[remote "origin"\][^\[]*?url\s*=\s*(\S+)', text)
    if not m:
        return ''
    url = m.group(1)
    m = re.match(r'^(?:[a-z+]+://)?(?:[^@/]+@)?([^/:]+)', url)
    return m.group(1).lower() if m else ''


def detect(directory):
    """The plugins whose files (or git remote) kovan finds in a folder: the names to suggest."""
    out, host = [], _remote_host(directory) if directory else ''
    for p in available():
        hit = bool(p['remote']) and bool(host) and (host == p['remote'] or host.endswith('.' + p['remote']) or
                                                    p['remote'] in host)
        for d in p['detect']:
            if hit:
                break
            path = os.path.join(directory, d['file'])
            if not os.path.isfile(path) or os.path.islink(path):
                continue
            if not d.get('contains'):
                hit = True
            else:
                try:
                    with open(path, encoding='utf-8', errors='replace') as f:
                        hit = d['contains'] in f.read(200000)
                except OSError:
                    pass
        if hit:
            out.append(p['name'])
    return out


def apply(options):
    """A new crew's options with its plugins' first settings (only where empty) and sandbox domains."""
    have = by_name()
    for name in options.get('plugins') or []:
        p = have.get(name)
        if not p:
            continue
        for k, v in p['options'].items():
            if not options.get(k):
                options[k] = v
        if options.get('sandbox'):
            options['egress'] = list(options.get('egress') or []) + [d for d in p['egress']
                                                                     if d not in (options.get('egress') or [])]
    return options


def missing_tools(crew):
    """{plugin: [programs not on PATH]} for the doctor."""
    out = {}
    for x in of_crew(crew):
        gone = [t for t in x['tools'] if not shutil.which(t)]
        if gone:
            out[x['name']] = gone
    return out
