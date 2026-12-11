"""Skills: instructions written for a kind of task, given to the crew roles that need them.

A skill is a folder with a ``SKILL.md`` (front matter ``name`` and ``description``, then the instructions), the format
Claude Code and the community skill collections use. kovan ships a few (``kovan/skills/``); your own and the ones you
install live in ``<config dir>/skills/`` and win over a bundled one of the same name.

kovan also picks skills by itself (skillpick.py): for every role, from the goal, the milestone and the project's files,
out of a short list it has read, installed into its own folder (``<state dir>/skills``).

A role does not get the skill bodies in its prompt. Its charter lists the skills assigned to it — name, one-line
description and the path of the SKILL.md — and the role reads one when its task needs it. That costs a line per skill
instead of the whole library on every request (Claude Code's own Skill tool lists every installed skill on every
request, about 7k tokens), and it works the same on every provider: a Codex role reads the file like a Claude Code
role does. Claude Code roles get the skill folders as extra readable directories (``--add-dir``).

A skill is instructions your roles follow. Read one before you add it, like any code you run.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import time

from . import server

BUNDLED = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'skills')
NAME_RE = re.compile(r'^[a-z0-9][a-z0-9-]{0,63}$')
MAX_SKILLS = 12                 # per role
ORIGIN = '.kovan-source.json'   # written into an installed skill's folder: repository, commit, licence, scan
CATALOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'skill_catalog.json')
# the skills a new crew gives its roles unless you choose others (role key -> skill names)
DEFAULTS = {'tester': ['test-design'], 'security': ['security-review'], 'docs': ['docs-writing']}


def user_dir():
    return os.path.join(server.CONFIG_DIR, 'skills')


def front_matter(text):
    """{'name': …, 'description': …} from a SKILL.md's front matter: ``key: value`` lines, a quoted value, or a YAML
    block (``description: >`` or ``|`` and indented lines below it), which many published skills use."""
    m = re.match(r'^\ufeff?---\s*\r?\n(.*?)\r?\n---\s*(\r?\n|$)', text, re.S)
    out = {}
    lines = m.group(1).splitlines() if m else []
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        k, sep, v = line.partition(':')
        key = k.strip()
        if not sep or line[:1].isspace() or key not in ('name', 'description'):
            continue
        v = v.strip()
        if v in ('', '>', '|', '>-', '|-', '>+', '|+'):
            block = []
            while i < len(lines) and (lines[i][:1].isspace() or not lines[i].strip()):
                block.append(lines[i].strip())
                i += 1
            v = ' '.join(x for x in block if x)
        elif v[:1] in ('"', "'") and not (len(v) > 1 and v.endswith(v[0])):
            while i < len(lines) and not v.endswith(v[0]):            # a quoted value over several lines
                v += ' ' + lines[i].strip()
                i += 1
        if len(v) > 1 and v[0] in ('"', "'") and v.endswith(v[0]):
            v = v[1:-1]
        out[key] = re.sub(r'\s+', ' ', v).strip()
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
    name = norm_name(meta.get('name') or os.path.basename(folder))
    if not NAME_RE.match(name):
        return None
    skill = {'name': name, 'description': server.clip(re.sub(r'\s+', ' ', meta.get('description') or ''), 300),
             'path': path, 'dir': folder, 'source': source}
    try:        # where an installed skill came from (install() writes it)
        with open(os.path.join(folder, ORIGIN), encoding='utf-8') as f:
            origin = json.load(f)
        skill['origin'] = {k: str(origin.get(k) or '')[:300] for k in ('repo', 'commit', 'path', 'license', 'url',
                                                                       'scan', 'installed')}
    except (OSError, ValueError, AttributeError):
        pass
    return skill


def norm_name(s):
    """A skill's name as kovan keys it: lower case, words joined by hyphens (``Code Review`` -> ``code-review``)."""
    return re.sub(r'[\s_]+', '-', str(s or '').strip().lower())


def library():
    """Every skill kovan can give a role: bundled ones, the plugins' own, then yours (yours win on a name clash). Sorted
    by name."""
    from . import plugins
    found = {}
    from .skillpick import auto_dir
    for root, source in [(BUNDLED, 'kovan'), (auto_dir(), 'kovan-auto')] + plugins.skill_roots() + [(user_dir(), 'yours')]:
        try:
            names = sorted(os.listdir(root))
        except OSError:
            continue
        for entry in names:
            folder = os.path.join(root, entry)
            if os.path.isdir(folder) and not entry.startswith('.') and not entry.endswith('.part'):
                skill = read_skill(folder, source)
                if skill:
                    found[skill['name']] = skill
    return [found[k] for k in sorted(found)]


