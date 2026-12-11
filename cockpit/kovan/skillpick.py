"""Skills kovan picks by itself: for every role of a crew, the skills its work needs, from the goal, the milestone at
hand and the project's own files.

Nobody should have to know which of the market's thousands of skills a Django API or a React app wants. kovan keeps a
short list it has read (``skill_picks.json``): a few skills a role of every crew uses (test-driven development and
systematic debugging for the Developer, a review method for the Reviewer, threat modelling for the security role…)
and skills that come with a technology, given only when the project or the goal shows it (Django, React, Docker,
GitHub Actions, PostgreSQL…). A role gets at most AUTO_MAX of them; its charter lists each in one line and the role
reads one only when its task needs it.

kovan picks when a crew is created and again when a milestone starts, so a project that starts empty gets the skills
of the stack its first milestones bring. The picked skills install by themselves from the market, at the catalogue's
pinned commit, into kovan's own folder (``<state dir>/skills``; your library stays yours), and only when their scan is
clean or informational. A role that starts before an install finished simply does not list that skill yet.

Skills you give a role yourself (``options.skills``) come first. The option ``auto_skills`` turns this off; crews
created before it lack the option and keep only the skills they were given.
"""
import json
import os
import re
import shutil
import tempfile
import threading
import time

from . import server, skills

# kovan picks and installs only in a running server (server.main turns it on, not in the demo): tests and tools that
# load crews never reach the network nor your state folder by accident.
ENABLED = False
PICKS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'skill_picks.json')
AUTO_MAX = 6                # skills kovan gives one role (yours come on top, up to skills.MAX_SKILLS)
CORE_MAX = 3                # of which the ones every crew's role gets
AUTO_LEVELS = ('clean', 'info')     # scan verdicts that install without you
RETRY_AFTER = 6 * 3600      # a skill that failed to install is tried again after this long
DESCRIPTION = 160           # characters of a picked skill's description in the charter
SKIP_DIRS = {'node_modules', '.git', 'venv', '.venv', 'env', 'dist', 'build', 'target', 'vendor', '__pycache__',
             '.next', '.nuxt', '.idea', '.vscode', 'coverage', '.tox', '.mypy_cache', '.pytest_cache', 'Pods'}
MANIFESTS = ('package.json', 'requirements.txt', 'requirements-dev.txt', 'pyproject.toml', 'Pipfile', 'setup.py',
             'setup.cfg', 'pom.xml', 'build.gradle', 'build.gradle.kts', 'composer.json', 'Gemfile', 'go.mod',
             'Cargo.toml', 'pubspec.yaml', 'docker-compose.yml', 'docker-compose.yaml', 'compose.yml', 'compose.yaml')
CODE = {'py', 'js', 'jsx', 'ts', 'tsx', 'vue', 'svelte', 'java', 'kt', 'go', 'rs', 'c', 'cc', 'cpp', 'h', 'hpp', 'cs',
        'php', 'rb', 'swift', 'dart', 'scala', 'html', 'css', 'scss', 'sql', 'sh', 'tf'}
# A role a crew lacks hands its kind of skill to another: with no Frontend or Backend the Developer builds both, with no
# Tester the Developer writes the tests, with no security role the Reviewer looks at security. (Infrastructure skills
# wait for a DevOps role: a Developer whose project merely has a Dockerfile does not need them on every milestone.)
STAND_IN = {'frontend': 'developer', 'backend': 'developer', 'tester': 'developer', 'security': 'reviewer'}

_picks = None
_lock = threading.Lock()
_failed = {}                # catalogue id -> time it failed to install
_running = set()            # catalogue ids being installed


def auto_dir():
    return os.path.join(server.STATE_DIR, 'skills')


def table():
    """skill_picks.json: {'signals': {name: {'files', 'deps', 'words'}}, 'skills': [{'id', 'roles', 'when'}]}."""
    global _picks
    if _picks is None:
        try:
            with open(PICKS, encoding='utf-8') as f:
                _picks = json.load(f)
        except (OSError, ValueError):
            _picks = {'signals': {}, 'skills': []}
    return _picks


