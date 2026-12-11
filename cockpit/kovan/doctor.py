"""``kovan --doctor`` and the preflight checks crews run.

The doctor looks, read-only, at what kovan and its crews need: the claude binary, the state folder, the holder
socket, the PATH, and for every crew its workspace, its branch and the programs its own commands start (check, push,
request, scan, idle and CI status commands). Nothing is started, changed or sent; the server does not need to run.

Preflight is the same command check, done by a crew when it starts, after kovan starts and whenever it resumes from a
pause (see ``Crews.preflight``). It resolves programs on the PATH kovan's subprocesses get and never runs a command:
a push command has side effects.
"""
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys

from . import __version__, server

COMMANDS = (('check', 'check command'), ('push_command', 'push command'), ('request_command', 'request command'),
            ('scan_command', 'scan command'), ('idle_command', 'idle command'), ('ci_command', 'CI status command'))
# Shell words that start no program of their own.
BUILTINS = {'cd', 'echo', 'printf', 'test', '[', '[[', 'true', 'false', ':', 'export', 'set', 'unset', 'exit', 'return',
            'source', '.', 'eval', 'read', 'pwd', 'shift', 'trap', 'wait', 'umask', 'type', 'alias', 'local', 'let',
            'pushd', 'popd', 'ulimit', 'hash', 'getopts', 'declare', 'readonly', 'break', 'continue', 'jobs', 'kill'}
KEYWORDS = {'if', 'then', 'else', 'elif', 'fi', 'do', 'done', 'while', 'until', '!', '{', '}', 'time'}
SKIP_TO_SEPARATOR = {'for', 'case', 'select', 'function'}
WRAPPERS = {'env', 'exec', 'command', 'builtin', 'nohup', 'nice', 'stdbuf', 'timeout'}
SHELLS = {'sh', 'bash', 'zsh', 'dash', 'ksh'}
SEPARATORS = {'&&', '||', ';', '|', '&', '(', ')', ';;', '|&', ';&'}
REDIRECTS = re.compile(r'^\d*(?:>>?|<<?<?|>&|<&|&>>?|>\|)$')
ASSIGNMENT = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*=')
DYNAMIC = re.compile(r'[$`*?\[]')
TIMEOUT_ARG = re.compile(r'^\d+(?:\.\d+)?[smhd]?$')


