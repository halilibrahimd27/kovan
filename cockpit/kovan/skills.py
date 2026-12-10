"""Skills: instructions written for a kind of task, given to the crew roles that need them.

A skill is a folder with a ``SKILL.md`` (front matter ``name`` and ``description``, then the instructions), the format
Claude Code and the community skill collections use. kovan ships a few (``kovan/skills/``); your own and the ones you
install live in ``<config dir>/skills/`` and win over a bundled one of the same name.

A role does not get the skill bodies in its prompt. Its charter lists the skills assigned to it — name, one-line
description and the path of the SKILL.md — and the role reads one when its task needs it. That costs a line per skill
instead of the whole library on every request (Claude Code's own Skill tool lists every installed skill on every
request, about 7k tokens), and it works the same on every provider: a Codex role reads the file like a Claude Code
role does. Claude Code roles get the skill folders as extra readable directories (``--add-dir``).

A skill is instructions your roles follow. Read one before you add it, like any code you run.
"""
import os
import re
import shutil
import subprocess
import tempfile

from . import server

BUNDLED = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'skills')
NAME_RE = re.compile(r'^[a-z0-9][a-z0-9-]{0,63}$')
MAX_SKILLS = 12                 # per role
# the skills a new crew gives its roles unless you choose others (role key -> skill names)
DEFAULTS = {'tester': ['test-design'], 'security': ['security-review'], 'docs': ['docs-writing']}


def user_dir():
    return os.path.join(server.CONFIG_DIR, 'skills')


def front_matter(text):
    """{'name': …, 'description': …} from a SKILL.md's front matter (simple ``key: value`` lines)."""
    m = re.match(r'^---\s*\n(.*?)\n---\s*(\n|$)', text, re.S)
    out = {}
    for line in (m.group(1).splitlines() if m else []):
        k, sep, v = line.partition(':')
        if sep and k.strip() in ('name', 'description'):
            out[k.strip()] = v.strip().strip('"\'')
    return out


def read_skill(folder, source):
    path = os.path.join(folder, 'SKILL.md')
    if os.path.islink(path):
        return None
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            meta = front_matter(f.read(20000))
    except OSError:
        return None
    name = meta.get('name') or os.path.basename(folder)
    if not NAME_RE.match(name):
        return None
    return {'name': name, 'description': server.clip(re.sub(r'\s+', ' ', meta.get('description') or ''), 300),
            'path': path, 'dir': folder, 'source': source}


def library():
    """Every skill kovan can give a role: bundled ones, the plugins' own, then yours (yours win on a name clash). Sorted
    by name."""
    from . import plugins
    found = {}
    for root, source in [(BUNDLED, 'kovan')] + plugins.skill_roots() + [(user_dir(), 'yours')]:
        try:
            names = sorted(os.listdir(root))
        except OSError:
            continue
        for entry in names:
            folder = os.path.join(root, entry)
            if os.path.isdir(folder) and not entry.startswith('.'):
                skill = read_skill(folder, source)
                if skill:
                    found[skill['name']] = skill
    return [found[k] for k in sorted(found)]


def for_role(crew, role):
    """The skills of the library assigned to this role (options.skills; names not in the library are left out)."""
    from . import plugins
    names = list(((crew.get('options') or {}).get('skills') or {}).get(role) or [])
    names += [n for n in plugins.skill_names(crew, role) if n not in names]     # and the crew's plugins' skills
    if not names:
        return []
    have = {s['name']: s for s in library()}
    return [have[n] for n in names if n in have][:MAX_SKILLS]


def note(crew, role):
    """The charter's skills paragraph for a role ('' when it has none)."""
    skills = for_role(crew, role)
    if not skills:
        return ''
    return ('\n\nSkills: instructions written for tasks like yours. Read one (its SKILL.md, and any file it points to) '
            'when your task needs it, not before; follow it where it fits this project:\n' +
            '\n'.join('- %s — %s (`%s`)' % (s['name'], s['description'] or 'no description', s['path']) for s in skills))


def dirs(crew, role):
    return sorted({s['dir'] for s in for_role(crew, role)})


def defaults(roles):
    """The skills a new crew gives these roles."""
    return {r: list(DEFAULTS[r]) for r in roles if r in DEFAULTS}


def install(source):
    """Copy skills into your library from a folder or a git repository URL: every folder (at any depth) that holds a
    SKILL.md. Returns the names installed. Nothing is run from the source."""
    tmp = None
    try:
        if re.match(r'^(https://|git@)[\w.@:/~+-]+$', source):
            tmp = tempfile.mkdtemp(prefix='kovan-skill-')
            r = subprocess.run(['git', 'clone', '--depth', '1', '--quiet', '--', source, tmp], capture_output=True,
                               text=True, timeout=120, env=dict(os.environ, GIT_TERMINAL_PROMPT='0'))
            if r.returncode:
                raise server.KovanError('git clone failed: %s' % server.clip((r.stderr or '').strip(), 300))
            root = tmp
        else:
            root = os.path.abspath(os.path.expanduser(source))
            if not os.path.isdir(root):
                raise server.KovanError('not a folder or a git URL: %s' % source)
        folders = []
        for path, subdirs, files in os.walk(root):
            subdirs[:] = [d for d in subdirs if not d.startswith('.')]
            if 'SKILL.md' in files:
                folders.append(path)
                subdirs[:] = []             # a skill's own subfolders are part of it
        if not folders:
            raise server.KovanError('no SKILL.md found in %s' % source)
        os.makedirs(user_dir(), exist_ok=True)
        done = []
        for folder in folders:
            skill = read_skill(folder, 'yours')
            if not skill:
                continue
            target = os.path.join(user_dir(), skill['name'])
            if os.path.exists(target):
                shutil.rmtree(target)
            # links are left out: a skill from elsewhere must not pull in files from outside its folder
            shutil.copytree(folder, target, ignore=lambda d, names: [n for n in names if n == '.git' or
                                                                     os.path.islink(os.path.join(d, n))])
            done.append(skill['name'])
        if not done:
            raise server.KovanError('no skill with a valid name in %s' % source)
        return sorted(done)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
