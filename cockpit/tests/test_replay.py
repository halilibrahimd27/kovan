"""kovan.replay: a crew gate replayed on a prepared change, with a fake claude (no real Claude call)."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kovan import crew, replay, server  # noqa: E402

PY = sys.executable

FAKE = r'''#!%s
import json, os, sys
prompt = sys.stdin.read()
with open(os.environ['FAKE_REPLAY_LOG'], 'a') as f:
    f.write(json.dumps({'args': sys.argv[1:], 'cwd': os.getcwd(), 'prompt': prompt}) + '\n')
verdict = 'changes' if 'password = ' in prompt else 'approve'
findings = [{'severity': 'high', 'file': 'app.py', 'line': 2, 'note': 'hard-coded password', 'fix': 'use a secret'}] \
    if verdict == 'changes' else []
print(json.dumps({'result': 'Read it.\n```json\n%%s\n```' %% json.dumps({'verdict': verdict, 'summary': 's',
                                                                        'findings': findings}),
                  'session_id': 'bbbbbbbb-0000-4000-8000-000000000002', 'duration_ms': 1234, 'num_turns': 3,
                  'usage': {'input_tokens': 10, 'output_tokens': 20}, 'modelUsage': {'m': {'outputTokens': 20}}}))
'''


def sh(cwd, *args):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=True).stdout


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = os.path.join(self.tmp, 'repo')
        os.makedirs(self.repo)
        sh(self.repo, 'git', 'init', '-q', '-b', 'main')
        with open(os.path.join(self.repo, 'app.py'), 'w') as f:
            f.write('def login(u):\n    return u\n')
        sh(self.repo, 'git', 'add', '-A')
        sh(self.repo, 'git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-qm', 'base')
        self.base = sh(self.repo, 'git', 'rev-parse', 'HEAD').strip()
        with open(os.path.join(self.repo, 'app.py'), 'w') as f:
            f.write('def login(u):\n    password = "hunter2"\n    return u\n')
        sh(self.repo, 'git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-qam', 'head')
        self.head = sh(self.repo, 'git', 'rev-parse', 'HEAD').strip()
        sh(self.repo, 'git', 'checkout', '-q', self.base)
        with open(os.path.join(self.tmp, 'fix.patch'), 'w') as f:
            f.write(sh(self.repo, 'git', 'diff', self.base, self.head).replace('password = "hunter2"', 'name = "x"'))
        self.cases = os.path.join(self.tmp, 'cases.jsonl')
        with open(self.cases, 'w') as f:
            f.write(json.dumps({'id': 'leak', 'repo': self.repo, 'base': self.base, 'head': self.head,
                                'title': 'Login', 'cwe': 'CWE-798'}) + '\n')
            f.write(json.dumps({'id': 'clean', 'repo': self.repo, 'base': self.base,
                                'patch': os.path.join(self.tmp, 'fix.patch')}) + '\n')
        fake = os.path.join(self.tmp, 'claude')
        with open(fake, 'w') as f:
            f.write(FAKE % PY)
        os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
        self.log = os.path.join(self.tmp, 'calls.jsonl')
        os.environ['FAKE_REPLAY_LOG'] = self.log
        self.patch = mock.patch.object(server, 'find_claude', return_value=fake)
        self.patch.start()
        self.status = sh(self.repo, 'git', 'status', '--porcelain')

    def tearDown(self):
        self.patch.stop()
        os.environ.pop('FAKE_REPLAY_LOG', None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def results(self, out):
        with open(out) as f:
            return [json.loads(line) for line in f]

    def test_the_gate_decides_on_each_change_and_the_repository_is_untouched(self):
        out = os.path.join(self.tmp, 'out', 'results.jsonl')
        scan = 'echo "scanner: 1 finding in app.py"'
        replay.main([self.cases, '--out', out, '--model', 'opus', '--effort', 'high', '--scan', scan, '--repeat', '2'])
        rows = self.results(out)
        self.assertEqual([(r['case'], r['repeat'], r['verdict'], r['blocked']) for r in rows],
                         [('leak', 0, 'changes', True), ('leak', 1, 'changes', True),
                          ('clean', 0, 'approve', False), ('clean', 1, 'approve', False)])
        self.assertEqual(rows[0]['findings'][0]['severity'], 'high')
        self.assertEqual(rows[0]['cwe'], 'CWE-798')                                 # case fields are kept
        self.assertEqual(rows[0]['config'], {'model': 'opus', 'effort': 'high', 'scan': True, 'role': 'security',
                                             'lang': 'en', 'cut_note': True})
        self.assertEqual((rows[0]['scan_code'], rows[0]['ms'], rows[0]['turns']), (0, 1234, 3))
        with open(self.log) as f:
            calls = [json.loads(line) for line in f]
        first = calls[0]
        self.assertIn('--model=opus', first['args'])
        self.assertIn('--tools=Read,Grep,Glob', first['args'])
        self.assertIn('You are the Security auditor', first['prompt'])
        self.assertIn('+    password = "••••"', first['prompt'])                     # the staged diff, masked as in a crew
        self.assertNotIn('hunter2', first['prompt'])
        self.assertIn('scanner: 1 finding in app.py', first['prompt'])               # the scan output
        self.assertIn('critical or high', first['prompt'])
        self.assertNotEqual(first['cwd'], self.repo)                                 # a throwaway worktree
        self.assertEqual(sh(self.repo, 'git', 'status', '--porcelain'), self.status)
        self.assertEqual(sh(self.repo, 'git', 'worktree', 'list').count('\n'), 1)

    def test_the_scan_cache_runs_each_scan_once(self):
        counter = os.path.join(self.tmp, 'scans.txt')
        scan = 'echo run >> %s; echo scanned' % counter
        cache = os.path.join(self.tmp, 'cache')
        for name in ('a', 'b'):
            replay.main([self.cases, '--out', os.path.join(self.tmp, name + '.jsonl'), '--scan', scan, '--scan-cache', cache])
        with open(counter) as f:
            self.assertEqual(len(f.read().split()), 2)                              # two cases, scanned once each
        self.assertEqual([r['scan_code'] for r in self.results(os.path.join(self.tmp, 'b.jsonl'))], [0, 0])

    def test_a_dry_run_writes_the_tasks_and_calls_nobody(self):
        out = os.path.join(self.tmp, 'dry', 'results.jsonl')
        replay.main([self.cases, '--out', out, '--dry', '--lang', 'tr'])
        rows = self.results(out)
        self.assertTrue(all(r['dry'] for r in rows))
        self.assertFalse(os.path.exists(self.log))
        with open(os.path.join(self.tmp, 'dry', 'leak.prompt.txt')) as f:
            self.assertIn('Güvenlik denetçisi', f.read())
        self.assertGreater(rows[0]['prompt_chars'], rows[0]['diff_chars'] > 0)
        with open(os.path.join(self.tmp, 'dry', 'leak.prompt.txt'), encoding='utf-8') as f:
            self.assertEqual(rows[0]['prompt_sha'], crew.prompt_sha(f.read()))
        self.assertEqual(rows[0]['prompts'], crew.PROMPT_VERSION)

    def test_the_prompt_version_follows_every_prompt_text(self):
        from kovan import prompts
        before = prompts._digest()
        self.assertRegex(before, r'^[0-9a-f]{12}$')
        old = prompts.CHARTERS['reviewer']
        prompts.CHARTERS['reviewer'] = old + ' '
        try:
            self.assertNotEqual(prompts._digest(), before)
        finally:
            prompts.CHARTERS['reviewer'] = old
        self.assertEqual(prompts._digest(), before)

    def test_a_case_that_cannot_be_prepared_is_recorded_as_an_error(self):
        bad = os.path.join(self.tmp, 'bad.jsonl')
        with open(bad, 'w') as f:
            f.write(json.dumps({'id': 'x', 'repo': self.repo, 'base': 'deadbeef', 'head': 'deadbeef'}) + '\n')
        out = os.path.join(self.tmp, 'bad-out.jsonl')
        replay.main([bad, '--out', out])
        self.assertIn('worktree', self.results(out)[0]['error'])


if __name__ == '__main__':
    unittest.main()