# ============================================================================ which programs does a command start
def programs(command, depth=0):
    """The programs a shell command line starts, in order: the first word of each simple command, past VAR=value
    assignments, redirections and wrappers such as env or nohup; ``sh -c '…'`` is looked into. A word that depends on
    the shell ($VAR, $(…), globs) is returned as it is and marked dynamic by ``resolve``. Raises ValueError when the
    line cannot be parsed (an unbalanced quote)."""
    lex = shlex.shlex(command, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ''
    tokens = list(lex)
    out, start, i = [], True, 0
    wrapped = None                  # the wrapper just seen: its options and arguments come before the program
    while i < len(tokens):
        t = tokens[i]
        i += 1
        if t in SEPARATORS:
            start, wrapped = True, None
            continue
        if not start:
            continue
        if REDIRECTS.match(t):
            i += 1                  # its target is a file, not a program
            continue
        if ASSIGNMENT.match(t) or t in KEYWORDS:
            continue
        if t in SKIP_TO_SEPARATOR:
            start = False
            continue
        if wrapped and t.startswith('-'):
            if (wrapped in ('nice', 'timeout', 'stdbuf') and t in ('-n', '-s', '-k', '-i', '-o', '-e') or
                    wrapped == 'env' and t in ('-u', '-C')) and i < len(tokens):
                i += 1              # an option with a separate value
            continue
        if wrapped == 'timeout' and TIMEOUT_ARG.match(t):
            wrapped = 'timeout-done'
            continue
        name = os.path.basename(t)
        if name in WRAPPERS and not DYNAMIC.search(t):
            wrapped = name
            continue
        out.append(t)
        if name in SHELLS and depth < 2:          # sh -c '…': the programs of the inner line too
            j = i
            while j < len(tokens) and tokens[j] not in SEPARATORS:
                if tokens[j] == '-c' and j + 1 < len(tokens):
                    out.extend(programs(tokens[j + 1], depth + 1))
                    break
                j += 1
        start, wrapped = False, None
    seen = []
    for p in out:
        if p not in seen:
            seen.append(p)
    return seen


def interpreter_problem(path, word, search):
    """A script whose #! line names an interpreter that cannot be found (``#!/usr/bin/env node`` without node on the
    PATH fails just like a missing program). None when it is fine or not a script."""
    try:
        with open(path, 'rb') as f:
            head = f.read(256)
    except OSError:
        return None
    if not head.startswith(b'#!'):
        return None
    parts = head[2:].split(b'\n', 1)[0].decode('utf-8', 'replace').split()
    if not parts:
        return None
    if os.path.basename(parts[0]) == 'env':
        args = [a for a in parts[1:] if not a.startswith('-') and not ASSIGNMENT.match(a)]
        if not args or shutil.which(args[0], path=search):
            return None
        return 'the interpreter `%s` of `%s` is not on kovan’s PATH' % (args[0], word)
    if os.access(parts[0], os.X_OK):
        return None
    return 'the interpreter `%s` of `%s` does not exist' % (parts[0], word)


def resolve(word, directory, search):
    """(where, problem) for one program: where it is ('' for a shell builtin, None when it depends on the shell and
    cannot be checked without running it), or why it cannot run."""
    if word in BUILTINS or word in KEYWORDS:
        return '', None
    if DYNAMIC.search(word):
        return None, None
    if '/' in word:
        path = os.path.expanduser(word)
        if not os.path.isabs(path):
            path = os.path.join(directory or '', path)
        if not (os.path.isfile(path) and os.access(path, os.X_OK)):
            return None, '`%s` does not exist or is not executable' % word
    else:
        path = shutil.which(word, path=search)
        if not path:
            return None, '`%s` is not on kovan’s PATH' % word
    return path, interpreter_problem(path, word, search)


def used_commands(c):
    """The command options a crew actually runs: a command that is set but never run is no reason for an alert (the
    push command needs a branch or "push", the request command a branch and a push command, the CI status command
    the CI gate, the scan command a security gate)."""
    o = c.get('options') if isinstance(c.get('options'), dict) else {}
    used = {'check', 'idle_command'}
    branch = bool(c.get('git') or c.get('git_at_start'))
    if branch or o.get('push'):
        used.add('push_command')
    if branch and o.get('push_command'):
        used.add('request_command')
    if o.get('ci'):
        used.add('ci_command')
    if any(isinstance(r, dict) and (r.get('preset') == 'security' or r.get('key') == 'security') for r in c.get('team') or []):
        used.add('scan_command')
    return used


def check_commands(options, directory, search, used=None):
    """Every configured command of a crew (only those in ``used``, when given), program by program: dicts with option,
    label, command, word, where and problem (None when it can run). Nothing is run."""
    out = []
    for key, label in COMMANDS:
        command = str((options or {}).get(key) or '').strip()
        if not command or (used is not None and key not in used):
            continue
        try:
            words = programs(command.replace('{sha}', 'HEAD').replace('{branch}', 'branch').replace(
                '{base}', 'main').replace('{title}', 'title'))
        except ValueError:
            out.append({'option': key, 'label': label, 'command': command, 'word': '', 'where': None,
                        'problem': 'the command cannot be parsed (an unbalanced quote?)'})
            continue
        for word in words:
            where, problem = resolve(word, directory, search)
            out.append({'option': key, 'label': label, 'command': command, 'word': word, 'where': where,
                        'problem': problem})
    return out


def tool_path():
    """The PATH kovan's own subprocesses (check, push, scan… commands) get."""
    from . import ci
    return ci.tool_env().get('PATH', '')


# ============================================================================ the report
class Report:
    def __init__(self, out):
        self.out = out
        self.problems = 0

    def line(self, mark, text):
        if mark == 'FAIL':
            self.problems += 1
        self.out.write(('  %-5s %s\n' % (mark, server.mask_secrets(text)[0])))

    def head(self, text):
        self.out.write('\n%s\n' % server.mask_secrets(text)[0])


def mode_of(st):
    return '%04o' % stat.S_IMODE(st.st_mode)


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except (OSError, ValueError):
        return False


def server_path(state_dir, port):
    """The PATH the running background server logged when it started (kovan.log), or None."""
    try:
        with open(os.path.join(state_dir, 'kovan-%d.pid' % port)) as f:
            pid = int(f.read().strip())
    except (OSError, ValueError):
        return None
    if not alive(pid):
        return None
    try:
        with open(os.path.join(state_dir, 'kovan.log'), 'rb') as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 512 * 1024))
            text = f.read().decode('utf-8', 'replace')
    except OSError:
        return None
    found = re.findall(r'(?m)^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d PATH: (/[^\n]*)$', text)
    return found[-1] if found else None


