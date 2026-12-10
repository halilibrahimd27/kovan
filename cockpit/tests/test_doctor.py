"""kovan --doctor, crew preflight, the launch PATH and the role sandbox option.

    python -m unittest discover -s tests -v
"""
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kovan import crew, doctor, server  # noqa: E402
from test_crews import CrewTestCase, PY  # noqa: E402


def sh(cwd, *args):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=True).stdout


def executable(path, text):
    with open(path, 'w') as f:
        f.write(text)
    os.chmod(path, 0o755)
    return path


class FakeShell:
    """Stands in for subprocess.run when kovan asks the login shell for its PATH."""

    def __init__(self, path, code=0):
        self.path, self.code, self.calls = path, code, []

    def __call__(self, cmd, **kw):
        self.calls.append((cmd, kw))
        return type('R', (), {'returncode': self.code, 'stdout': self.path})()


class PathTests(unittest.TestCase):
    def setUp(self):
        self.dirs = {'/usr/bin', '/bin', '/usr/sbin', '/sbin', '/opt/homebrew/bin', '/usr/local/bin', '/home/u/.local/bin',
                     '/home/u/.nvm/bin'}
        self.isdir = lambda p: p in self.dirs       # noqa: E731

    def test_missing_tool_folders_are_appended_in_order_and_only_when_they_exist(self):
        shell = FakeShell('/opt/homebrew/bin:/usr/bin:/bin:/home/u/.nvm/bin:/home/u/gone\n')
        env = {'PATH': '/usr/bin:/bin:/usr/sbin:/sbin:/home/u/.local/bin', 'SHELL': '/bin/zsh', 'HOME': '/home/u'}
        path, added, dropped = server.effective_path(env, shell, self.isdir)
        # what it was given stays first and in its order; then the login shell's entries, then the usual folders
        self.assertEqual(path, '/usr/bin:/bin:/usr/sbin:/sbin:/home/u/.local/bin:/opt/homebrew/bin:/home/u/.nvm/bin:'
                               '/usr/local/bin')
        self.assertEqual(added, ['/opt/homebrew/bin', '/home/u/.nvm/bin', '/usr/local/bin'])
        self.assertEqual(dropped, [])
        self.assertNotIn('/home/u/gone', path)                                  # not a folder: never added
        self.assertEqual(shell.calls[0][0][:2], ['/bin/zsh', '-l'])

    def test_relative_and_empty_entries_are_never_on_the_path(self):
        shell = FakeShell('/usr/bin:/bin:./bin:relative')
        env = {'PATH': '/opt/homebrew/bin:.::bin:/usr/bin', 'SHELL': '/bin/sh', 'HOME': '/home/u'}
        path, added, dropped = server.effective_path(env, shell, lambda p: True)
        parts = path.split(':')
        self.assertTrue(all(os.path.isabs(p) for p in parts), parts)
        self.assertEqual(dropped, ['.', '', 'bin'])
        self.assertEqual(parts[:2], ['/opt/homebrew/bin', '/usr/bin'])

    def test_a_minimal_path_gives_way_to_the_login_shells_own(self):
        shell = FakeShell('Welcome!\n/opt/homebrew/bin:/usr/bin:/bin\n')       # a profile that prints first
        env = {'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'SHELL': '/bin/zsh', 'HOME': '/home/u'}
        path, added, _ = server.effective_path(env, shell, self.isdir)
        self.assertEqual(path, '/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin:/home/u/.local/bin')
        self.assertEqual(added, ['/opt/homebrew/bin', '/usr/local/bin', '/home/u/.local/bin'])

    def test_a_silent_shell_still_gets_the_usual_folders_and_no_path_at_all_the_system_default(self):
        path, added, _ = server.effective_path({'PATH': '/usr/bin:/bin', 'HOME': '/home/u'}, FakeShell('', 1), self.isdir)
        self.assertEqual(path, '/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin:/home/u/.local/bin')
        path, _, _ = server.effective_path({'HOME': '/home/u'}, FakeShell('', 1), self.isdir)
        self.assertTrue(set(os.defpath.split(':')) - {''} <= set(path.split(':')))

    def test_the_path_is_settled_once_and_the_background_server_knows_what_was_added(self):
        env = {'PATH': '/usr/bin:/bin:/usr/sbin:/sbin:/home/u/.local/bin', 'HOME': '/home/u', 'SHELL': '/bin/zsh'}
        shell = FakeShell('/usr/bin:/bin:/opt/homebrew/bin')
        with mock.patch.object(server.os.path, 'isdir', self.isdir):
            launched, added, _ = server.settle_path(env, shell)
        self.assertEqual(launched, '/usr/bin:/bin:/usr/sbin:/sbin:/home/u/.local/bin')
        self.assertIn('/opt/homebrew/bin', env['PATH'].split(':'))
        self.assertEqual(env[server.LAUNCH_PATH_VAR], launched)
        child = dict(env)                                       # the background server inherits both
        again = FakeShell('/nowhere')
        self.assertEqual(server.settle_path(child, again), (launched, added, []))
        self.assertEqual(again.calls, [])                      # no second login shell
        with mock.patch.dict(os.environ, child, clear=True):
            self.assertNotIn(server.LAUNCH_PATH_VAR, server.session_env())    # sessions never see it
            self.assertEqual(server.session_env()['PATH'], env['PATH'])      # but get the settled PATH

    def test_every_launcher_hands_the_background_server_the_settled_path(self):
        """The CLI, the macOS app (it runs `kovan --window`) and launchd all go through main(), which settles the PATH
        before it starts the background server; a minimal `env -i` start gets the tool folders too."""
        tmp = tempfile.mkdtemp(prefix='kovan-launch-')
        self.addCleanup(shutil.rmtree, tmp, True)
        brew = os.path.join(tmp, 'brew', 'bin')
        os.makedirs(brew)
        spawned, answers = [], iter([False] + [True] * 10)
        env = {'PATH': '/usr/bin:/bin:.', 'HOME': tmp}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(server, 'STATE_DIR', os.path.join(tmp, 'state')), \
                mock.patch.object(server, 'CONFIG_PATH', os.path.join(tmp, 'config.json')), \
                mock.patch.object(server, 'shell_path', lambda environ, runner=None: ['/usr/bin', '/bin', brew]), \
                mock.patch.object(server, 'is_running', lambda port: next(answers)), \
                mock.patch.object(server.subprocess, 'Popen', lambda cmd, **kw: spawned.append((cmd, kw))), \
                mock.patch('sys.stdout', new_callable=io.StringIO), mock.patch('sys.stderr', new_callable=io.StringIO) as err:
            server.main(['--port', '18796', '--no-browser', '--dir', tmp])
        (cmd, kw), = spawned
        self.assertIn('--foreground', cmd)
        path = kw['env']['PATH'].split(':')
        self.assertEqual(path[:2], ['/usr/bin', '/bin'])
        self.assertIn(brew, path)
        self.assertNotIn('.', path)
        self.assertEqual(kw['env'][server.LAUNCH_PATH_VAR], '/usr/bin:/bin:.')
        self.assertIn("left relative or empty entries out of PATH: '.'", err.getvalue())


class ProgramTests(unittest.TestCase):
    def test_programs_a_command_line_starts(self):
        cases = {
            'glab mr create --fill': ['glab'],
            'FOO=1 TOKEN=abc ./scripts/push.sh {branch}': ['./scripts/push.sh'],
            'cd sub && make push 2>&1 | tee log.txt': ['cd', 'make', 'tee'],
            'env -i PATH=/x nohup timeout 30 git push origin HEAD': ['git'],
            'env -u HOME glab mr list': ['glab'],
            'sh -c "npm test && node x.js"': ['sh', 'npm', 'node'],
            '> out.txt python3 -m pytest -q': ['python3'],
            'if test -f x; then make; fi': ['test', 'make'],
            'for f in a b; do echo $f; done': ['echo'],
        }
        for command, expected in cases.items():
            self.assertEqual(doctor.programs(command), expected, command)
        with self.assertRaises(ValueError):
            doctor.programs('echo "unbalanced')

    def test_resolution_on_the_given_path_relative_scripts_and_their_interpreters(self):
        tmp = tempfile.mkdtemp(prefix='kovan-doctor-')
        self.addCleanup(shutil.rmtree, tmp, True)
        bin_dir, ws = os.path.join(tmp, 'bin'), os.path.join(tmp, 'ws')
        os.makedirs(bin_dir)
        os.makedirs(os.path.join(ws, 'scripts'))
        executable(os.path.join(bin_dir, 'forge'), '#!/bin/sh\nexit 0\n')
        executable(os.path.join(ws, 'scripts', 'push.sh'), '#!/usr/bin/env forge\n')
        executable(os.path.join(ws, 'scripts', 'old.sh'), '#!/nonexistent/interp\n')
        options = {'push_command': 'TOKEN=x ./scripts/push.sh {branch}', 'idle_command': 'forge down && ./scripts/old.sh',
                   'scan_command': '$SCANNER --all', 'check': 'cd . && nothing-like-this-exists', 'ci_command': '',
                   'request_command': 'echo "open'}
        got = {(x['option'], x['word']): x for x in doctor.check_commands(options, ws, bin_dir)}
        self.assertIsNone(got[('push_command', './scripts/push.sh')]['problem'])
        self.assertEqual(got[('idle_command', 'forge')]['where'], os.path.join(bin_dir, 'forge'))
        self.assertEqual(got[('idle_command', './scripts/old.sh')]['problem'],
                         'the interpreter `/nonexistent/interp` of `./scripts/old.sh` does not exist')
        self.assertEqual(got[('scan_command', '$SCANNER')]['where'], None)          # depends on the shell: not judged
        self.assertIsNone(got[('scan_command', '$SCANNER')]['problem'])
        self.assertEqual(got[('check', 'cd')]['where'], '')                         # a builtin
        self.assertEqual(got[('check', 'nothing-like-this-exists')]['problem'],
                         '`nothing-like-this-exists` is not on kovan’s PATH')
        self.assertIn('cannot be parsed', got[('request_command', '')]['problem'])
        # the same script fails when its interpreter is not on the PATH
        got = {(x['option'], x['word']): x for x in doctor.check_commands(options, ws, '/usr/bin:/bin')}
        self.assertEqual(got[('push_command', './scripts/push.sh')]['problem'],
                         'the interpreter `forge` of `./scripts/push.sh` is not on kovan’s PATH')


class DoctorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='kd-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state = os.path.join(self.tmp, 'state')
        os.makedirs(os.path.join(self.state, 'crews'), mode=0o700)
        os.chmod(self.state, 0o700)
        self.ws = os.path.join(self.tmp, 'ws')
        os.makedirs(self.ws)
        sh(self.ws, 'git', 'init', '-q', '-b', 'main')
        sh(self.ws, 'git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q', '--allow-empty', '-m', 'init')
        sh(self.ws, 'git', 'branch', 'feature/ok')
        self.bin = os.path.join(self.tmp, 'bin')
        os.makedirs(self.bin)
        executable(os.path.join(self.bin, 'forge-push'), '#!/bin/sh\nexit 0\n')
        self.saved = (server.CFG.claude_bin, server.CONFIG_PATH)
        server.CFG.claude_bin = executable(os.path.join(self.bin, 'claude'), '#!/bin/sh\necho "9.9.9 (Claude Code)"\n')
        server.CONFIG_PATH = os.path.join(self.tmp, 'config.json')
        path = patch_path(os.pathsep.join([self.bin, '/usr/bin', '/bin']))
        path.start()
        self.addCleanup(path.stop)

    def tearDown(self):
        server.CFG.claude_bin, server.CONFIG_PATH = self.saved

    def crew_file(self, cid, **fields):
        c = {'id': cid, 'name': 'Crew ' + cid, 'phase': 'building', 'dir': self.ws,
             'options': {'commit': True, 'check': '%s -c "pass"' % PY},
             'git': {'forge': 'gitlab', 'base': 'main', 'branch': 'feature/ok', 'pr_url': None}}
        c.update(fields)
        with open(os.path.join(self.state, 'crews', cid + '.json'), 'w') as f:
            json.dump(c, f)
        return c

    def run_doctor(self, port=18791):
        out = io.StringIO()
        code = doctor.run(port, state_dir=self.state, out=out, launched='/usr/bin:/bin', added=[self.bin])
        return code, out.getvalue()

    def test_a_healthy_setup_passes(self):
        self.crew_file('c1', options={'commit': True, 'push_command': 'forge-push {branch}', 'check': '%s -V' % PY})
        self.crew_file('c2', phase='done', dir=os.path.join(self.tmp, 'gone'))      # finished: not checked
        code, text = self.run_doctor()
        self.assertEqual(code, 0, text)
        self.assertIn('No problems found.', text)
        self.assertIn('claude: %s (9.9.9 (Claude Code))' % server.CFG.claude_bin, text)
        self.assertIn('state folder %s (0700, yours)' % self.state, text)
        self.assertIn('note  started with PATH: /usr/bin:/bin\n  note  added (missing from that PATH): %s\n' % self.bin, text)
        self.assertIn('branch feature/ok exists', text)
        self.assertIn('push command `forge-push {branch}`: `forge-push` → %s' % os.path.join(self.bin, 'forge-push'), text)
        self.assertIn('finished — not checked', text)

    def test_problems_are_reported_with_secrets_masked_and_a_non_zero_exit(self):
        self.crew_file('c1', options={'commit': True, 'push_command': 'TOKEN=hunter2secret glab-helper push {branch}',
                                      'idle_command': './scripts/down.sh', 'scan_command': 'no-such-scanner'},
                       git={'forge': 'gitlab', 'base': 'main', 'branch': 'feature/missing', 'pr_url': None})
        self.crew_file('c2', dir=os.path.join(self.tmp, 'gone'))
        with open(os.path.join(self.state, 'crews', 'broken.json'), 'w') as f:
            f.write('{not json')
        os.chmod(self.state, 0o755)
        server.CFG.claude_bin = os.path.join(self.tmp, 'no-claude')
        code, text = self.run_doctor()
        self.assertEqual(code, 1)
        self.assertNotIn('hunter2secret', text)
        self.assertIn('push command `TOKEN=•••• glab-helper push {branch}`: `glab-helper` is not on kovan’s PATH', text)
        self.assertIn('FAIL  idle command `./scripts/down.sh`: `./scripts/down.sh` does not exist or is not executable', text)
        self.assertIn('FAIL  branch feature/missing does not exist', text)
        self.assertIn('warn  scan command `no-such-scanner`: `no-such-scanner` is not on kovan’s PATH (this crew does not '
                      'run it now)', text)                                  # no security gate: not counted
        self.assertIn('FAIL  workspace %s does not exist' % os.path.join(self.tmp, 'gone'), text)
        self.assertIn('FAIL  cannot be read', text)
        self.assertIn('FAIL  claude: not found', text)
        self.assertIn('is open to others (0755)', text)
        self.assertIn('7 problem(s) found.', text)

    def test_the_holder_socket_must_be_private(self):
        path = server.holder_socket(18792, self.state, create=False)
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.addCleanup(s.close)
        s.bind(path)
        os.chmod(path, 0o666)
        code, text = self.run_doctor(18792)
        self.assertEqual(code, 1)
        self.assertIn('is reachable by others', text)
        os.chmod(path, 0o600)
        code, text = self.run_doctor(18792)
        self.assertEqual(code, 0, text)
        self.assertIn('holder socket %s (0600, in a private folder)' % path, text)

    def test_a_running_server_with_a_short_path_is_caught(self):
        """The incident this guards against: kovan restarted with a PATH that lacks the folder a push helper is in."""
        self.crew_file('c1', options={'commit': True, 'push_command': 'forge-push {branch}'})
        with open(os.path.join(self.state, 'kovan-18793.pid'), 'w') as f:
            f.write(str(os.getpid()))                              # "running": a live pid
        with open(os.path.join(self.state, 'kovan.log'), 'w') as f:
            f.write('2026-01-01 09:00:00 kovan 0.0.0: 0 session(s)\n2026-01-01 09:00:00 PATH: /usr/bin:/bin\n')
        code, text = self.run_doctor(18793)
        self.assertEqual(code, 1)
        self.assertIn('the running server started with another PATH: /usr/bin:/bin — it lacks %s' % self.bin, text)
        self.assertIn('FAIL  push command `forge-push {branch}`: `forge-push` is not on the PATH of the running server', text)

    def test_the_cli_runs_the_doctor_without_a_server(self):
        self.crew_file('c1')
        with mock.patch.object(server, 'STATE_DIR', self.state), \
                mock.patch.object(server, 'settle_path', lambda: ('/usr/bin:/bin', [], [])), \
                mock.patch('sys.stdout', new_callable=io.StringIO) as out:
            with self.assertRaises(SystemExit) as e:
                server.main(['--doctor', '--port', '18794', '--claude-bin', server.CFG.claude_bin])
        self.assertEqual(e.exception.code, 0, out.getvalue())
        self.assertIn('doctor — read-only', out.getvalue())
        self.assertFalse(os.path.exists(os.path.join(self.state, 'kovan-18794.pid')))


def patch_path(path):
    return mock.patch.dict(os.environ, {'PATH': path})


class PreflightTests(CrewTestCase):
    def setUp(self):
        super().setUp()
        os.makedirs(self.work)
        sh(self.work, 'git', 'init', '-q', '-b', 'main')
        sh(self.work, 'git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q', '--allow-empty', '-m', 'init')
        sh(self.work, 'git', 'remote', 'add', 'origin', 'https://git.example.edu/team/app.git')
        self.marker = os.path.join(self.tmp, 'ran.txt')

    def attention(self, c):
        return [b['text'] for b in c['board'] if b['kind'] == 'attention']

    def test_a_missing_program_gets_one_attention_line_and_one_alert_and_nothing_runs(self):
        push = 'missing-forge-helper push {branch} && %s -c "open(%r, \'w\')"' % (PY, self.marker)
        c = self.new(branch='feature/a', push_command=push)
        self.crews.tick()
        text = ('Preflight: the push command cannot run — `missing-forge-helper` is not on kovan’s PATH. It will fail '
                'until this is fixed; `kovan --doctor` shows the details.')
        self.assertEqual(self.attention(c), [text])
        self.assertEqual(c['alert']['body'], text)
        self.assertEqual(c['alert']['title'], '⬢ Test crew · a configured command cannot run')
        self.assertFalse(os.path.exists(self.marker))                  # the push command was never run
        alert = c['alert']['id']
        for _ in range(3):
            self.crews.tick()
        self.crews.act(c['id'], 'pause')
        self.crews.act(c['id'], 'resume')                              # a resume looks again, says nothing new
        self.assertEqual(len(self.attention(c)), 1)
        self.assertEqual(c['alert']['id'], alert)
        self.crews.update_options(c['id'], {'push_command': '%s -V' % PY})     # fixed
        self.assertEqual(c['preflight'], [])
        self.crews.update_options(c['id'], {'push_command': push})             # broken again: said again
        self.assertEqual(len(self.attention(c)), 2)
        self.assertNotEqual(c['alert']['id'], alert)

    def test_a_resume_from_a_pause_looks_again(self):
        script = executable(os.path.join(self.tmp, 'down.sh'), '#!/bin/sh\nexit 0\n')
        c = self.new(idle_command=script)
        self.crews.tick()
        self.assertEqual(self.attention(c), [])
        c.update(paused_from=c['phase'], phase='paused', reason='outside working hours', resume_at=crew.now_ms() + 3600000,
                 pause_kind='hours')
        os.remove(script)                                               # broken while the crew rests
        self.crews.tick()
        self.assertEqual(self.attention(c), [])                         # still resting: no look yet
        c['resume_at'] = crew.now_ms() - 1                              # the shift starts
        self.crews.tick()
        self.assertEqual(c['phase'], 'planning')                        # the crew goes on regardless
        self.assertEqual(self.attention(c), ['Preflight: the idle command cannot run — `%s` does not exist or is not '
                                             'executable. It will fail until this is fixed; `kovan --doctor` shows the '
                                             'details.' % script])
        self.assertIn('alert', c)

    def test_a_restart_looks_once_without_repeating_what_was_said(self):
        c = self.new(idle_command='no-such-tool --down', scan_command='no-such-scanner --all')   # no security gate
        self.crews.tick()
        self.assertEqual(len(self.attention(c)), 1)
        again = crew.Crews(self.state)                                  # kovan restarts with the same problem
        c2 = again.items[c['id']]
        again.tick()
        self.assertEqual(len(self.attention(c2)), 1)
        self.assertIn(c['id'], again.preflighted)

    def test_turkish_board_and_alert(self):
        c = self.new(lang='tr', ci_command='no-such-ci-status {sha}', ci=True)
        self.crews.tick()
        self.assertEqual(self.attention(c), [
            'Ön denetim: CI durum komutu çalışamıyor — `no-such-ci-status` kovan’ın PATH’inde yok. Bu düzeltilene dek '
            'başarısız olacak; ayrıntılar için `kovan --doctor`.'])
        self.assertEqual(c['alert']['title'], '⬢ Test crew · ayarlı bir komut çalışamıyor')
        reasons = ['`./x.sh` does not exist or is not executable', 'the interpreter `node` of `./x.sh` is not on kovan’s PATH',
                   'the interpreter `/x/node` of `./x.sh` does not exist',
                   'the command cannot be parsed (an unbalanced quote?)']
        for r in reasons:
            self.assertNotEqual(crew.localize_preflight(r), r)
        for label in crew.PREFLIGHT_TR:
            self.assertIn(label, [lbl for _, lbl in doctor.COMMANDS])

    def test_a_push_that_fails_for_a_missing_program_says_so(self):
        """A helper script that calls a program kovan's PATH lacks exits 127 deep inside; the push error says what that
        means instead of only the helper's last words."""
        helper = executable(os.path.join(self.tmp, 'forge-push'), '#!/bin/sh\nno-such-forge-cli push "$1" 2>/dev/null\n')
        from kovan import ci
        ok, err = ci.push(self.work, {'branch': 'b'}, '%s {branch}' % helper)
        self.assertFalse(ok)
        self.assertTrue(err.startswith('a program was not found (exit 127); `kovan --doctor` shows the PATH kovan uses'), err)
        ok, err = ci.push(self.work, {'branch': 'b'}, '%s -c "import sys; sys.exit(3)"' % PY)
        self.assertEqual((ok, err), (False, ''))

    def test_a_preflight_error_never_stops_the_crew(self):
        c = self.new()
        with mock.patch.object(doctor, 'check_commands', side_effect=RuntimeError('boom')):
            self.crews.tick()
        self.assertNotEqual(c['phase'], 'blocked')


class SandboxTests(CrewTestCase):
    def settings(self, c):
        return json.loads(crew.role_settings(c))

    def test_off_by_default_and_existing_crews_keep_their_settings(self):
        c = self.new()
        self.assertFalse(c['options']['sandbox'])
        self.assertNotIn('sandbox', self.settings(c))
        old = dict(c, options={k: v for k, v in c['options'].items() if k not in ('sandbox', 'egress')})
        self.assertEqual(crew.role_settings(old), crew.role_settings(c))          # a crew from before the option
        with open(os.path.join(self.state, 'crews', c['id'] + '.json')) as f:
            stored = json.load(f)
        stored['options'].pop('sandbox')
        stored['options'].pop('egress')
        with open(os.path.join(self.state, 'crews', c['id'] + '.json'), 'w') as f:
            json.dump(stored, f)
        loaded = crew.Crews(self.state).items[c['id']]
        self.assertNotIn('sandbox', self.settings(loaded))
        self.assertEqual(crew.role_launch_args(loaded, 'developer'), crew.role_launch_args(c, 'developer'))

    def test_a_sandboxed_crew_confines_the_roles_shell(self):
        c = self.new(sandbox=True, egress=['pypi.org', '*.PythonHosted.org', 'pypi.org'])
        self.assertEqual(self.settings(c)['sandbox'], {
            'enabled': True, 'failIfUnavailable': True, 'autoAllowBashIfSandboxed': False, 'allowUnsandboxedCommands': False,
            'network': {'allowedDomains': ['pypi.org', '*.pythonhosted.org'], 'strictAllowlist': True}})
        args = crew.role_launch_args(c, 'developer')
        self.assertIn('"sandbox":{"enabled":true', [a for a in args if a.startswith('--settings=')][0])
        self.assertEqual(self.settings(self.new_in('b', sandbox=True))['sandbox']['network']['allowedDomains'], [])

    def new_in(self, sub, **opts):
        options = {'check': '', 'plan_approval': False, 'scout': False}
        options.update(opts)
        return self.crews.create('Other', 'Build it.', '', 'goal', os.path.join(self.tmp, sub), options)

    def test_domains_are_validated_and_the_option_is_fixed_once_a_crew_exists(self):
        for bad in (['*'], ['http://x.org'], ['a b'], 'x..org', ['-x.org'], {'a': 1}):
            with self.assertRaises(server.KovanError):
                crew.clean_options({'egress': bad}, crew.DEFAULT_OPTIONS)
        self.assertEqual(crew.clean_options({'egress': 'a.org, b.org'}, crew.DEFAULT_OPTIONS)['egress'], ['a.org', 'b.org'])
        c = self.new()
        for key in ('sandbox', 'egress'):
            with self.assertRaises(server.KovanError):
                self.crews.update_options(c['id'], {key: True if key == 'sandbox' else ['a.org']})
        self.assertFalse(c['options']['sandbox'])


if __name__ == '__main__':
    unittest.main()