# ----------------------------------------------------------------------------------------------- what the project uses
def _files(directory, depth=12, limit=8000):
    """Relative paths of the project's files (not its dependencies, builds or caches), level by level, so a deep source
    tree (src/main/java/…) counts next to a wide one: at most ``depth`` folders deep and ``limit`` files."""
    out = []
    level = [('', directory)]
    for _ in range(depth + 1):
        nxt = []
        for rel, path in level:
            try:
                entries = sorted(os.scandir(path), key=lambda e: e.name)
            except OSError:
                continue
            for e in entries:
                try:
                    if e.is_symlink():
                        continue
                    if e.is_dir():
                        if e.name not in SKIP_DIRS and not (e.name.startswith('.') and e.name != '.github'):
                            nxt.append((rel + e.name + '/', e.path))
                    elif e.is_file():
                        out.append(rel + e.name)
                        if len(out) >= limit:
                            return out
                except OSError:
                    continue
        level = nxt
        if not level:
            break
    return out


def _read(path, size=200_000):
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return f.read(size)
    except OSError:
        return ''


def _word_re(words):
    """A goal's words: each matches at the start of a word, and ends there too unless it ends in ``*`` (a stem with
    Turkish suffixes: ``veritaban*`` finds veritabanına)."""
    if not words:
        return None
    parts = [w[:-1] if w.endswith('*') else w + r'(?![\w#+])' for w in words]
    return re.compile(r'(?<![\w.#+-])(?:%s)' % '|'.join(parts), re.I)


def dependencies(directory, files):
    """Lower-case names the project's manifests declare: the keys of package.json's and composer.json's dependency
    lists, and every name-like token of the other manifests (requirements, pom.xml, go.mod, compose files…)."""
    out = set()
    for f in files:
        base = f.rsplit('/', 1)[-1]
        if base not in MANIFESTS:
            continue
        text = _read(os.path.join(directory, f))
        if base in ('package.json', 'composer.json'):
            try:
                data = json.loads(text)
            except ValueError:
                continue
            for key in ('dependencies', 'devDependencies', 'peerDependencies', 'require', 'require-dev'):
                if isinstance(data, dict) and isinstance(data.get(key), dict):
                    out.update(str(k).lower() for k in data[key])
        else:
            out.update(t.lower() for t in re.findall(r'[A-Za-z0-9@][A-Za-z0-9@/_.-]*', text))
    return out


def _has_dep(want, deps):
    want = want.lower()
    if want.endswith('*'):
        return any(d.startswith(want[:-1]) for d in deps)
    return want in deps


def signals(text='', directory=None):
    """The technologies a goal's text and a project's files show: names from skill_picks.json's ``signals``."""
    return sorted(profile(text, directory)[0])


def profile(text='', directory=None):
    """(signals, weights): the technologies a goal's text and a project's files show, and how much of the project each
    one's language is — its share of the source files, far more when the text names it. A polyglot repository's
    skills go to its main language first, unless the goal or the milestone names another."""
    spec = table().get('signals') or {}
    files = _files(directory) if directory and os.path.isdir(directory) else []
    names = [f.rsplit('/', 1)[-1] for f in files]
    deps = dependencies(directory, files) if files else set()
    text = str(text or '')[:20000]
    text = text + '\n' + text.replace('I', 'ı').replace('İ', 'i')     # Turkish capitals, as suggest_template reads them
    found, said = set(), set()
    for name, s in spec.items():
        if any(_glob(g, files, names) for g in s.get('files') or []) or \
                any(_has_dep(d, deps) for d in s.get('deps') or []):
            found.add(name)
        rx = _word_re(s.get('words') or [])
        if rx and rx.search(text):
            found.add(name)
            said.add(name)
    for name, s in spec.items():        # a signal that follows from others (react -> web)
        if name not in found and any(x in found for x in s.get('implied_by') or []):
            found.add(name)
    if not any(n.rsplit('.', 1)[-1].lower() in CODE for n in names):
        found.add('new-project')        # no source code yet: the crew builds it from the start
    count = {}
    for lang, exts in (table().get('languages') or {}).items():
        count[lang] = sum(1 for n in names if n.rsplit('.', 1)[-1].lower() in exts)
    weights = {}
    for name in found:
        lang = (spec.get(name) or {}).get('lang')
        if lang:
            weights[name] = count.get(lang, 0) + (1_000_000 if name in said else 0)
    return found, weights