def for_role(crew, role):
    """The skills of the library assigned to this role: yours (options.skills), the crew's plugins', then the ones kovan
    picked (skillpick.py, with ``auto_skills``); names not in the library are left out."""
    from . import plugins, skillpick
    names = list(((crew.get('options') or {}).get('skills') or {}).get(role) or [])
    names += [n for n in plugins.skill_names(crew, role) if n not in names]     # and the crew's plugins' skills
    names += [n for n in skillpick.picked(crew, role) if n not in names]
    if not names:
        return []
    have = {s['name']: s for s in library()}
    return [have[n] for n in names if n in have][:MAX_SKILLS]


def note(crew, role):
    """The charter's skills paragraph for a role ('' when it has none)."""
    skills = for_role(crew, role)
    if not skills:
        return ''
    from .skillpick import picked
    return ('\n\nSkills: instructions written for tasks like yours. Read one (its SKILL.md, and any file it points to) '
            'when your task needs it, not before; follow it where it fits this project:\n' +
            '\n'.join('- %s — %s (`%s`)' % (s['name'], _line(s), s['path']) for s in skills) +
            (UNATTENDED if picked(crew, role) else ''))


# Published skills are written for someone working next to a person: kovan's roles work alone and kovan owns the git
# history, so a role that got skills kovan picked is told which of their steps to leave out.
UNATTENDED = ('\nThese skills were written for work with a person at hand. Where one says to ask someone or wait for '
              'approval, to commit, branch, push, bisect or open a pull request, to start other agents, to install tools, '
              'to touch a live or shared environment, or to edit the agents\' instruction files (CLAUDE.md, AGENTS.md), '
              'skip that step: kovan does what is its to do, and what needs a decision goes in your reply. Your own '
              'instructions come first.')


def _line(skill):
    """A skill's description in the charter; a skill kovan picked is cut at a sentence, near skillpick.DESCRIPTION."""
    text = skill['description'] or 'no description'
    if skill.get('source') != 'kovan-auto':
        return text
    from .skillpick import DESCRIPTION
    if len(text) <= DESCRIPTION:
        return text
    cut = text[:DESCRIPTION]
    end = max(cut.rfind('. '), cut.rfind('; '))
    return cut[:end + 1] if end > DESCRIPTION // 2 else cut.rsplit(' ', 1)[0] + '…'


def dirs(crew, role):
    return sorted({s['dir'] for s in for_role(crew, role)})


def defaults(roles):
    """The skills a new crew gives these roles."""
    return {r: list(DEFAULTS[r]) for r in roles if r in DEFAULTS}


_catalog = None


def catalog():
    """The skill market's index (skill_catalog.json, built by scripts/build-skill-catalog.py): {'sources': […],
    'skills': [{'id': 'owner/repo/name', 'name', 'description', 'repo', 'path', 'license', 'department', 'scan', …}]}."""
    global _catalog
    if _catalog is None:
        try:
            with open(CATALOG, encoding='utf-8') as f:
                _catalog = json.load(f)
        except (OSError, ValueError):
            _catalog = {'sources': [], 'skills': []}
        commits = {x['repo']: x for x in _catalog.get('sources', [])}
        for e in _catalog.get('skills', []):
            src = commits.get(e['repo']) or {}
            e['commit'], e['stars'], e['collection'] = src.get('commit', ''), src.get('stars', 0), src.get('title', '')
            e['official'] = bool(src.get('official'))
    return _catalog


def find(ref):
    """A catalogue entry by id (``owner/repo/name``) or, when only one source has it, by name; None if neither."""
    ref = str(ref or '').strip()
    items = catalog()['skills']
    for e in items:
        if e['id'] == ref:
            return e
    named = [e for e in items if e['name'] == norm_name(ref)]
    return named[0] if len(named) == 1 else None