def claude_version(binary):
    try:
        r = subprocess.run([binary, '--version'], capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL,
                           env=server.session_env())
        return (r.stdout or '').strip().split('\n')[0] if r.returncode == 0 else ''
    except (OSError, subprocess.SubprocessError):
        return ''


def check_environment(r, state_dir, port, launched, added, dropped):
    r.head('Environment')
    r.line('ok', 'python %s (%s)' % (sys.version.split()[0], sys.executable))
    path = os.environ.get('PATH', '')
    r.line('ok', 'PATH kovan uses: %s' % path)
    if added:
        r.line('note', 'started with PATH: %s' % (launched or '(none)'))
        r.line('note', 'added (missing from that PATH): %s' % ', '.join(added))
    if dropped:
        r.line('warn', 'left out of the PATH: relative or empty entries %s — a crew’s workspace could shadow programs'
               % ', '.join(repr(p) for p in dropped))
    binary = server.find_claude()
    if binary:
        version = claude_version(binary)
        r.line('ok', 'claude: %s%s' % (binary, ' (%s)' % version if version else ''))
    else:
        r.line('FAIL', 'claude: not found (on the PATH, in ~/.local/bin or in VS Code’s extension) — install Claude '
               'Code or pass --claude-bin')
    from . import providers, skills
    lib = skills.library()
    r.line('ok', 'skills: %d in the library (%d of yours in %s, %d kovan picked for its crews)' % (
        len(lib), sum(1 for x in lib if x['source'] == 'yours'), server.tilde(skills.user_dir()),
        sum(1 for x in lib if x['source'] == 'kovan-auto')))
    codex = providers.status(fresh=True).get('codex') or {}
    if not codex.get('installed'):
        r.line('note', 'codex: not installed (optional: crew roles can run on the Codex CLI — brew install --cask codex)')
    elif codex.get('logged_in') is False:
        r.line('warn', 'codex: %s%s, not logged in — run `codex login` before a role runs on Codex'
               % (providers.find_codex(), ' (%s)' % codex['version'] if codex.get('version') else ''))
    else:
        r.line('ok', 'codex: %s%s, logged in, %d models' % (providers.find_codex(), ' (%s)' % codex['version'] if
                                                           codex.get('version') else '', len(codex.get('models') or [])))
    try:
        st = os.lstat(state_dir)
    except FileNotFoundError:
        r.line('note', 'state folder %s does not exist yet (kovan makes it on its first start)' % state_dir)
        st = None
    except OSError as e:
        r.line('FAIL', 'state folder %s cannot be read: %s' % (state_dir, e))
        st = None
    if st is not None:
        if server.stat_is_private_dir(st):
            r.line('ok', 'state folder %s (%s, yours)' % (state_dir, mode_of(st)))
        elif not stat.S_ISDIR(st.st_mode):
            r.line('FAIL', 'state folder %s is not a folder' % state_dir)
        elif st.st_uid != os.getuid():
            r.line('FAIL', 'state folder %s belongs to another user' % state_dir)
        else:
            r.line('FAIL', 'state folder %s is open to others (%s) — run: chmod 700 %s' % (
                state_dir, mode_of(st), shlex.quote(state_dir)))
    config = server.CONFIG_PATH
    if os.path.exists(config):
        try:
            with open(config, encoding='utf-8') as f:
                ok = isinstance(json.load(f), dict)
        except (OSError, ValueError) as e:
            ok, why = False, str(e)
        else:
            why = 'not a JSON object'
        if ok:
            r.line('ok', 'config %s' % config)
        else:
            r.line('FAIL', 'config %s cannot be used (%s); kovan ignores it' % (config, why))
    running = None
    try:
        with open(os.path.join(state_dir, 'kovan-%d.pid' % port)) as f:
            pid = int(f.read().strip())
        running = pid if alive(pid) else None
    except (OSError, ValueError):
        pass
    r.line('note', 'server on port %d: %s' % (port, 'running (pid %d)' % running if running else 'not running'))
    sock = server.holder_socket(port, state_dir, create=False)
    try:
        st = os.lstat(sock)
    except FileNotFoundError:
        r.line('note', 'holder socket %s: not there (no kovan sessions are held)' % sock)
    except OSError as e:
        r.line('FAIL', 'holder socket %s cannot be read: %s' % (sock, e))
    else:
        parent = os.lstat(os.path.dirname(sock))
        if not stat.S_ISSOCK(st.st_mode):
            r.line('FAIL', 'holder socket %s is not a socket' % sock)
        elif st.st_uid != os.getuid() or st.st_mode & 0o077 or not server.stat_is_private_dir(parent):
            r.line('FAIL', 'holder socket %s is reachable by others (socket %s, folder %s) — stop kovan with --stop-all '
                   'and start it again' % (sock, mode_of(st), mode_of(parent)))
        else:
            r.line('ok', 'holder socket %s (%s, in a private folder)' % (sock, mode_of(st)))
    logged = server_path(state_dir, port)
    if logged and logged != path:
        missing = [p for p in path.split(':') if p and p not in logged.split(':')]
        r.line('warn' if missing else 'note', 'the running server started with another PATH: %s%s' % (
            logged, ' — it lacks %s; restart kovan (--stop, then kovan) to give it this one' % ', '.join(missing)
            if missing else ''))
    return logged if logged and logged != path else None