def _glob(pattern, files, names):
    """``pattern`` is a file name (``Dockerfile``), a suffix (``*.tf``) or a path start (``.github/workflows/``)."""
    if pattern.endswith('/'):
        return any(f.startswith(pattern) or ('/' + pattern) in '/' + f for f in files)
    if pattern.startswith('*'):
        return any(n.endswith(pattern[1:]) for n in names)
    return pattern in names


# ------------------------------------------------------------------------------------------------------------ picking
def crew_roles(crew):
    """The role keys of a crew, in the order skills are given."""
    roles = ['planner', 'developer']
    if (crew.get('options') or {}).get('tester'):
        roles.append('tester')
    roles.append('reviewer')
    roles += [t['key'] for t in crew.get('team') or [] if t.get('key') and t['key'] not in roles]
    return roles


def _name(entry_id):
    if entry_id.startswith('kovan/'):
        return entry_id.split('/', 1)[1]
    e = skills.find(entry_id)
    return e['name'] if e else None


def pick(roles, found, weights=None):
    """{role: [catalogue ids]} for these roles and signals: first the role's own core skills (up to CORE_MAX), then,
    in the list's order, the ones the signals call for, up to AUTO_MAX. A role the crew lacks hands its skills to its
    stand-in: the ones its technology calls for, and its core ones only when the work does (``stand_in_when``).
    ``weights`` (from profile) puts the skills of the project's main language, or of the one the goal names, first; a
    skill tied to no language counts as the main one."""
    roles = list(roles)
    seats = {}
    for r in roles:
        seats.setdefault(r, set()).add(r)
    for missing, stand_in in STAND_IN.items():
        if missing not in roles and stand_in in roles:
            seats[stand_in].add(missing)
    found = set(found)
    weights = weights or {}
    top = max(weights.values(), default=0)

    def weight(e):
        langs = [weights[w] for w in e.get('when') or [] if w in weights]
        return max(langs) if langs else top
    out = {}
    for r in roles:
        own = seats.get(r, {r})
        core, more = [], []
        for e in sorted(table().get('skills') or [], key=lambda e: -weight(e)):        # stable: the list's order next
            fits = [x for x in e.get('roles') or [] if x in own]
            if not fits or not all(x in found for x in e.get('also') or []) or \
                    any(x in found for x in e.get('unless') or []):
                continue
            when = e.get('when') or []
            if when:
                if any(w in found for w in when):
                    more.append(e['id'])
            elif r in fits:
                core.append(e['id'])
            elif any(x in found for x in e.get('stand_in_when') or []):
                more.append(e['id'])
        chosen = core[:CORE_MAX] + [x for x in more if x not in core]
        if chosen:
            out[r] = chosen[:AUTO_MAX]
    return out


def preview(goal, directory, roles):
    """What kovan would pick for a new crew: {'signals': […], 'roles': {role: [names]}} (nothing is installed)."""
    if directory:
        directory = os.path.abspath(os.path.expanduser(str(directory)))
        if not directory.startswith(server.HOME + os.sep) or not os.path.isdir(directory):
            directory = None        # only a project folder under your home is read
    found, weights = profile(goal, directory)
    return {'signals': sorted(found),
            'roles': {r: [n for n in (_name(i) for i in v) if n] for r, v in pick(roles, found, weights).items()}}


def text_of(crew):
    """What the picks read besides the files: the goal and the milestone at hand."""
    parts = [crew.get('goal') or '', crew.get('theme') or '']
    plan = (crew.get('plan') or {}).get('milestones') or []
    i = crew.get('current') or 0
    if 0 <= i < len(plan):
        parts += [plan[i].get('title') or '', plan[i].get('goal') or '']
    return '\n'.join(parts)[:12000]