def search(query='', department='', limit=60, offset=0):
    """Catalogue entries matching every word of the query (name, description, collection), most-starred source first;
    each marked ``installed`` when your library has a skill of that name from that repository."""
    words = [w for w in re.split(r'\s+', str(query or '').lower()) if w]
    have = {s['name']: s for s in library()}
    out = []
    for e in catalog()['skills']:
        if department and e['department'] != department:
            continue
        hay = ' '.join((e['name'], e['description'], e['collection'], e['repo'])).lower()
        if all(w in hay for w in words):
            out.append(e)
    # searching: a word in the skill's name first (the skill is about it), then the technology's own publisher, then
    # stars. Browsing: the most-starred collections first.
    if words:
        out.sort(key=lambda e: (-sum(w in e['name'] for w in words), -e.get('official', False), -e['stars'], e['name']))
    else:
        out.sort(key=lambda e: (-e['stars'], e['name']))
    page = []
    for e in out[offset:offset + limit]:
        mine = have.get(e['name'])
        state = ''
        if mine:
            state = 'installed' if (mine.get('origin') or {}).get('repo') == e['repo'] else 'name_taken'
        page.append(dict(e, installed=state))
    return {'total': len(out), 'skills': page}


def crews_view(crews):
    """The crews a market skill can be given to: id, name, and each role's key, title and skills."""
    if not crews:
        return []
    from . import crew as crew_mod
    out = []
    for c in crews.list():
        if c.get('phase') == 'done' or c.get('mode') == 'ideas':
            continue
        given = (c.get('options') or {}).get('skills') or {}
        roles = [(k, crew_mod.TITLES.get(k, k)) for k in ('planner', 'developer', 'tester', 'reviewer')]
        roles += [(t['key'], t.get('title') or t['key']) for t in c.get('team') or [] if t.get('key')]
        out.append({'id': c['id'], 'name': c['name'], 'skills': {k: list(v or []) for k, v in given.items()},
                    'roles': [{'key': k, 'title': t, 'skills': list(given.get(k) or [])} for k, t in roles]})
    return out


def departments():
    """{department: number of catalogue skills}."""
    out = {}
    for e in catalog()['skills']:
        out[e['department']] = out.get(e['department'], 0) + 1
    return out


def _fetch(entry, tmp):
    """The entry's folder from its repository, at the catalogue's commit (shallow, only that folder)."""
    fetch_many([entry], tmp)
    folder = os.path.join(tmp, entry['path'])
    if not os.path.isfile(os.path.join(folder, 'SKILL.md')):
        raise server.KovanError('%s has no SKILL.md at %s' % (entry['id'], entry['commit'][:10]))
    return folder