def check_crew(r, c, search, logged):
    from .crew import FINISHED
    name, phase, directory = c.get('name') or '?', c.get('phase') or '?', c.get('dir') or ''
    r.head('Crew “%s” (%s, %s) in %s' % (name, c.get('id'), phase.replace('_', ' '), directory or '?'))
    if phase in FINISHED:
        r.line('note', 'finished — not checked')
        return
    options = c.get('options') if isinstance(c.get('options'), dict) else {}
    g = c.get('git') if isinstance(c.get('git'), dict) else {}
    from . import providers
    on_codex = sorted(k for k, v in (options.get('models') or {}).items() if providers.split_model(v)[0] == 'codex')
    if on_codex:
        codex = providers.status().get('codex') or {}
        level, word = ('ok', 'ready') if codex.get('installed') and codex.get('logged_in') is not False else \
            ('FAIL', 'not installed') if not codex.get('installed') else ('FAIL', 'not logged in (codex login)')
        r.line(level, 'roles on Codex: %s — Codex %s' % (', '.join(on_codex), word))
    if options.get('plugins'):
        from . import plugins
        have = plugins.by_name()
        gone = [n for n in options['plugins'] if n not in have]
        tools = plugins.missing_tools(c)
        level = 'warn' if gone or tools else 'ok'
        r.line(level, 'plugins: %s%s%s' % (', '.join(options['plugins']),
                                           ' — missing: %s' % ', '.join(gone) if gone else '',
                                           ' — not on PATH: %s' % '; '.join('%s (%s)' % (k, ', '.join(v))
                                                                             for k, v in tools.items()) if tools else ''))
    if not directory or not os.path.isdir(directory):
        r.line('FAIL', 'workspace %s does not exist' % (directory or '(none)'))
    else:
        r.line('ok', 'workspace exists')
        if options.get('commit') or g or c.get('git_at_start'):
            code = server_git(directory, 'rev-parse', '--is-inside-work-tree')
            if code:
                r.line('FAIL', 'workspace is not a git repository (the crew commits every milestone)')
            else:
                r.line('ok', 'workspace is a git repository')
                if c.get('git_at_start'):
                    r.line('note', 'the crew makes its branch when it starts')
                elif g.get('branch'):
                    if server_git(directory, 'rev-parse', '--verify', '-q', 'refs/heads/' + g['branch']):
                        r.line('FAIL', 'branch %s does not exist' % g['branch'])
                    else:
                        r.line('ok', 'branch %s exists' % g['branch'])
    needed = []
    if (options.get('pr') or options.get('ci')) and g.get('forge') == 'github':
        needed.append(('gh', 'pull requests and the CI gate on GitHub'))
    if options.get('ci') and g.get('forge') == 'gitlab' and not options.get('ci_command'):
        needed.append(('glab', 'the CI gate on GitLab'))
    if options.get('sandbox') and sys.platform.startswith('linux'):
        needed += [('bwrap', 'the role sandbox'), ('socat', 'the role sandbox')]
    for tool, why in needed:
        found = shutil.which(tool, path=search)
        if found:
            r.line('ok', '%s for %s: %s' % (tool, why, found))
            if logged and not shutil.which(tool, path=logged):
                r.line('FAIL', '%s for %s: not on the PATH of the running server — restart kovan' % (tool, why))
        else:
            r.line('FAIL', '%s for %s: not on kovan’s PATH' % (tool, why))
    results = check_commands(options, directory, search)
    used = used_commands(c)
    if not results:
        r.line('note', 'no commands configured')
    for x in results:
        what = '%s `%s`' % (x['label'], x['command'])
        if x['problem'] and x['option'] not in used:
            r.line('warn', '%s: %s (this crew does not run it now)' % (what, x['problem']))
        elif x['problem']:
            r.line('FAIL', '%s: %s' % (what, x['problem']))
        elif x['where'] is None:
            r.line('note', '%s: `%s` depends on the shell; not checked' % (what, x['word']))
        elif x['where'] == '':
            continue
        else:
            r.line('ok', '%s: `%s` → %s' % (what, x['word'], x['where']))
            if logged:
                _, problem = resolve(x['word'], directory, logged)
                if problem:
                    r.line('FAIL' if x['option'] in used else 'warn', '%s: %s on the PATH of the running server — '
                           'restart kovan' % (what, problem.replace(' on kovan’s PATH', '')))


