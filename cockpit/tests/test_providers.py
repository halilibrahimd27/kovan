"""Providers: a crew role on the Codex CLI. A fake ``codex`` program (KOVAN_CODEX) stands in for the real one: it
prints the JSONL events ``codex exec --json`` prints, writes what the role would write, and records its arguments.

    python -m unittest tests.test_providers -v
"""
import json
import os
import stat
import sys
import tempfile
import textwrap
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kovan import crew, crew_text, providers, server  # noqa: E402
from test_crews import CrewTestCase, fenced  # noqa: E402

FAKE = textwrap.dedent('''\
    #!%(py)s
    import json, os, sys
    args = sys.argv[1:]
    log = os.environ.get('FAKE_CODEX_LOG')
    def out(ev):
        print(json.dumps(ev), flush=True)
    if args == ['--version']:
        print('codex-cli 0.175.0'); sys.exit(0)
    if args[:2] == ['login', 'status']:
        if os.environ.get('FAKE_CODEX_LOGGED_OUT'):
            print('Not logged in'); sys.exit(1)
        print('Logged in using ChatGPT'); sys.exit(0)
    if args[:2] == ['debug', 'models']:
        lv = lambda *e: [{'effort': x, 'description': x} for x in e]
        print(json.dumps({'models': [
            {'slug': 'gpt-5.5', 'display_name': 'GPT-5.5', 'visibility': 'list', 'priority': 13,
             'supported_reasoning_levels': lv('low', 'medium', 'high', 'xhigh'), 'context_window': 272000},
            {'slug': 'gpt-6.2-astra', 'display_name': 'GPT-6.2-Astra', 'visibility': 'list', 'priority': 2,
             'supported_reasoning_levels': lv('low', 'medium', 'high', 'xhigh', 'max', 'ultra')},
            {'slug': 'hidden-one', 'visibility': 'hide', 'priority': 1}]}))
        sys.exit(0)
    assert args[0] == 'exec', args
    prompt = sys.stdin.read()
    if log:
        with open(log, 'a') as f:
            f.write(json.dumps({'args': args, 'prompt': prompt, 'cwd': os.getcwd()}) + '\\n')
    thread = args[args.index('resume') + 1] if 'resume' in args else 'th-1'
    out({'type': 'thread.started', 'thread_id': thread})
    out({'type': 'turn.started'})
    out({'type': 'item.completed', 'item': {'id': 'i1', 'type': 'reasoning', 'text': 'thinking'}})
    out({'type': 'item.completed', 'item': {'id': 'i2', 'type': 'command_execution',
         'command': "/bin/zsh -lc 'grep -rn step .'", 'aggregated_output': '', 'exit_code': 0, 'status': 'completed'}})
    write = os.environ.get('FAKE_CODEX_WRITE')
    if write and 'Milestone' in prompt:
        with open(write, 'w') as f:
            f.write('written by codex\\n')
        out({'type': 'item.completed', 'item': {'id': 'i3', 'type': 'file_change',
             'changes': [{'path': os.path.basename(write), 'kind': 'add'}], 'status': 'completed'}})
    if os.environ.get('FAKE_CODEX_FAIL'):
        out({'type': 'turn.failed', 'error': {'message': os.environ['FAKE_CODEX_FAIL']}})
        sys.exit(1)
    reply = os.environ.get('FAKE_CODEX_REPLY', 'Done.')
    out({'type': 'item.completed', 'item': {'id': 'i4', 'type': 'agent_message', 'text': reply}})
    out({'type': 'turn.completed', 'usage': {'input_tokens': 12000, 'cached_input_tokens': 9000,
                                             'output_tokens': 300, 'reasoning_output_tokens': 120}})
''')