def fetch_many(entries, tmp):
    """The folders of these entries (one repository, one commit) into ``tmp``: a shallow fetch of only those folders."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0')
    entry = entries[0]
    url = 'https://github.com/%s.git' % entry['repo']

    def git(*args, timeout=180):
        r = subprocess.run(['git', '-C', tmp] + list(args), capture_output=True, text=True, timeout=timeout, env=env)
        if r.returncode:
            raise server.KovanError('git %s failed: %s' % (args[0], server.clip((r.stderr or '').strip(), 300)))
    git('init', '--quiet')
    git('remote', 'add', 'origin', url)
    paths = sorted({e['path'].strip('/') for e in entries})
    if all(paths):              # a skill at the repository's root (a one-skill repository) takes the whole checkout
        git('sparse-checkout', 'set', '--no-cone', *['/%s/' % x for x in paths])
    git('fetch', '--quiet', '--depth', '1', '--filter=blob:none', 'origin', entry['commit'])
    git('checkout', '--quiet', 'FETCH_HEAD')


def install(source, force=False, report=None):
    """Copy skills into your library from the market (an id like ``owner/repo/name``, or a name only one source has),
    a folder or a git repository URL: every folder (at any depth) that holds a SKILL.md. Nothing is run from the
    source. Each skill is scanned first (skillscan.py): a high finding stops the install unless ``force``. Returns the
    names installed; ``report``, a dict, gets {name: findings}."""
    from . import skillscan
    tmp = None
    entry = find(source) if not re.match(r'^(https://|git@|/|~|\.)', str(source)) else None
    try:
        if entry:
            tmp = tempfile.mkdtemp(prefix='kovan-skill-')
            folders = [_fetch(entry, tmp)]
            origin = {'repo': entry['repo'], 'commit': entry['commit'], 'path': entry['path'],
                      'license': entry['license'], 'url': 'https://github.com/%s/tree/%s/%s' % (
                          entry['repo'], entry['commit'], entry['path'])}
        else:
            origin = {}
            if re.match(r'^(https://|git@)[\w.@:/~+-]+$', source):
                tmp = tempfile.mkdtemp(prefix='kovan-skill-')
                r = subprocess.run(['git', 'clone', '--depth', '1', '--quiet', '--', source, tmp], capture_output=True,
                                   text=True, timeout=120, env=dict(os.environ, GIT_TERMINAL_PROMPT='0'))
                if r.returncode:
                    raise server.KovanError('git clone failed: %s' % server.clip((r.stderr or '').strip(), 300))
                root = tmp
                c = subprocess.run(['git', '-C', tmp, 'rev-parse', 'HEAD'], capture_output=True, text=True)
                origin = {'repo': source, 'commit': c.stdout.strip()}
            else:
                root = os.path.abspath(os.path.expanduser(source))
                if not os.path.isdir(root):
                    if re.match(r'^[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+){0,2}$', str(source)):
                        named = [e['id'] for e in catalog()['skills'] if e['name'] == norm_name(source)]
                        if len(named) > 1:
                            raise server.KovanError('several sources publish %s: %s' % (source, ', '.join(named)))
                        raise server.KovanError('not in the skill market, a folder or a git URL: %s' % source)
                    raise server.KovanError('not a folder or a git URL: %s' % source)
                origin = {'repo': root}
            folders = []
            for path, subdirs, files in os.walk(root):
                subdirs[:] = [d for d in subdirs if not d.startswith('.')]
                if 'SKILL.md' in files:
                    folders.append(path)
                    subdirs[:] = []             # a skill's own subfolders are part of it
            if not folders:
                raise server.KovanError('no SKILL.md found in %s' % source)
        os.makedirs(user_dir(), exist_ok=True)
        found, blocked = [], []
        for folder in folders:
            skill = read_skill(folder, 'yours')
            if not skill:
                continue
            findings = skillscan.scan(folder)
            if report is not None:
                report[skill['name']] = findings
            if skillscan.verdict(findings) == 'high' and not force:
                blocked.append('%s (%s)' % (skill['name'], '; '.join(
                    '%s%s: %s' % (f['file'], ':%d' % f['line'] if f['line'] else '', f['note'])
                    for f in findings if f['level'] == 'high')[:400]))
                continue
            found.append((folder, skill, findings))
        if blocked and not found:
            raise server.KovanError('not installed, the scan found something to read first: %s — read the skill; '
                                    'install it anyway with --force' % ' | '.join(blocked), 409)
        done = []
        for folder, skill, findings in found:
            target = os.path.join(user_dir(), skill['name'])
            if os.path.exists(target):
                shutil.rmtree(target)
            # links are left out: a skill from elsewhere must not pull in files from outside its folder
            shutil.copytree(folder, target, ignore=lambda d, names: [n for n in names if n == '.git' or
                                                                     os.path.islink(os.path.join(d, n))])
            if origin.get('repo') and not entry:
                origin = dict(origin, path=os.path.relpath(folder, tmp or origin['repo']))
            with open(os.path.join(target, ORIGIN), 'w', encoding='utf-8') as f:
                json.dump(dict(origin, scan=skillscan.verdict(findings), installed=time.strftime('%Y-%m-%d')),
                          f, indent=1)
            done.append(skill['name'])
        if not done:
            raise server.KovanError('no skill with a valid name in %s' % source)
        return sorted(done)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def remove(name):
    """Take one of your installed skills out of your library (bundled and plugin skills stay)."""
    name = norm_name(name)
    target = os.path.join(user_dir(), name)
    if not NAME_RE.match(name) or not os.path.isdir(target) or os.path.islink(target):
        raise server.KovanError('no skill of yours named %s' % name, 404)
    shutil.rmtree(target)
    return name


def preview(ref):
    """A catalogue skill's SKILL.md text, read from GitHub at the catalogue's commit (plain text, not run)."""
    import urllib.request
    entry = find(ref)
    if not entry:
        raise server.KovanError('not in the skill market: %s' % ref, 404)
    url = 'https://raw.githubusercontent.com/%s/%s/%s/SKILL.md' % (entry['repo'], entry['commit'], entry['path'])
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'kovan'}), timeout=20) as r:
            text = r.read(120_000).decode('utf-8', errors='replace')
    except OSError as e:
        raise server.KovanError('could not read %s: %s' % (url, e), 502)
    return {'id': entry['id'], 'url': 'https://github.com/%s/blob/%s/%s/SKILL.md' % (
        entry['repo'], entry['commit'], entry['path']), 'text': text}