def server_git(directory, *args):
    try:
        return subprocess.run(['git', *args], cwd=directory, capture_output=True, timeout=30,
                              stdin=subprocess.DEVNULL).returncode
    except (OSError, subprocess.SubprocessError):
        return 1


def crew_files(state_dir):
    folder = os.path.join(state_dir, 'crews')
    try:
        names = sorted(n for n in os.listdir(folder) if n.endswith('.json'))
    except OSError:
        return []
    return [os.path.join(folder, n) for n in names]


def run(port, state_dir=None, out=None, launched=None, added=(), dropped=()):
    """The doctor's report on ``out`` (stdout). Returns the exit code: 0 when nothing is wrong, 1 otherwise."""
    state_dir = state_dir or server.STATE_DIR
    out = out or sys.stdout
    r = Report(out)
    out.write('kovan %s doctor — read-only: nothing is started, changed or sent\n' % __version__)
    logged = check_environment(r, state_dir, port, launched, list(added), list(dropped))
    search = tool_path()
    files = crew_files(state_dir)
    if not files:
        r.head('Crews')
        r.line('note', 'none in %s' % os.path.join(state_dir, 'crews'))
    for path in files:
        try:
            with open(path, encoding='utf-8') as f:
                c = json.load(f)
            if not isinstance(c, dict):
                raise ValueError('not a JSON object')
        except (OSError, ValueError) as e:
            r.head('Crew file %s' % os.path.basename(path))
            r.line('FAIL', 'cannot be read: %s' % e)
            continue
        try:
            check_crew(r, c, search, logged)
        except Exception as e:  # noqa: BLE001 - one odd crew file must not hide the others
            r.line('FAIL', 'could not check this crew: %s' % type(e).__name__)
    out.write('\n%s\n' % ('No problems found.' if not r.problems else '%d problem(s) found.' % r.problems))
    return 1 if r.problems else 0