class CodexFixture:
    """Puts the fake codex on KOVAN_CODEX and gives kovan a state directory of its own."""

    def setUp(self):
        super().setUp()
        self.ctmp = tempfile.mkdtemp(prefix='kovan-codex-test-')
        self.fake = os.path.join(self.ctmp, 'codex')
        with open(self.fake, 'w') as f:
            f.write(FAKE % {'py': sys.executable})
        os.chmod(self.fake, os.stat(self.fake).st_mode | stat.S_IXUSR)
        self.log = os.path.join(self.ctmp, 'calls.jsonl')
        self.env = {k: os.environ.get(k) for k in ('KOVAN_CODEX', 'FAKE_CODEX_LOG', 'FAKE_CODEX_REPLY', 'FAKE_CODEX_WRITE',
                                                    'FAKE_CODEX_FAIL', 'FAKE_CODEX_LOGGED_OUT')}
        for k in self.env:
            os.environ.pop(k, None)
        os.environ.update(KOVAN_CODEX=self.fake, FAKE_CODEX_LOG=self.log)
        self.saved_state = server.STATE_DIR
        server.STATE_DIR = os.path.join(self.ctmp, 'state')
        providers.SESSIONS.clear()
        providers._status.update(at=0, value=None)
        providers._catalog.update(at=0, value=None)

    def tearDown(self):
        for s in list(providers.SESSIONS.values()):
            s.interrupt()
        providers.SESSIONS.clear()
        providers._status.update(at=0, value=None)
        providers._catalog.update(at=0, value=None)
        server.STATE_DIR = self.saved_state
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        import shutil
        shutil.rmtree(self.ctmp, ignore_errors=True)
        super().tearDown()

    def calls(self):
        try:
            with open(self.log) as f:
                return [json.loads(x) for x in f if x.strip()]
        except OSError:
            return []

    def wait_ready(self, s, timeout=10):
        end = time.time() + timeout
        while time.time() < end and s.status == 'working':
            time.sleep(0.02)
        self.assertEqual(s.status, 'ready')


class ModelSettingTests(unittest.TestCase):
    def test_a_role_names_its_provider_with_its_model(self):
        self.assertEqual(providers.split_model('codex:gpt-6.2-astra'), ('codex', 'gpt-6.2-astra'))
        self.assertEqual(providers.split_model('claude:opus'), ('claude', 'opus'))
        self.assertEqual(providers.split_model('opus'), ('claude', 'opus'))
        self.assertEqual(providers.split_model('claude-opus-5-5[1m]'), ('claude', 'claude-opus-5-5[1m]'))
        self.assertEqual(providers.split_model(''), ('claude', ''))
        self.assertEqual(providers.split_model('codex:'), ('codex', ''))
        self.assertEqual(providers.label('codex:gpt-6.2-astra'), 'Codex · gpt-6.2-astra')
        self.assertEqual(providers.label('opus'), 'opus')

    def test_the_settings_accept_known_providers_only(self):
        for good in ('opus', 'codex:gpt-6.2-astra', 'codex:', 'claude:sonnet', 'claude-opus-5-5[1m]'):
            self.assertEqual(crew._model(good), good)
        for bad in ('gemini:pro', 'codex:gpt 6', 'codex:a;rm', ':x', 'x' * 81):
            with self.assertRaises(server.KovanError):
                crew._model(bad)
        opts = crew.clean_options({'models': {'developer': 'opus', 'reviewer': 'codex:gpt-6.2-astra'}}, crew.DEFAULT_OPTIONS)
        self.assertEqual(opts['models'], {'developer': 'opus', 'reviewer': 'codex:gpt-6.2-astra'})

    def test_session_ids_tell_the_provider(self):
        self.assertEqual(providers.sid_provider('codex-0123abcd'), 'codex')
        self.assertEqual(providers.sid_provider('00000000-0000-4000-8000-000000000001'), 'claude')
        self.assertEqual(providers.sid_provider(None), 'claude')