def refresh(crew, install=True):
    """Pick again for this crew (its goal, current milestone and folder); returns the new picks when they changed,
    else None. Starts installing the ones kovan's folder lacks."""
    if not ENABLED or not (crew.get('options') or {}).get('auto_skills'):
        return None
    found, weights = profile(text_of(crew), crew.get('dir'))
    found = sorted(found)
    ids = pick(crew_roles(crew), found, weights)
    names = {r: [n for n in (_name(i) for i in v) if n] for r, v in ids.items()}
    old = crew.get('skills_auto') or {}
    if install:
        ensure(sorted({i for v in ids.values() for i in v}))
    if old.get('roles') == names and old.get('signals') == found:
        return None
    crew['skills_auto'] = {'roles': names, 'ids': sorted({i for v in ids.values() for i in v}), 'signals': found,
                           'at': int(time.time())}
    return crew['skills_auto']


def picked(crew, role):
    """The skill names kovan picked for this role (empty when the crew does not let kovan pick)."""
    if not (crew.get('options') or {}).get('auto_skills'):
        return []
    return list(((crew.get('skills_auto') or {}).get('roles') or {}).get(role) or [])


# ---------------------------------------------------------------------------------------------------------- installing
def installed():
    """Names of the skills in kovan's own folder."""
    try:
        return sorted(n for n in os.listdir(auto_dir()) if os.path.isfile(os.path.join(auto_dir(), n, 'SKILL.md')))
    except OSError:
        return []


def missing(ids):
    have = set(installed())
    out = []
    for i in ids:
        if i.startswith('kovan/'):
            continue
        e = skills.find(i)
        if e and e['name'] not in have:
            out.append(e)
    return out


def ensure(ids, wait=False):
    """Install the catalogue skills of these ids that kovan's folder lacks, in the background (``wait``: here)."""
    if not ENABLED:
        return []
    now = time.time()
    with _lock:
        todo = [e for e in missing(ids) if e['id'] not in _running and now - _failed.get(e['id'], 0) > RETRY_AFTER]
        _running.update(e['id'] for e in todo)
    if not todo:
        return []
    if wait:
        return _install(todo)
    threading.Thread(target=_install, args=(todo,), daemon=True, name='skills-auto').start()
    return [e['name'] for e in todo]


def _install(entries):
    """Fetch each repository once (only the skills' folders, at the pinned commit), scan, copy. Returns the names."""
    from . import skillscan
    done = []
    by_repo = {}
    for e in entries:
        by_repo.setdefault((e['repo'], e['commit']), []).append(e)
    try:
        for group in by_repo.values():
            tmp = tempfile.mkdtemp(prefix='kovan-skills-')
            try:
                skills.fetch_many(group, tmp)
                for e in group:
                    folder = os.path.join(tmp, e['path'])
                    skill = skills.read_skill(folder, 'kovan-auto') if os.path.isfile(
                        os.path.join(folder, 'SKILL.md')) else None
                    findings = skillscan.scan(folder) if skill else []
                    verdict = skillscan.verdict(findings) if skill else 'missing'
                    if not skill or verdict not in AUTO_LEVELS:
                        _failed[e['id']] = time.time()
                        server.log('skills: %s not installed by itself (%s)' % (e['id'], verdict))
                        continue
                    os.makedirs(auto_dir(), exist_ok=True)
                    target = os.path.join(auto_dir(), skill['name'])
                    part = target + '.part'
                    shutil.rmtree(part, ignore_errors=True)
                    shutil.copytree(folder, part, ignore=lambda d, names: [
                        n for n in names if n == '.git' or os.path.islink(os.path.join(d, n))])
                    with open(os.path.join(part, skills.ORIGIN), 'w', encoding='utf-8') as f:
                        json.dump({'repo': e['repo'], 'commit': e['commit'], 'path': e['path'], 'license': e['license'],
                                   'url': 'https://github.com/%s/tree/%s/%s' % (e['repo'], e['commit'], e['path']),
                                   'scan': verdict, 'installed': time.strftime('%Y-%m-%d'), 'auto': True}, f, indent=1)
                    shutil.rmtree(target, ignore_errors=True)
                    os.rename(part, target)         # a role never reads a half-copied skill
                    done.append(skill['name'])
            except (server.KovanError, OSError) as err:
                for e in group:
                    _failed[e['id']] = time.time()
                server.log('skills: %s not installed: %s' % (group[0]['repo'], server.clip(str(err), 200)))
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
    finally:
        with _lock:
            _running.difference_update(e['id'] for e in entries)
    if done:
        server.log('skills: kovan installed %s' % ', '.join(done))
    return done