class CodexSessionTests(CodexFixture, unittest.TestCase):
    def test_status_and_the_model_catalog(self):
        st = providers.status(fresh=True)
        self.assertTrue(st['codex']['installed'])
        self.assertTrue(st['codex']['logged_in'])
        self.assertEqual(st['codex']['version'], 'codex-cli 0.175.0')
        self.assertEqual([m['id'] for m in st['codex']['models']], ['gpt-6.2-astra', 'gpt-5.5'])   # by priority, listed only
        self.assertEqual(st['codex']['models'][0]['efforts'], ['low', 'medium', 'high', 'xhigh', 'max'])

    def test_logged_out(self):
        os.environ['FAKE_CODEX_LOGGED_OUT'] = '1'
        self.assertFalse(providers.status(fresh=True)['codex']['logged_in'])
        with self.assertRaises(server.KovanError) as e:
            providers.start_codex(name='x', directory=self.ctmp)
        self.assertIn('codex login', str(e.exception))

    def test_not_installed(self):
        os.environ['KOVAN_CODEX'] = os.path.join(self.ctmp, 'nowhere')
        self.assertFalse(providers.status(fresh=True)['codex']['installed'])
        with self.assertRaises(server.KovanError) as e:
            providers.start_codex(name='x', directory=self.ctmp)
        self.assertIn('not installed', str(e.exception))

    def test_the_command_line(self):
        s = providers.start_codex(name='x', directory=self.ctmp, model='gpt-5.5', effort='max', sandbox='read-only')
        cmd = s.command()
        self.assertEqual(cmd[:5], [self.fake, 'exec', '--json', '--skip-git-repo-check', '-C'])
        self.assertEqual(cmd[cmd.index('-s') + 1], 'read-only')
        self.assertEqual(cmd[cmd.index('-m') + 1], 'gpt-5.5')
        self.assertIn('model_reasoning_effort=xhigh', cmd)          # GPT-5.5 has no "max": the nearest below
        self.assertEqual(cmd[-1], '-')                              # the prompt goes on stdin
        self.assertNotIn('resume', cmd)
        astra = providers.start_codex(name='y', directory=self.ctmp, model='gpt-6.2-astra', effort='max')
        self.assertIn('model_reasoning_effort=max', astra.command())
        plain = providers.start_codex(name='z', directory=self.ctmp)
        self.assertNotIn('-m', plain.command())
        self.assertFalse(any('model_reasoning_effort' in a for a in plain.command()))
        self.assertEqual(plain.launch_model, 'codex')
        self.assertEqual(s.launch_model, 'codex:gpt-5.5')

    def test_a_turn_and_the_next_one_resumes_the_thread(self):
        s = providers.start_codex(name='x', directory=self.ctmp, model='gpt-6.2-astra', sandbox='workspace-write')
        self.assertTrue(s.sid.startswith('codex-'))
        self.assertIs(providers.owned(s.sid), s)
        os.environ['FAKE_CODEX_REPLY'] = fenced({'ok': True})
        s.send('first task', [])
        self.assertEqual(s.status, 'working')
        with self.assertRaises(server.KovanError):
            s.send('again', [])                                     # one turn at a time
        self.wait_ready(s)
        self.assertEqual(crew.extract_json(s.last_result), {'ok': True})
        self.assertEqual(s.thread, 'th-1')
        self.assertEqual(s.last_usage['in'], 3000)                  # input minus the cached part
        self.assertEqual(s.last_usage['cache_read'], 9000)
        self.assertEqual(s.last_usage['out'], 300)
        self.assertEqual(s.last_meta['reasoning'], 120)
        self.assertEqual(s.turn_tools, [{'name': 'Bash', 'input': {'command': 'grep -rn step .'}}])   # unwrapped
        self.assertEqual(list(s.turn_trips.values())[0][3], 'search')
        self.assertEqual(self.calls()[0]['prompt'], 'first task')
        # after a kovan restart the same role id picks the thread up again
        providers.SESSIONS.clear()
        again = providers.start_codex(sid=s.sid, name='x', directory=self.ctmp, model='gpt-6.2-astra')
        self.assertIsNot(again, s)
        self.assertEqual(again.thread, 'th-1')
        again.send('second task', [])
        self.wait_ready(again)
        args = self.calls()[1]['args']
        self.assertEqual(args[args.index('resume') + 1], 'th-1')

    def test_a_failed_turn_says_why(self):
        os.environ['FAKE_CODEX_FAIL'] = 'You have hit your usage limit.'
        s = providers.start_codex(name='x', directory=self.ctmp)
        s.send('task', [])
        self.wait_ready(s)
        self.assertTrue(s.last_result.startswith('Codex failed: '), s.last_result)
        self.assertIn('usage limit', s.last_result)
        self.assertTrue(crew.LIMIT_HIT.search(s.last_result))      # the crew's usage-limit pause sees it
        self.assertEqual(s.last_meta['exit'], 1)

    def test_release(self):
        s = providers.start_codex(name='x', directory=self.ctmp)
        s.release()
        self.assertEqual(s.status, 'closed')
        self.assertIsNone(providers.owned(s.sid))


class CodexCrewTests(CodexFixture, CrewTestCase):
    def test_a_codex_developer_builds_a_milestone_the_claude_reviewer_approves(self):
        os.environ['FAKE_CODEX_WRITE'] = os.path.join(self.work, 'step1.txt')
        os.environ['FAKE_CODEX_REPLY'] = fenced({'status': 'done', 'summary': 'Wrote step 1 with Codex.', 'files': ['step1.txt']})
        c = self.new(models={'developer': 'codex:gpt-6.2-astra'}, efforts={'developer': 'high'}, replan='auto')
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, lambda c: (c.get('wait') or {}).get('role') == 'reviewer')
        dev_sid = c['roles']['developer']
        self.assertTrue(dev_sid.startswith('codex-'))
        call = self.calls()[0]
        self.assertIn('You are the Developer', call['prompt'])     # the charter primes the first prompt
        self.assertIn('Milestone 1 of 1: Step 1', call['prompt'])
        self.assertNotIn('scout', call['prompt'].lower().split('---')[0][-400:])
        a = call['args']
        self.assertEqual(a[a.index('-s') + 1], 'workspace-write')    # a writer on the Safe policy
        self.assertEqual(a[a.index('-m') + 1], 'gpt-6.2-astra')
        self.assertIn('model_reasoning_effort=high', a)
        self.assertEqual(os.path.realpath(call['cwd']), os.path.realpath(self.work))
        rev = self.role(c, 'reviewer')
        self.assertIn('+written by codex', rev.sent[-1])             # the reviewer sees Codex's real diff
        rev.reply(fenced({'verdict': 'approve', 'summary': 'Good.', 'issues': [], 'commit_message': 'feat: step 1'}))
        self.drive(c, lambda c: c['phase'] == 'done')
        self.assertEqual(self.git_log()[0], 'feat: step 1')
        texts = [b['text'] for b in c['board']]
        self.assertIn('Developer joined (a new Codex session, gpt-6.2-astra).', texts)
        use = c['usage']['roles']['developer']
        self.assertEqual(use['out'], 300)
        detail = self.crews.summary(c)
        self.assertEqual(detail['agents'][dev_sid]['provider'], 'codex')
        self.assertEqual(detail['agents'][dev_sid]['model'], 'codex:gpt-6.2-astra')
        tr = {'options': {'lang': 'tr'}}
        self.assertEqual(crew_text.localize(tr, 'Developer joined (a new Codex session, gpt-6.2-astra).'),
                         'Geliştirici katıldı (yeni bir Codex oturumu, gpt-6.2-astra).')
        self.assertEqual(crew_text.localize(tr, 'Developer joined (a new Codex session).'),
                         'Geliştirici katıldı (yeni bir Codex oturumu).')

    def test_sandboxes_follow_the_role_and_the_policy(self):
        for policy, writer, reader in (('safe', 'workspace-write', 'read-only'),
                                       ('trusted', 'danger-full-access', 'workspace-write')):
            self.work = os.path.join(self.tmp, 'work-' + policy)
            c = self.new(policy=policy, models={'developer': 'codex:', 'reviewer': 'codex:gpt-5.5'})
            with self.crews.lock:
                dev = self.crews.role_session(c, 'developer')
                rev = self.crews.role_session(c, 'reviewer')
            self.assertEqual((dev.sandbox, rev.sandbox), (writer, reader), policy)
            self.assertIsNone(dev.codex_model)

    def test_moving_a_role_to_another_cli_starts_it_anew(self):
        c = self.new()
        with self.crews.lock:
            first = self.crews.role_session(c, 'reviewer')
            c['primed']['reviewer'] = True
        self.assertFalse(first.sid.startswith('codex-'))
        self.crews.update_options(c['id'], {'models': {'reviewer': 'codex:gpt-5.5'}})
        with self.crews.lock:
            second = self.crews.role_session(c, 'reviewer')
        self.assertTrue(second.sid.startswith('codex-'))
        self.assertTrue(first.released)                              # the old Claude Code session is let go
        self.assertFalse(c['primed']['reviewer'])                    # the new one gets the charter
        self.assertEqual(c['roles']['reviewer'], second.sid)
        self.crews.update_options(c['id'], {'models': {'reviewer': 'sonnet'}})
        with self.crews.lock:
            third = self.crews.role_session(c, 'reviewer')
        self.assertFalse(third.sid.startswith('codex-'))
        self.assertEqual(second.status, 'closed')
        self.assertEqual([p['sid'] for p in c['past']], [first.sid, second.sid])

    def test_a_logged_out_codex_blocks_the_crew_with_the_fix(self):
        os.environ['FAKE_CODEX_LOGGED_OUT'] = '1'
        c = self.new(models={'planner': 'codex:gpt-5.5'})
        self.drive(c, lambda c: c['phase'] == 'blocked')
        self.assertIn('codex login', c['reason'])
        self.assertEqual(crew_text.localize_reason(c['reason']),
                         'Codex’e giriş yapılmamış: bir terminalde `codex login` çalıştır, sonra yeniden dene')


if __name__ == '__main__':
    unittest.main()
