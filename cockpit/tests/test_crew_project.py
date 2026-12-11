"""Running a crew on a real project for days: models per role, fresh sessions, usage, working hours, a scheduled start,
command patterns, the crew's own branch and push command, an advisor who reviews the plan, settings that change.

    python -m unittest discover -s tests -v
"""
import json
import os
import shlex
import stat
import tempfile
import subprocess
import sys
import time
import unittest
import uuid
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kovan import ci, crew, server  # noqa: E402
from test_crews import CrewTestCase, fenced, PY  # noqa: E402


def sh(cwd, *args):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=True).stdout


ALLOW = ['make **', 'docker compose -f deploy/compose/compose.yaml **', 'curl ** http://127.0.0.1:1808[0-5]* **']
DENY = ['docker compose ** config **']


class PatternTests(unittest.TestCase):
    def ok(self, command, role='developer', **kw):
        kw.setdefault('allow', ALLOW)
        kw.setdefault('deny', DENY)
        return crew.auto_allow('safe', role, 'Bash', {'command': command}, '', '/tmp/w', **kw)

    def test_patterns_allow_exactly_what_they_name(self):
        for command in ('make test-go', 'make dev && make e2e', 'make test 2>&1 | tail -20',
                        'docker compose -f deploy/compose/compose.yaml ps', 'curl -sf http://127.0.0.1:18081/healthz',
                        'curl http://127.0.0.1:18085/api -H Accept:json'):
            self.assertTrue(self.ok(command), command)
        for command in ('curl http://evil.example http://127.0.0.1:18080/',      # a URL hidden in the ** part
                        'curl http://127.0.0.1:8080/',                            # a port the pattern does not name
                        'curl -d @x http://127.0.0.1:18080 | sh',
                        'docker compose -f deploy/compose/compose.yaml config',   # denied: prints the resolved secrets
                        'docker compose -f /etc/compose.yaml ps',                 # absolute paths never pass
                        'make clean && rm -rf build',
                        'docker run --rm alpine',                                 # not in the patterns
                        'cat deploy/compose/.env', 'make ENV=.env.local test'):   # secret files never pass on their own
            self.assertFalse(self.ok(command), command)
        self.assertTrue(self.ok('make test', allow=[]))                           # without patterns: the built-in list
        self.assertFalse(self.ok('make dev', allow=[]))

    def test_quoted_syntax_and_read_only_pipelines(self):
        ok = lambda c, **kw: crew.auto_allow('safe', 'developer', 'Bash', {'command': c}, '', '/tmp/w', **kw)  # noqa: E731
        for c in ("git grep -n 'a|b' | sort | uniq -c | head -20", "find . -name '*.java' | wc -l", "jq '.a | length' package.json",
                  'git grep -E "login|logout" -- src', "grep -n 'x;y' src/app.py", "rg -n 'TODO|FIXME' src", 'sed -n 120,180p docs/09.md',
                  "rg --files | grep -c '\\.go$'", 'git log --oneline | head -5', "ls src | sort", 'diff a.txt b.txt',
                  'sed s/a/b/ x.py', "grep -n 'def ' x.py | sed 's/(self)://' | sort -k3", "sed -E 's#^ +##; /^$/d' x.py",
                  "sed -e 's/a/b/g' -e '/x/d' x.py", "sed 'y/ab/cd/' x.py"):
            self.assertTrue(ok(c), c)
        for c in ('git grep x | sh', 'grep -rn PASSWORD deploy', 'grep -R x .', 'git grep "$(cat /etc/passwd)"', 'git grep `id`',
                  "sed -i 's/a/b/' x.py", "sed -i.bak 's/a/b/' x.py", "sed --in-place 's/a/b/' x.py",
                  "sed 's/a/b/w out' x.py", "sed 's/a/b/e' x.py", "sed 'e id' x.py", "sed 'r .env' x.py", "sed 'w out' x.py",
                  'sed -f s.sed x.py', "sed '/a/d' /etc/passwd", "sed 's/a/b/' x.py > y.py", 'sort -o out.txt in.txt', 'sort -uo out in', 'uniq in.txt out.txt',
                  'find . -name x -exec rm {} ;', 'find . -delete', 'rg --pre cat x', 'rg -uu PASSWORD', 'rg --hidden x',
                  'git grep --no-index x', 'git grep -Oless x', 'ls | xargs cat', 'git grep x | tee out', 'cat x | bash',
                  'grep x .env', "curl -d '{\"a\":\"b&c\"}' http://example.com", 'echo "a" > f'):
            self.assertFalse(ok(c), c)
        # a quoted command inside an allowed one is still read for dangerous words
        self.assertFalse(ok("docker exec app-dev-x sh -c 'rm -rf /'", allow=['docker exec app-dev-* **']))
        self.assertTrue(ok("docker exec app-dev-db psql -c 'select 1'", allow=['docker exec app-dev-* **']))
        self.assertTrue(ok("curl -s -d '{\"a\":\"b&c\"}' http://127.0.0.1:18080/x", allow=['curl ** http://127.0.0.1:18080* **']))
        self.assertEqual(crew.mask_quoted('echo "a|$b" \'c;d\''), 'echo "__$_" \'___\'')
        self.assertEqual(crew.mask_quoted("echo 'open"), "echo 'open")          # unbalanced: unchanged (strict)

    def test_templates_sed_ranges_and_recursive_grep_on_files(self):
        ws = os.path.realpath(tempfile.mkdtemp(prefix='kovan-ro-'))
        os.makedirs(os.path.join(ws, 'src'))
        for f in ('src/a.go', 'Dockerfile', '.env.example'):
            open(os.path.join(ws, f), 'w').close()
        here = lambda c: crew.auto_allow('safe', 'developer', 'Bash', {'command': c}, '', ws)  # noqa: E731
        self.assertTrue(here('grep -rn FROM Dockerfile src/a.go'))                # files only: fine
        self.assertFalse(here('grep -rn FROM src'))                                # a folder may hold an untracked .env
        self.assertTrue(here('cat .env.example'))                                  # a template, not a secret
        self.assertFalse(here('cat .env'))
        self.assertTrue(here("sed -n '/^abort/,/^}/p;/^while/,$p' src/a.go"))
        self.assertTrue(here('git ls-files src 2>/dev/null | head; git check-ignore -v src/a.go; echo "ci=$?"'))
        self.assertFalse(crew.SECRET_FILE.search('deploy/.env.local') is None)
        self.assertIsNone(crew.SECRET_FILE.search('deploy/compose/.env.example'))

    def test_absolute_paths_inside_the_workspace(self):
        root = os.path.realpath(tempfile.mkdtemp(prefix='kovan-ws-'))
        ok = lambda c: crew.auto_allow('safe', 'developer', 'Bash', {'command': c}, '', root, ['make **'])  # noqa: E731
        self.assertTrue(ok('cd "%s" && make test' % root))
        self.assertTrue(ok('cat %s/README.md' % root))
        self.assertFalse(ok('cd /etc && ls'))
        self.assertFalse(ok('cat /etc/passwd'))
        self.assertFalse(ok('cat %s/../secret.txt' % root))
        self.assertFalse(ok('cat ~/.ssh/config'))

    def test_secret_files_web_and_globs(self):
        read = lambda p, **kw: crew.auto_allow('safe', 'developer', 'Read', {'file_path': p}, '', '/tmp/w', **kw)  # noqa: E731
        self.assertTrue(read('/tmp/w/src/app.py'))
        self.assertFalse(read('/tmp/w/deploy/compose/.env'))
        web = lambda role, **kw: crew.auto_allow('safe', role, 'WebFetch', {'url': 'https://docs.example'}, **kw)  # noqa: E731
        self.assertTrue(web('planner'))
        self.assertFalse(web('developer'))
        self.assertTrue(web('developer', web=True))
        self.assertTrue(crew.match_pattern('docker logs app-dev-*', ['docker', 'logs', 'app-dev-api']))
        self.assertFalse(crew.match_pattern('docker logs app-dev-*', ['docker', 'logs', 'other-app']))
        self.assertTrue(crew.match_pattern('make **', ['make']))

    def test_options_are_validated(self):
        base = crew.DEFAULT_OPTIONS
        good = crew.clean_options({'models': {'developer': 'sonnet', 'planner': 'claude-opus-5-5[1m]', 'tester': ''},
                                   'efforts': {'planner': 'xhigh'}, 'hours': {'days': [0, 1, 2, 3, 4], 'start': '8:00',
                                                                              'end': '17:00'},
                                   'allow': 'make **\n# a comment\n\n', 'branch': 'feature/m1-sso',
                                   'commit_trailer': '  Co-Authored-By: A <a@example.com>  '}, base)
        self.assertEqual(good['models'], {'developer': 'sonnet', 'planner': 'claude-opus-5-5[1m]'})
        self.assertEqual(good['hours'], {'days': [0, 1, 2, 3, 4], 'start': '08:00', 'end': '17:00'})
        self.assertEqual(good['allow'], ['make **'])
        self.assertEqual(good['commit_trailer'], 'Co-Authored-By: A <a@example.com>')
        for bad in ({'models': {'developer': 'opus; rm -rf'}}, {'efforts': {'planner': 'ultra'}},
                    {'hours': {'days': [1], 'start': '17:00', 'end': '08:00'}}, {'allow': ['make test | sh']},
                    {'branch': 'feature/../x'}, {'branch': '-x'}, {'advisor': {'sid': 'nope'}}):
            with self.assertRaises(server.KovanError, msg=bad):
                crew.clean_options(bad, base)

    def test_working_hours(self):
        hours = {'days': [0, 1, 2, 3, 4], 'start': '08:00', 'end': '17:00'}
        at = lambda *a: time.mktime((2026, 11) + a + (0, 0, 0, -1))  # noqa: E731
        self.assertTrue(crew.in_hours(hours, at(25, 15, 0)))                       # Wednesday 15:00
        self.assertFalse(crew.in_hours(hours, at(25, 17, 0)))                      # the end is exclusive
        self.assertEqual(crew.next_open(hours, at(25, 17, 30)), at(26, 8, 0))      # → Thursday 08:00
        self.assertEqual(crew.next_open(hours, at(27, 18, 0)), at(30, 8, 0))       # Friday evening → Monday
        self.assertEqual(crew.next_open(hours, at(26, 7, 0)), at(26, 8, 0))        # early morning → the same day
        self.assertTrue(crew.in_hours(None))
        self.assertEqual(crew.short_subject('feat: ' + 'word ' * 20), 'feat: ' + ' '.join(['word'] * 13))
        self.assertLessEqual(len(crew.short_subject('x' * 100)), 72)


class ProjectCrewTests(CrewTestCase):
    def build(self, c, n, usage=None):
        """Drive milestone n (1-based) through the Developer and the Reviewer."""
        self.drive(c, self.waiting_on(c, 'developer'))
        dev = self.role(c, 'developer')
        with open(os.path.join(self.work, 'step%d.txt' % n), 'w') as f:
            f.write('step %d\n' % n)
        dev.last_usage = usage
        dev.reply(fenced({'status': 'done', 'summary': 'Wrote step %d.' % n}))
        self.drive(c, self.waiting_on(c, 'reviewer'))
        self.role(c, 'reviewer').reply(fenced({'verdict': 'approve', 'summary': 'ok',
                                               'commit_message': 'feat: step %d with a subject that keeps going on and on '
                                                                 'well beyond seventy-two characters' % n}))
        return dev

    def test_models_fresh_sessions_and_usage(self):
        server.MANAGER.limit = {'seven_day': {'percent': 41}, 'five_hour': {'percent': 12}}
        c = self.new(models={'developer': 'sonnet', 'reviewer': 'opus'}, efforts={'developer': 'low'})
        self.drive(c, self.waiting_on(c, 'planner'))
        planner = self.role(c, 'planner')
        planner.last_usage = {'in': 10, 'out': 400, 'cache_read': 9000, 'cache_write': 2000, 'ms': 5000, 'context': 11000}
        planner.reply(fenced(self.plan(2)))
        usage = {'in': 5, 'out': 1000, 'cache_read': 50000, 'cache_write': 3000, 'ms': 60000, 'context': 53000}
        first = self.build(c, 1, usage)
        self.drive(c, self.waiting_on(c, 'planner'))
        self.assertTrue(first.released)                                           # milestone 1's Developer has left
        self.assertEqual(self.crews.role_of(first.sid)['role'], 'developer')     # … and still belongs to the crew
        self.assertTrue(self.crews.role_of(first.sid)['past'])
        server.MANAGER.limit = {'seven_day': {'percent': 44}, 'five_hour': {'percent': 20}}
        planner.reply(fenced({'action': 'continue', 'reason': 'clean'}))
        second = self.build(c, 2, usage)
        self.assertNotEqual(first.sid, second.sid)
        self.assertIn('You are the Developer', second.sent[0])                    # a fresh session gets the charter again
        self.assertIn('- Step 1 (commit ', second.sent[0])                        # … and what is already done
        self.assertIs(self.role(c, 'planner'), planner)                           # the Planner keeps its session
        self.drive(c, lambda c: c['phase'] == 'done')
        launches = {name.split(' · ')[-1]: launch for (_, name, _), launch in zip(server.MANAGER.started,
                                                                                  server.MANAGER.launches) if name}
        self.assertEqual((launches['Developer']['model'], launches['Developer']['effort']), ('sonnet', 'low'))
        self.assertEqual((launches['Planner']['model'], launches['Reviewer']['model']), (None, 'opus'))
        self.assertIn('Read(**/.env)', launches['Planner']['extra_args'][0])      # every role: no secret files
        u = self.crews.summary(c)['usage']
        self.assertEqual(u['roles']['developer']['turns'], 2)
        self.assertEqual(u['roles']['developer']['out'], 2000)
        self.assertEqual(u['planning']['out'], 400)
        self.assertEqual((u['week_start'], u['context']['developer']), (41, 53000))
        m1, m2 = c['plan']['milestones']
        # milestone 1: the Developer's turn and the Planner's replan after it
        self.assertEqual((m1['usage']['out'], m1['usage']['week_from'], m2['usage']['week_to']), (1400, 41, 44))
        subjects = self.git_log()[:2]
        self.assertTrue(all(len(s) <= 72 and s.startswith('feat: step') for s in subjects), subjects)
        self.assertIn('New milestone, fresh sessions: Developer, Reviewer.', [b['text'] for b in c['board']])

    def test_a_clean_milestone_needs_no_replan(self):
        c = self.new(replan='auto')
        self.drive(c, self.waiting_on(c, 'planner'))
        planner = self.role(c, 'planner')
        planner.reply(fenced(self.plan(3)))
        self.build(c, 1)                                                           # first attempt, approved
        self.drive(c, self.waiting_on(c, 'developer'))                            # straight to milestone 2
        self.assertEqual(len(planner.sent), 1)
        self.assertIn('Clean milestone — on to the next one without a replan.', [b['text'] for b in c['board']])
        self.drive(c, self.waiting_on(c, 'developer'))
        self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': 'two'}))
        self.drive(c, self.waiting_on(c, 'reviewer'))
        self.role(c, 'reviewer').reply(fenced({'verdict': 'changes', 'summary': 'missing test', 'issues': []}))
        self.build(c, 2)                                                           # second attempt passes …
        self.drive(c, self.waiting_on(c, 'planner'))                              # … so the Planner takes a look
        self.assertIn('Milestone “Step 2” just finished', planner.sent[-1])
        self.assertIn('Work economically', planner.sent[0])                       # every charter carries the rule

    def test_a_note_for_the_planner_gets_a_planner_turn_after_a_clean_milestone(self):
        c = self.new(replan='auto')
        self.drive(c, self.waiting_on(c, 'planner'))
        planner = self.role(c, 'planner')
        planner.reply(fenced(self.plan(3)))
        self.crews.note(c['id'], 'Add the audit-chain criterion to Step 3.', 'planner', None)
        self.build(c, 1)                                                           # clean, but a note waits …
        self.drive(c, self.waiting_on(c, 'planner'))                              # … so the Planner gets its turn
        self.assertIn('Milestone “Step 1” just finished', planner.sent[-1])
        self.assertIn('Add the audit-chain criterion to Step 3.', planner.sent[-1])
        planner.reply(fenced({'action': 'continue', 'reason': 'noted'}))
        self.build(c, 2)                                                           # nothing waits any more
        self.drive(c, self.waiting_on(c, 'developer'))
        self.assertEqual(len(planner.sent), 2)

    def test_the_advisor_applies_old_notes_to_the_current_goal(self):
        c = {'options': {'advisor': {'brief': 'Does the plan cover K0-K5?'}}}
        self.assertEqual(crew.advisor_notes(c, 'Check in particular'), '\n\nCheck in particular:\nDoes the plan cover K0-K5?')
        c['earlier'] = [{'goal': 'M1'}]
        self.assertIn('apply their intent to the current goal', crew.advisor_notes(c, 'Check in particular'))
        self.assertEqual(crew.advisor_notes({'options': {}}, 'x'), '')

    def test_without_fresh_sessions_the_developer_stays(self):
        c = self.new(fresh=False)
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(2)))
        first = self.build(c, 1)
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced({'action': 'continue', 'reason': 'clean'}))
        self.assertIs(self.build(c, 2), first)

    def test_scheduled_start_working_hours_and_idle_command(self):
        marker = os.path.join(self.tmp, 'idle.txt')
        idle = '%s -c "open(%r, \'a\').write(\'down\\n\')"' % (PY, marker)
        c = self.new(start_at=int((time.time() + 3600) * 1000), hours={'days': list(range(7)), 'start': '00:00',
                                                                         'end': '00:01'}, idle_command=idle)
        self.assertEqual((c['phase'], c['pause_kind'], c['reason']), ('paused', 'scheduled', 'scheduled start'))
        self.assertTrue(any(b['text'].startswith('The crew starts at ') for b in c['board']))
        self.crews.tick()
        self.assertEqual(c['phase'], 'paused')                                    # not yet
        self.crews.update_options(c['id'], {'start_at': 0})                       # start now instead
        self.drive(c, lambda c: c['phase'] == 'paused' and c.get('pause_kind') == 'hours')   # … but it is after hours
        self.assertIn('Start time — the crew begins.', [b['text'] for b in c['board']])
        self.assertGreater(c['resume_at'], time.time() * 1000)
        self.drive(c, lambda c: os.path.exists(marker) and any(b['text'].startswith('Ran `') for b in c['board']))
        self.assertNotIn('planner', c['roles'])                                   # no turn started after hours
        self.crews.update_options(c['id'], {'hours': None})
        self.drive(c, self.waiting_on(c, 'planner'))
        self.assertIn('Working hours — resuming.', [b['text'] for b in c['board']])
        with self.assertRaisesRegex(server.KovanError, 'cannot change'):
            self.crews.update_options(c['id'], {'branch': 'x'})
        with self.assertRaisesRegex(server.KovanError, 'already started'):
            self.crews.update_options(c['id'], {'start_at': int(time.time() * 1000) + 99999})

    def test_a_reading_from_a_window_that_has_reset_never_pauses(self):
        # 27 Nov 2026: yesterday's "5-hour window at 93%, resets at 17:40" made a crew pause and resume every second
        server.MANAGER.limit = {'five_hour': {'percent': 93, 'resets_at': time.time() - 3600},
                                'seven_day': {'percent': 8, 'resets_at': time.time() + 86400}}
        c = self.new()
        self.drive(c, self.waiting_on(c, 'planner'))
        self.assertFalse(any(b['speaker'] == 'finance' for b in c['board']))
        self.assertIsNone(server.fresh_limit(server.MANAGER.limit)['five_hour']['percent'])

    def test_a_pause_without_a_reset_time_waits_and_never_flaps(self):
        server.MANAGER.limit = {'five_hour': {'percent': 95}}
        c = self.new()
        self.drive(c, lambda c: c['phase'] == 'paused')
        self.assertGreater(c['resume_at'], (time.time() + 500) * 1000)             # looks again in ten minutes
        for _ in range(30):
            self.crews.tick()
        self.assertEqual(c['phase'], 'paused')
        self.assertEqual(sum(b['speaker'] == 'finance' for b in c['board']), 1)
        c['resume_at'] = 1                                                         # time is up: the same reading again
        for _ in range(5):
            self.crews.tick()
        finance = [b['text'] for b in c['board'] if b['speaker'] == 'finance']
        self.assertEqual(c['phase'], 'paused')
        self.assertLessEqual(len(finance), 3, finance)                             # no flood, whatever happens

    def test_weekly_limit_pauses(self):
        server.MANAGER.limit = {'seven_day': {'percent': 96, 'resets_at': time.time() + 7200}, 'five_hour': {'percent': 3}}
        c = self.new(lang='tr')
        self.drive(c, lambda c: c['phase'] == 'paused')
        self.assertEqual((c['reason'], c['pause_kind']), ('usage limit', 'quota'))
        self.assertTrue(any(b['text'].startswith('Duraklıyorum: haftalık kullanım penceresi %96 (sınır %95).')
                            for b in c['board']), [b['text'] for b in c['board']])
        self.crews.update_options(c['id'], {'weekly_pause': 100})
        self.drive(c, self.waiting_on(c, 'planner'))

    def test_a_goal_budget_pauses_before_the_next_turn_and_waits_for_you(self):
        reset = time.time() + 5 * 86400
        week = lambda pct: {'seven_day': {'percent': pct, 'resets_at': reset}, 'five_hour': {'percent': 3}}
        server.MANAGER.limit = week(40)
        c = self.new(lang='tr', budget=3)
        self.drive(c, self.waiting_on(c, 'planner'))
        server.MANAGER.limit = week(42)                                            # the Planner's turn used 2 points
        self.role(c, 'planner').reply(fenced(self.plan(2)))
        self.drive(c, self.waiting_on(c, 'developer'))
        self.assertEqual(c['usage']['goal_week'], 2)
        server.MANAGER.limit = week(44)                                            # the Developer's turn 2 more: 4 ≥ 3
        self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': 'Wrote step 1.'}))
        self.drive(c, lambda c: c['phase'] == 'paused')
        self.assertEqual((c['reason'], c['pause_kind'], c['paused_from'], c.get('resume_at')),
                         ('budget reached', None, 'building', None))
        self.assertIn('Bütçe doldu: bu hedef haftalık limitten 4 puan kullandı (bütçe 3). Bütçeyi artır ya da sürdür: 3 '
                      'puan daha açılır.', [b['text'] for b in c['board']])
        s = self.crews.summary(c)
        self.assertEqual((s['budget'], s['reason']), ({'limit': 3, 'spent': 4, 'goal': 4, 'reached': True}, 'bütçe doldu'))
        for _ in range(3):
            self.crews.tick()
        self.assertEqual(c['phase'], 'paused')                                     # it waits for you, not for a clock
        self.crews.act(c['id'], 'resume')                                          # another budget's worth, from now
        self.assertEqual((c['usage']['budget_base'], self.crews.summary(c)['budget']['spent']), (4, 0))
        self.drive(c, self.waiting_on(c, 'reviewer'))

    def test_a_raised_budget_lets_the_crew_go_on_and_a_new_goal_starts_from_zero(self):
        reset = time.time() + 5 * 86400
        server.MANAGER.limit = {'seven_day': {'percent': 10, 'resets_at': reset}, 'five_hour': {'percent': 3}}
        c = self.new(budget=2)
        self.drive(c, self.waiting_on(c, 'planner'))
        server.MANAGER.limit = {'seven_day': {'percent': 13, 'resets_at': reset}, 'five_hour': {'percent': 3}}
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, lambda c: c['phase'] == 'paused' and c['reason'] == 'budget reached')
        self.crews.update_options(c['id'], {'budget': 10})
        self.crews.act(c['id'], 'resume')
        self.assertEqual(c['usage'].get('budget_base', 0), 0)                      # raised: the same allowance goes on
        self.drive(c, self.waiting_on(c, 'developer'))
        c['phase'], c['wait'] = 'done', None
        self.crews.act(c['id'], 'next', 'The next thing.')
        self.assertEqual((c['usage']['goal_week'], c['usage']['budget_base']), (0, 0))

    def test_a_turn_across_the_weekly_reset_counts_the_new_window(self):
        old, new = time.time() + 60, time.time() + 7 * 86400
        c = self.new()
        server.MANAGER.limit = {'seven_day': {'percent': 3, 'resets_at': new}}
        self.crews.note_spend(c, {'week_at': 90, 'week_reset': old})
        self.crews.note_spend(c, {'week_at': 1, 'week_reset': new})
        self.crews.note_spend(c, {'role': 'planner'})                             # sent without a reading: not counted
        self.assertEqual(c['usage']['goal_week'], 5)

    def test_settings_change_while_running(self):
        c = self.new(lang='tr')
        self.drive(c, self.waiting_on(c, 'planner'))
        d = self.crews.update_options(c['id'], {'models': {'developer': 'sonnet'}, 'allow': ['make **'], 'check': ''})
        self.assertEqual(d['options']['models'], {'developer': 'sonnet'})
        self.assertIn('Ayarlar değişti: modeller, izinli komutlar, denetim komutu.', [b['text'] for b in c['board']])
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, self.waiting_on(c, 'developer'))
        self.assertIn('`make **`', self.role(c, 'developer').sent[-1])            # the Developer knows what runs freely
        self.assertEqual(server.MANAGER.launches[-1]['model'], 'sonnet')


class CoverageTests(unittest.TestCase):
    def test_what_a_role_read(self):
        changed = {'src/a.py': 10, 'src/b.py': 5, 'docs/x.md': 1, 'tests/test_a.py': 20}
        tools = [{'name': 'Read', 'input': {'file_path': '/w/src/a.py'}},
                 {'name': 'Bash', 'input': {'command': 'git diff --cached --stat && git diff --cached -- docs'}},
                 {'name': 'Bash', 'input': {'command': 'cd /w && sed -n 1,40p src/b.py | head'}},
                 {'name': 'Grep', 'input': {'pattern': 'x', 'path': 'tests'}}]
        self.assertEqual(crew.files_read(tools, changed, '/w'), {'src/a.py', 'docs/x.md', 'src/b.py'})
        whole = [{'name': 'Bash', 'input': {'command': 'git diff --cached | less'}}]
        self.assertEqual(crew.files_read(whole, changed, '/w'), set(changed))      # the whole staged diff
        stat = [{'name': 'Bash', 'input': {'command': 'git diff --cached --name-only'}}]
        self.assertEqual(crew.files_read(stat, changed, '/w'), set())
        cov = crew.coverage(changed, {'src/a.py', 'tests/test_a.py'})
        self.assertEqual((cov['prod'], cov['test'], cov['prod_files'], cov['unseen']), (62, 100, (1, 3), ['src/b.py', 'docs/x.md']))
        self.assertEqual(crew.shown_whole('diff --git a/a b/a\n+1\ndiff --git a/b b/b\n+2\n', False), {'a', 'b'})
        self.assertEqual(crew.shown_whole('diff --git a/a b/a\n+1\ndiff --git a/b b/b\n+2\n\n… (9 characters omitted) …\n\nz', True),
                         {'a'})


class BranchAndPushTests(CrewTestCase):
    def setUp(self):
        super().setUp()
        os.makedirs(self.work)
        sh(self.work, 'git', 'init', '-q', '-b', 'main')
        with open(os.path.join(self.work, 'README.md'), 'w') as f:
            f.write('# app\n')
        sh(self.work, 'git', 'add', '-A')
        sh(self.work, 'git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-qm', 'init')
        sh(self.work, 'git', 'remote', 'add', 'origin', 'https://git.example.edu/team/app.git')
        self.log = os.path.join(self.tmp, 'pushed.txt')
        self.push = '%s -c "import sys; open(%r, \'a\').write(sys.argv[1] + \'\\n\')" {branch}' % (PY, self.log)

    def test_own_branch_push_command_trailer_and_request_link(self):
        c = self.new(pr=True, branch='feature/m1-sso', push_command=self.push,
                     commit_trailer='Co-Authored-By: Claude <noreply@example.com>')
        self.assertEqual(c['git'], {'forge': 'gitlab', 'base': 'main', 'branch': 'feature/m1-sso', 'pr_url': None})
        self.assertEqual(sh(self.work, 'git', 'branch', '--show-current').strip(), 'feature/m1-sso')
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, self.waiting_on(c, 'developer'))
        with open(os.path.join(self.work, 'a.py'), 'w') as f:
            f.write('A = 1\n')
        self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': 'a'}))
        self.drive(c, self.waiting_on(c, 'reviewer'))
        self.role(c, 'reviewer').reply(fenced({'verdict': 'approve', 'summary': 'ok', 'commit_message': 'feat: add a',
                                               'commit_body': 'Add the constant A.'}))
        self.drive(c, lambda c: c['phase'] == 'done')
        with open(self.log) as f:
            self.assertEqual(f.read().split(), ['feature/m1-sso', 'feature/m1-sso'])   # after the commit, and at the end
        body = sh(self.work, 'git', 'log', '-1', '--format=%B').strip()
        self.assertTrue(body.startswith('feat: add a\n\nAdd the constant A.\n'), body)   # the Reviewer's English body
        self.assertTrue(body.endswith('Co-Authored-By: Claude <noreply@example.com>'))
        link = ('https://git.example.edu/team/app/-/merge_requests/new?merge_request%5Bsource_branch%5D=feature%2Fm1-sso'
                '&merge_request%5Btarget_branch%5D=main')
        self.assertEqual(c['git']['request_url'], link)
        self.assertIn('Pushed feature/m1-sso. Open the merge request when you are ready: ' + link,
                      [b['text'] for b in c['board']])

    def test_the_board_says_how_much_of_the_change_the_reviewer_saw(self):
        c = self.new(branch='feature/cov')
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, self.waiting_on(c, 'developer'))
        os.makedirs(os.path.join(self.work, 'src'))
        os.makedirs(os.path.join(self.work, 'tests'))
        for name, n in (('src/a.py', 3), ('src/b.py', 1), ('tests/test_a.py', 4)):
            with open(os.path.join(self.work, name), 'w') as f:
                f.write(''.join('x%d = %d\n' % (i, i) for i in range(n)))
        self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': 'a'}))
        self.drive(c, self.waiting_on(c, 'reviewer'))
        reviewer = self.role(c, 'reviewer')
        m = c['plan']['milestones'][0]
        self.assertEqual(m['view']['changed'], {'src/a.py': 3, 'src/b.py': 1, 'tests/test_a.py': 4})
        m['view']['whole'] = ['src/b.py']                                         # as if the task were cut after b.py
        reviewer.turn_tools = [{'name': 'Read', 'input': {'file_path': os.path.join(self.work, 'src/a.py')}},
                               {'name': 'Grep', 'input': {'pattern': 'x', 'path': 'tests'}}]
        reviewer.reply(fenced({'verdict': 'approve', 'summary': 'ok', 'commit_message': 'feat: a'}))
        self.drive(c, lambda c: 'reviewer' in (c['plan']['milestones'][0].get('coverage') or {}))
        cov = m['coverage']['reviewer']
        self.assertEqual((cov['prod'], cov['test'], cov['prod_files']), (100, 0, (2, 2)))
        self.assertIn('Reviewer saw 100% of the changed production lines (2 of 2 files), 0% of the test lines.',
                      [b['text'] for b in c['board']])

    def test_a_request_command_opens_the_merge_request_once_when_the_goal_is_done(self):
        body = os.path.join(self.tmp, 'body.txt')
        req = '%s -c "import sys; open(%r, \'w\').write(sys.stdin.read()); print(\'MR: https://git.example.edu/team/app/-/merge_requests/7\')" {branch} {base} {title}' % (PY, body)
        c = self.new(pr=True, branch='feature/m1', push_command=self.push, request_command=req)
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(2)))
        for i in range(2):
            self.drive(c, lambda c: (c.get('wait') or {}).get('role') in ('developer', 'planner'))
            if c['wait']['role'] == 'planner':
                self.role(c, 'planner').reply(fenced({'action': 'continue', 'reason': 'clean'}))
                self.drive(c, self.waiting_on(c, 'developer'))
            with open(os.path.join(self.work, 'f%d.py' % i), 'w') as f:
                f.write('A = %d\n' % i)
            self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': 's'}))
            self.drive(c, self.waiting_on(c, 'reviewer'))
            self.assertFalse(os.path.exists(body))                                  # no request per milestone
            self.role(c, 'reviewer').reply(fenced({'verdict': 'approve', 'summary': 'ok', 'commit_message': 'feat: f%d' % i}))
        self.drive(c, lambda c: c['phase'] == 'done')
        self.assertEqual(c['git']['pr_url'], 'https://git.example.edu/team/app/-/merge_requests/7')
        self.assertIn('Opened a merge request: https://git.example.edu/team/app/-/merge_requests/7', [b['text'] for b in c['board']])
        with open(body) as f:
            self.assertIn('### Milestones', f.read())

    def test_a_scheduled_crew_branches_when_it_starts(self):
        c = self.new(pr=True, branch='feature/m1-sso', push_command=self.push, start_at=int((time.time() + 3600) * 1000))
        self.assertEqual(sh(self.work, 'git', 'branch', '--show-current').strip(), 'main')     # nothing changes yet
        self.assertTrue(c['git_at_start'])
        with open(os.path.join(self.work, 'wip.txt'), 'w') as f:                                 # someone works meanwhile
            f.write('x')
        self.crews.act(c['id'], 'resume')                                                        # start now
        self.drive(c, lambda c: c['phase'] == 'blocked')
        self.assertIn('uncommitted changes', c['reason'])
        os.remove(os.path.join(self.work, 'wip.txt'))
        self.crews.act(c['id'], 'retry')
        self.drive(c, self.waiting_on(c, 'planner'))
        self.assertEqual(sh(self.work, 'git', 'branch', '--show-current').strip(), 'feature/m1-sso')
        self.assertIn('Working on the branch feature/m1-sso (from main).', [b['text'] for b in c['board']])

    def build_one(self, c, name, message):
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, self.waiting_on(c, 'developer'))
        with open(os.path.join(self.work, name), 'w') as f:
            f.write('X = 1\n')
        self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': name}))
        self.drive(c, self.waiting_on(c, 'reviewer'))
        self.role(c, 'reviewer').reply(fenced({'verdict': 'approve', 'summary': 'ok', 'commit_message': message}))
        self.drive(c, lambda c: c['phase'] == 'done')

    def test_a_finished_crew_takes_the_next_goal_on_a_new_branch(self):
        c = self.new(pr=True, branch='feature/m1', push_command=self.push)
        with self.assertRaisesRegex(server.KovanError, 'not possible'):
            self.crews.act(c['id'], 'next', 'Too early.', branch='feature/m2')        # only a finished crew
        self.build_one(c, 'a.py', 'feat: add a')
        with self.assertRaisesRegex(server.KovanError, 'describe the next goal'):
            self.crews.act(c['id'], 'next', '  ', branch='feature/m2')
        with self.assertRaisesRegex(server.KovanError, 'new branch name'):
            self.crews.act(c['id'], 'next', 'Build the second thing.')
        with self.assertRaisesRegex(server.KovanError, 'must differ'):
            self.crews.act(c['id'], 'next', 'Build the second thing.', branch='feature/m1')     # still on it
        self.assertEqual((c['phase'], c['goal'], c.get('earlier')), ('done', 'Build a tiny thing.', None))   # nothing changed
        sh(self.work, 'git', 'checkout', '-q', 'main')                              # you merged it and updated the base
        sh(self.work, 'git', 'merge', '-q', '--ff-only', 'feature/m1')
        planner = self.role(c, 'planner')
        d = self.crews.act(c['id'], 'next', 'Build the second thing.', branch='feature/m2', name='Whole project')
        self.assertEqual((d['name'], d['phase'], d['goal']), ('Whole project', 'planning', 'Build the second thing.'))
        self.assertEqual([(x['goal'], x['branch']) for x in d['earlier']], [('Build a tiny thing.', 'feature/m1')])
        self.assertEqual(c['earlier'][0]['milestones'], [{'title': 'Step 1', 'status': 'done'}])
        self.assertEqual(sh(self.work, 'git', 'branch', '--show-current').strip(), 'main')     # the branch comes at the start
        self.build_one(c, 'b.py', 'feat: add b')
        self.assertIs(self.role(c, 'planner'), planner)                             # same crew, same roles
        self.assertIn('Build the second thing.', planner.sent[-1])
        self.assertIn('already finished 1 earlier goal(s)', planner.sent[-1])
        self.assertEqual(c['git']['branch'], 'feature/m2')
        self.assertEqual(c['git']['base'], 'main')
        self.assertEqual(sh(self.work, 'git', 'branch', '--show-current').strip(), 'feature/m2')
        self.assertEqual(sh(self.work, 'git', 'log', '--format=%s', '-2').split('\n')[:2], ['feat: add b', 'feat: add a'])
        with open(self.log) as f:
            self.assertEqual(f.read().split()[-1], 'feature/m2')
        self.assertIn('Working on the branch feature/m2 (from main).', [b['text'] for b in c['board']])

    def test_branch_rules_and_links(self):
        sh(self.work, 'git', 'branch', 'feature/taken')
        with self.assertRaisesRegex(server.KovanError, 'already exists'):
            self.new(branch='feature/taken')
        with self.assertRaisesRegex(server.KovanError, 'differ'):
            self.new(branch='main')
        self.assertEqual(ci.request_link(self.work, {'branch': 'kovan/x', 'base': 'main'}),
                         'https://git.example.edu/team/app/-/merge_requests/new?merge_request%5Bsource_branch%5D=kovan%2Fx'
                         '&merge_request%5Btarget_branch%5D=main')
        sh(self.work, 'git', 'remote', 'set-url', 'origin', 'git@github.com:example/app.git')
        self.assertEqual(ci.request_link(self.work, {'branch': 'b', 'base': 'main'}),
                         'https://github.com/example/app/compare/main...b?expand=1')

    def test_unpushed_commits_are_pushed_again_and_two_failures_ask_for_you(self):
        offline = os.path.join(self.tmp, 'offline')
        open(offline, 'w').close()
        push = ('%s -c "import os, sys; os.path.exists(%r) and sys.exit(\'bundle could not be placed\'); '
                'open(%r, \'a\').write(sys.argv[1] + \'\\n\')" {branch}' % (PY, offline, self.log))
        c = self.new(pr=True, branch='feature/m2', push_command=push, replan='auto')
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(3)))
        for n in (1, 2):
            self.drive(c, self.waiting_on(c, 'developer'))
            with open(os.path.join(self.work, 'f%d.py' % n), 'w') as f:
                f.write('N = %d\n' % n)
            self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': str(n)}))
            self.drive(c, self.waiting_on(c, 'reviewer'))
            self.role(c, 'reviewer').reply(fenced({'verdict': 'approve', 'summary': 'ok', 'commit_message': 'feat: f%d' % n}))
            self.drive(c, lambda c: c['plan']['milestones'][n - 1]['status'] == 'done')
            self.assertEqual(c['git']['unpushed'], n)                             # the crew goes on, the count grows
            self.assertEqual(bool(c.get('alert')), n == 2)                        # … and the second one asks for you
        texts = [b['text'] for b in c['board']]
        warning = ('2 milestones in a row could not be pushed (bundle could not be placed). The commits are safe in the '
                   'local branch feature/m2; kovan tries again when the crew pauses and when a shift starts.')
        self.assertIn(warning, texts)
        self.assertEqual([b['kind'] for b in c['board'] if b['text'] == warning], ['attention'])
        self.assertEqual(c['alert']['title'], '⬢ Test crew · commits are not reaching the server')
        self.crews.retry_push(c, 'as the crew pauses')                            # still offline
        self.drive(c, lambda c: any(b['text'].startswith('Push retried (as the crew pauses) and failed again: bundle')
                                    for b in c['board']))
        os.remove(offline)                                                         # back online
        self.crews.retry_push(c, 'at the start of the shift')
        self.drive(c, lambda c: not c['git']['unpushed'])
        self.assertIn('Pushed feature/m2 — the commits of 2 milestone(s) that had not reached the server are there now.',
                      [b['text'] for b in c['board']])
        with open(self.log) as f:
            self.assertEqual(f.read().split(), ['feature/m2'])
        self.crews.retry_push(c, 'as the crew pauses')                            # nothing waits: no push
        time.sleep(0.2)
        with open(self.log) as f:
            self.assertEqual(f.read().split(), ['feature/m2'])

    def test_the_goal_push_carries_the_waiting_commits_too(self):
        push = '%s -c "import sys; open(%r, \'a\').write(sys.argv[1] + \'\\n\')" {branch}' % (PY, self.log)
        c = self.new(pr=True, branch='feature/m2', push_command=push)
        c['git'].update(unpushed=2, push_error='offline')
        self.crews.do_pr(c, None)
        self.assertEqual((c['git']['unpushed'], c['git']['push_error']), (0, None))
        with open(self.log) as f:
            self.assertEqual(f.read().split(), ['feature/m2'])

    def test_a_failing_push_command_is_reported(self):
        ok, err = ci.push(self.work, {'branch': 'b'}, '%s -c "import sys; print(\'hook: subject too long\'); sys.exit(1)"' % PY)
        self.assertEqual((ok, err), (False, 'hook: subject too long'))


FAKE_CLAUDE = r'''#!%s
import json, os, sys
with open(os.environ['FAKE_ADVISOR_LOG'], 'w') as f:
    json.dump({'args': sys.argv[1:], 'stdin': sys.stdin.read(), 'cwd': os.getcwd(),
               'env': sorted(k for k in os.environ if k.startswith(('CLAUDE_CODE_SESSION', 'KOVAN')))}, f)
print(json.dumps({'result': os.environ.get('FAKE_ADVISOR_RESULT') or 'K1 should come before K2; otherwise fine.',
                  'session_id': 'aaaaaaaa-0000-4000-8000-000000000001'}))
'''


class AdvisorTests(CrewTestCase):
    def setUp(self):
        super().setUp()
        self.sid = str(uuid.uuid4())
        self.advisor_dir = os.path.join(self.tmp, 'advisor-home')
        os.makedirs(self.advisor_dir)
        server.STORE.transcripts = {self.sid: mock.Mock(directory=self.advisor_dir)}
        self.fake = os.path.join(self.tmp, 'claude')
        with open(self.fake, 'w') as f:
            f.write(FAKE_CLAUDE % PY)
        os.chmod(self.fake, os.stat(self.fake).st_mode | stat.S_IEXEC)
        self.log = os.path.join(self.tmp, 'advisor.json')
        os.environ['FAKE_ADVISOR_LOG'] = self.log
        self.patch = mock.patch.object(server, 'find_claude', return_value=self.fake)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        os.environ.pop('FAKE_ADVISOR_LOG', None)
        os.environ.pop('FAKE_ADVISOR_RESULT', None)
        super().tearDown()

    def test_the_advisor_reviews_the_plan_once_before_you_approve(self):
        c = self.new(plan_approval=True, lang='tr',
                     advisor={'sid': self.sid, 'name': 'ZT', 'model': 'claude-opus-5-5[1m]', 'effort': 'xhigh'})
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(2)))
        self.drive(c, lambda c: c['phase'] == 'plan_review' and c['reason'] == 'approve the plan')
        board = c['board']
        advice = [b for b in board if b['speaker'] == 'advisor']
        self.assertEqual([b['text'] for b in advice], ['K1 should come before K2; otherwise fine.'])
        texts = [b['text'] for b in board]
        self.assertIn('Planı onaylamadan önce ZT gözden geçiriyor.', texts)
        self.assertLess(texts.index('K1 should come before K2; otherwise fine.'),
                        max(i for i, t in enumerate(texts) if t.startswith('Planın onayını bekliyorum.')))
        with open(self.log) as f:
            call = json.load(f)
        for arg in ('--resume=' + self.sid, '--fork-session', '--tools=Read,Grep,Glob', '--model=claude-opus-5-5[1m]',
                    '--effort=xhigh'):
            self.assertIn(arg, call['args'])
        self.assertEqual(os.path.realpath(call['cwd']), os.path.realpath(self.advisor_dir))   # where its transcript lives
        self.assertIn('Step 2', call['stdin'])
        self.assertIn('in Turkish', call['stdin'])
        self.assertEqual(self.crews.role_of('aaaaaaaa-0000-4000-8000-000000000001')['role'], 'advisor')
        os.remove(self.log)
        self.crews.act(c['id'], 'revise', 'smaller')                              # a revised plan goes straight to you
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, lambda c: c['phase'] == 'plan_review' and c['reason'] == 'approve the plan')
        self.assertFalse(os.path.exists(self.log))

    def test_a_fresh_advisor_reads_the_project_with_your_brief_and_files(self):
        note = os.path.join(self.tmp, 'project-note.md')
        with open(note, 'w') as f:
            f.write('Decisions: the realm is code. password=hunter2\n')
        c = self.new(plan_approval=True, advisor={'sid': '', 'name': 'Reviewer of plans', 'model': 'opus', 'effort': 'xhigh',
                                                  'brief': 'Does the plan cover K0-K5?', 'files': [note]})
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, lambda c: c['phase'] == 'plan_review' and c['reason'] == 'approve the plan')
        with open(self.log) as f:
            call = json.load(f)
        self.assertNotIn('--fork-session', call['args'])
        self.assertFalse(any(a.startswith('--resume') for a in call['args']))
        self.assertEqual(os.path.realpath(call['cwd']), os.path.realpath(self.work))       # reads the project itself
        self.assertIn('Does the plan cover K0-K5?', call['stdin'])
        self.assertIn('Decisions: the realm is code.', call['stdin'])
        self.assertNotIn('hunter2', call['stdin'])                                          # masked
        self.assertIn('K1 should come before K2; otherwise fine.', [b['text'] for b in c['board']])
        with self.assertRaisesRegex(server.KovanError, 'advisor file not found'):
            crew.clean_options({'advisor': {'files': ['/nonexistent/x.md']}}, crew.DEFAULT_OPTIONS)

    def verdict(self, verdict, changes=()):
        os.environ['FAKE_ADVISOR_RESULT'] = 'Review done.\n\n```json\n%s\n```' % json.dumps({'verdict': verdict, 'changes': list(changes)})

    def test_the_advisor_approves_and_the_crew_starts_by_itself(self):
        self.verdict('changes', ['Put the Keycloak spike first'])
        c = self.new(plan_approval=True, approver='advisor', advisor={'sid': '', 'name': 'PM'})
        self.drive(c, self.waiting_on(c, 'planner'))
        planner = self.role(c, 'planner')
        planner.reply(fenced(self.plan(2)))
        self.drive(c, lambda c: c['phase'] == 'planning' and (c.get('wait') or {}).get('role') == 'planner')
        self.assertIn('- Put the Keycloak spike first', planner.sent[-1])           # the Planner revises with the changes
        with open(self.log) as f:
            self.assertIn('"verdict": "approve" | "changes"', json.load(f)['stdin'])
        self.verdict('approve')
        planner.reply(fenced(self.plan(2)))
        self.drive(c, self.waiting_on(c, 'developer'))                             # nobody clicked anything
        texts = [b['text'] for b in c['board']]
        self.assertIn('The advisor asks for changes; the Planner revises the plan (round 1 of 3).', texts)
        self.assertIn('The advisor approved the plan — the crew begins.', texts)
        self.assertNotIn('approve the plan', [c.get('reason')])

    def test_after_the_last_round_or_without_a_verdict_the_plan_waits_for_you(self):
        self.verdict('changes', ['More tests'])
        c = self.new(plan_approval=True, approver='advisor', advisor={'sid': '', 'name': 'PM'})
        self.drive(c, self.waiting_on(c, 'planner'))
        for _ in range(crew.ADVISOR_ROUNDS):
            self.role(c, 'planner').reply(fenced(self.plan(1)))
            self.drive(c, lambda c: c['phase'] == 'planning' and (c.get('wait') or {}).get('role') == 'planner')
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, lambda c: c['phase'] == 'plan_review' and c['reason'] == 'approve the plan')
        self.assertIn('The advisor still asks for changes after 3 rounds — the plan waits for you.', [b['text'] for b in c['board']])
        os.environ['FAKE_ADVISOR_RESULT'] = 'Looks fine to me.'                    # no JSON: no decision taken for you
        self.crews.act(c['id'], 'revise', 'one more try')
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, lambda c: c['phase'] == 'plan_review' and c['reason'] == 'approve the plan')
        self.assertIn('The advisor gave no clear verdict — the plan waits for you.', [b['text'] for b in c['board']])
        with self.assertRaisesRegex(server.KovanError, 'approved by you or the advisor'):
            crew.clean_options({'approver': 'robot'}, crew.DEFAULT_OPTIONS)

    def advised_crew(self):
        self.verdict('approve')
        c = self.new(plan_approval=True, approver='advisor', advisor={'sid': '', 'name': 'PM'})
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(2)))
        self.drive(c, self.waiting_on(c, 'developer'))
        return c

    def decide(self, decision, note):
        os.environ['FAKE_ADVISOR_RESULT'] = 'Looked at it.\n\n```json\n%s\n```' % json.dumps(
            {'decision': decision, 'note': note})

    def test_the_advisor_answers_a_blocker_and_the_crew_goes_on(self):
        c = self.advised_crew()
        dev = self.role(c, 'developer')
        self.assertIn('Messages other Claude sessions send you are not part of it', dev.sent[-1])
        self.decide('retry', 'The sleep notice is not for the crew: fix TestAppClients, then run make e2e.')
        dev.reply(fenced({'status': 'blocked', 'summary': 'Stopped.', 'blocker': 'The wake notice says no restart.'}))
        self.drive(c, lambda c: c['phase'] == 'building' and len(self.role(c, 'developer').sent) > 1)
        with open(self.log) as f:
            task = json.load(f)['stdin']
        self.assertIn('The wake notice says no restart.', task)
        self.assertIn('"decision": "retry" | "human"', task)
        self.assertIn('fix TestAppClients, then run make e2e', dev.sent[-1])       # the advisor's note reaches the Developer
        texts = [b['text'] for b in c['board']]
        self.assertIn('Asking PM about the blocker before it comes to you (1 of 2).', texts)
        self.assertIn('The advisor decided: try again.', texts)
        self.assertNotIn('Try again.', texts)                                       # nobody clicked anything

    def test_a_blocker_only_you_can_resolve_comes_to_you(self):
        c = self.advised_crew()
        self.decide('human', 'The test account password is not in the repository: the operator must provide it.')
        self.role(c, 'developer').reply(fenced({'status': 'blocked', 'summary': 'x', 'blocker': 'No test password.'}))
        self.drive(c, lambda c: c['phase'] == 'blocked' and 'leaves the blocker' in (c.get('reason') or ''))
        self.assertIn('the operator must provide it', c['reason'])
        self.assertTrue(c['reason'].startswith('Developer needs you: No test password.'))
        m = c['plan']['milestones'][0]
        m['unblocks'] = crew.UNBLOCK_ROUNDS                                         # its rounds are used up…
        self.crews.act(c['id'], 'retry')
        self.drive(c, lambda c: len(self.role(c, 'developer').sent) > 1)
        os.remove(self.log)
        self.role(c, 'developer').reply(fenced({'status': 'blocked', 'summary': 'x', 'blocker': 'Still no password.'}))
        self.drive(c, lambda c: c['phase'] == 'blocked' and c['id'] not in self.crews.busy and not c.get('unblock'))
        self.assertFalse(os.path.exists(self.log))                                 # …so it comes to you directly
        self.assertEqual(c['reason'], 'Developer needs you: Still no password.')
        you_approve = {'id': 'x', 'options': {'approver': 'you', 'advisor': {'sid': '', 'name': 'PM'}}}
        self.assertFalse(self.crews.advisor_unblocks(you_approve, {'id': 'm'}, 'b'))    # you approve: blockers too

    def finished_crew(self, **opts):
        self.verdict('approve')
        c = self.new(plan_approval=True, approver='advisor', advisor={'sid': '', 'name': 'PM'}, **opts)
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, self.waiting_on(c, 'developer'))
        self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': 'ok'}))
        self.drive(c, self.waiting_on(c, 'reviewer'))
        self.role(c, 'reviewer').reply(fenced({'verdict': 'approve', 'summary': 'ok', 'commit_message': 'feat: a'}))
        self.drive(c, lambda c: c['phase'] == 'done' and c['id'] not in self.crews.busy)
        return c

    def test_with_auto_next_the_advisor_starts_the_next_goal_from_the_roadmap(self):
        c = self.finished_crew()
        self.assertEqual(c['phase'], 'done')                                        # auto_next off: it waits for you
        os.environ['FAKE_ADVISOR_RESULT'] = 'Roadmap read.\n```json\n%s\n```' % json.dumps(
            {'next': True, 'goal': 'M2: the second package from docs/09.', 'branch': 'kovan/m2', 'reason': 'next in docs/09'})
        self.crews.update_options(c['id'], {'auto_next': True})
        self.drive(c, self.waiting_on(c, 'planner'))
        self.assertEqual(c['goal'], 'M2: the second package from docs/09.')
        with open(self.log) as f:
            task = json.load(f)['stdin']
        self.assertIn('"next": true | false', task)
        self.assertIn('Build a tiny thing.', task)                                  # the goal it finished
        self.assertTrue(any(b['speaker'] == 'advisor' and b['kind'] == 'goal' for b in c['board']))
        self.assertIn('M2: the second package from docs/09.', self.role(c, 'planner').sent[-1])

    def test_the_advisor_may_leave_the_next_goal_to_you_and_is_asked_once(self):
        c = self.finished_crew(auto_next=True, hours={'days': list(range(7)), 'start': '00:00', 'end': '23:59'})
        os.environ['FAKE_ADVISOR_RESULT'] = 'Read.\n```json\n{"next": false, "reason": "M2 needs the owner to merge M1"}\n```'
        self.drive(c, lambda c: any('leaves the next goal to you' in b['text'] for b in c['board']))
        self.assertEqual(c['phase'], 'done')
        n = sum('leaves the next goal to you' in b['text'] for b in c['board'])
        for _ in range(5):
            self.crews.tick()
        self.assertEqual(sum('leaves the next goal to you' in b['text'] for b in c['board']), n)   # once per goal

    def test_the_next_goal_waits_for_the_working_hours(self):
        c = self.finished_crew()
        today = time.localtime().tm_wday
        self.crews.update_options(c['id'], {'auto_next': True, 'hours': {
            'days': [d for d in range(7) if d != today], 'start': '00:00', 'end': '23:59'}})
        for _ in range(5):
            self.crews.tick()
        self.assertEqual(c['phase'], 'done')
        self.assertNotIn('next_asked', c)

    def test_an_unreachable_advisor_does_not_hold_up_the_plan(self):
        server.STORE.transcripts = {}
        c = self.new(plan_approval=True, advisor={'sid': self.sid, 'name': 'ZT'})
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, lambda c: c['phase'] == 'plan_review' and c['reason'] == 'approve the plan')
        self.assertTrue(any(b['text'].startswith('The advisor could not review the plan: ') for b in c['board']))
        self.crews.act(c['id'], 'approve')
        self.drive(c, self.waiting_on(c, 'developer'))


if __name__ == '__main__':
    unittest.main()


class ProposalTests(CrewTestCase):
    """The general manager's proposal for a new goal and the price of a plan."""

    def test_the_goal_s_words_pick_the_crew(self):
        for goal, want in (('Login sayfasındaki HATA düzeltilsin', ('bugfix', 'hata')),
                           ('ARIZA kaydı ekranı', ('bugfix', 'arıza')),
                           ('Mevcut kodun güvenlik denetimi', ('audit', 'denetim')),
                           ('Add OAuth sign in to the admin panel', ('secure', 'oauth')),
                           ('Kullanıcı yetkilendirme modülü', ('secure', 'yetki')),
                           ('Kurum için oda rezervasyon sistemi', ('feature', '')),
                           ('a debug panel and a prefix tree', ('feature', ''))):   # words match at a word's start
            self.assertEqual(crew.suggest_template(goal), want, goal)

    def plan(self, c, done, left=0):
        ms = [{'id': 'm%d' % i, 'title': 'M%d' % i, 'status': 'done', 'attempts': 1,
               'usage': {'five_used': f, 'week_from': 40 + i, 'week_to': 40 + i + w}} for i, (f, w) in enumerate(done)]
        ms += [{'id': 'n%d' % i, 'title': 'N%d' % i, 'status': 'pending', 'attempts': 0, 'usage': {}} for i in range(left)]
        c['plan'] = {'milestones': ms}

    def test_a_plan_is_priced_from_finished_milestones(self):
        old = self.crews.create('Old crew', 'Build a tiny thing.', '', 'goal', os.path.join(self.tmp, 'old'), {'scout': False})
        c = self.new()
        self.assertIsNone(self.crews.estimate(c))                          # no plan, no history
        self.plan(c, [], left=6)
        self.assertIsNone(self.crews.estimate(c))                          # a plan, but nothing finished anywhere
        self.plan(old, [(30, 3), (40, 4), (20, 2)])
        self.assertEqual(self.crews.estimate(c), {'milestones': 6, 'per_milestone': 30, 'windows': 1.8, 'basis': 3,
                                                  'week': 18, 'own': False})
        self.plan(c, [(10, 1), (10, 1), (12, 1)], left=2)                   # its own three finished milestones decide
        self.assertEqual(self.crews.estimate(c), {'milestones': 2, 'per_milestone': 10, 'windows': 0.2, 'basis': 3,
                                                  'week': 2, 'own': True})
        self.plan(c, [(10, 1)] * 3)
        self.assertIsNone(self.crews.estimate(c))                          # nothing left to do
        self.assertIn('estimate', self.crews.summary(old))

    def test_the_proposal_names_the_crew_and_prices_a_typical_plan(self):
        self.plan(self.new(), [(30, 3), (40, 4), (20, 2)])
        s = self.crews.suggest('Ödeme sayfası çöküyor', 'tr')
        self.assertEqual((s['template'], s['word'], s['tester']), ('bugfix', 'çök', True))
        self.assertEqual(s['team'], ['Planlayıcı', 'Geliştirici', 'İnceleyici', 'Testçi'])
        self.assertEqual(s['estimate']['milestones'], crew.TYPICAL_MILESTONES['bugfix'])
        s = self.crews.suggest('Add OAuth sign in', 'en')
        self.assertEqual(s['team'], ['Planner', 'Developer', 'Reviewer', 'Security auditor'])
        self.assertEqual(s['title'], 'Secure feature crew')


class LeanCrewTests(CrewTestCase):
    """Keeping the roles lean: context ceiling, cache and output settings, the scout's brief, the read guard, the
    usage pause in the middle of a turn, and each milestone's share of the 5-hour window."""

    def to_developer(self, c, n=2):
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(n)))
        self.drive(c, self.waiting_on(c, 'developer'))
        return self.role(c, 'developer')

    def launch_of(self, title):
        for (_, name, _), launch in zip(server.MANAGER.started, server.MANAGER.launches):
            if name and name.endswith(' · ' + title):
                return launch
        self.fail('no %s launch' % title)

    def settings(self, launch):
        arg = [a for a in launch['extra_args'] if a.startswith('--settings=')]
        self.assertEqual(len(arg), 1)
        return json.loads(arg[0][len('--settings='):])

    def test_the_batching_reminder_is_a_hook_on_reads(self):
        c = self.new(batch_nudge=True)
        self.to_developer(c)
        hook = self.settings(self.launch_of('Developer'))['hooks']['PostToolUse'][0]
        self.assertEqual(hook['matcher'], 'Read|Grep|Glob|Bash')
        self.assertIn('tripguard.py', hook['hooks'][0]['command'])
        self.assertTrue(os.path.isfile(shlex.split(hook['hooks'][0]['command'])[1]))
        self.assertIn('batch_nudge', crew.EDITABLE_OPTIONS)

    def tools_of(self, launch):
        arg = [a for a in launch['extra_args'] if a.startswith('--tools=')]
        return arg[0][len('--tools='):].split(',') if arg else None

    def test_each_role_starts_with_only_the_tools_its_job_needs(self):
        c = self.new(scout=True, tester=True)
        self.assertTrue(c['options']['lean_tools'])
        self.to_developer(c)
        dev = self.launch_of('Developer')
        self.assertIn('--strict-mcp-config', dev['extra_args'])        # none of the user's MCP servers
        self.assertEqual(self.tools_of(dev), ['Read', 'Grep', 'Glob', 'Bash', 'Monitor', 'TaskStop', 'Edit', 'Write',
                                              'NotebookEdit', 'Agent'])
        planner = self.tools_of(self.launch_of('Planner'))
        self.assertEqual(planner[-2:], ['WebSearch', 'WebFetch'])
        self.assertNotIn('Edit', planner)
        self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': 'ok'}))
        self.drive(c, self.waiting_on(c, 'tester'))
        self.assertIn('Write', self.tools_of(self.launch_of('Tester')))        # the Tester adds tests
        self.assertNotIn('Agent', self.tools_of(self.launch_of('Tester')))
        self.role(c, 'tester').reply(fenced({'status': 'pass', 'summary': 'ok'}))
        self.drive(c, self.waiting_on(c, 'reviewer'))
        self.assertEqual(self.tools_of(self.launch_of('Reviewer')), list(crew.LEAN_TOOLS))
        self.assertIn('lean_tools', crew.EDITABLE_OPTIONS)
        c['options']['web'] = True
        self.assertEqual(crew.role_tools(c, 'reviewer')[-2:], ['WebSearch', 'WebFetch'])

    def test_a_crew_from_before_keeps_the_full_tool_set(self):
        c = self.new(scout=True)
        del c['options']['lean_tools']                    # as a crew saved by an earlier kovan
        self.to_developer(c)
        dev = self.launch_of('Developer')
        self.assertIsNone(self.tools_of(dev))
        self.assertNotIn('--strict-mcp-config', dev['extra_args'])
        self.assertIsNone(crew.role_tools(c, 'scout'))

    def test_a_long_run_of_the_developer_s_searches_goes_to_the_scout(self):
        c = self.new(scout=True, tester=True)
        self.assertTrue(c['options']['scout_first'])
        dev = self.to_developer(c)
        hooks = self.settings(self.launch_of('Developer'))['hooks']['PreToolUse']
        self.assertIn('readguard.py', hooks[0]['hooks'][0]['command'])
        guard = [h for h in hooks if 'scoutguard.py' in h['hooks'][0]['command']]
        self.assertEqual([h['matcher'] for h in guard], ['Bash|Grep|Glob'])
        self.assertTrue(os.path.isfile(shlex.split(guard[0]['hooks'][0]['command'])[1]))
        self.assertIn('Explore through the scout', dev.sent[0])                 # the charter says why
        self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': 'ok'}))
        self.drive(c, self.waiting_on(c, 'tester'))
        self.assertNotIn('scoutguard.py', json.dumps(self.settings(self.launch_of('Tester'))))
        self.assertIn('scout_first', crew.EDITABLE_OPTIONS)
        self.assertNotIn('scoutguard.py', crew.role_settings(c))                 # the scout's own session
        c['options']['scout'] = False                                             # no scout: nothing to turn to
        self.assertNotIn('scoutguard.py', crew.role_settings(c, 'developer'))
        self.assertNotIn('Explore through the scout', crew.charter(c, 'developer'))

    def test_an_answer_held_for_the_scout_is_taken_once_final(self):
        c = self.new(scout=True, tester=True)
        dev = self.to_developer(c)
        dev.reply(fenced({'status': 'pending', 'summary': 'waiting for the scout'}))
        dev.status, held = 'working', [False]          # the scout it asked without waiting still runs
        dev.held_too_long = lambda: held[0]
        for _ in range(3):
            self.crews.tick()
        self.assertEqual((c['wait'] or {}).get('role'), 'developer')
        held[0] = True                                  # no report followed: kovan takes the answer as it is
        self.drive(c, lambda _: (c.get('wait') or {}).get('role') != 'developer')

    def test_a_crew_from_before_keeps_searching_itself(self):
        c = self.new(scout=True)
        del c['options']['scout_first']                   # as a crew saved by an earlier kovan
        dev = self.to_developer(c)
        self.assertNotIn('scoutguard.py', json.dumps(self.settings(self.launch_of('Developer'))))
        self.assertIn('subagent_type "scout"', dev.sent[0])
        self.assertNotIn('Explore through the scout', dev.sent[0])

    def test_roles_start_lean_and_the_developer_gets_the_scout(self):
        c = self.new(scout=True, tester=True)
        dev = self.to_developer(c)
        st = self.settings(self.launch_of('Developer'))
        self.assertEqual((st['autoCompactWindow'], st['promptCacheTtl'], st['bashOutputMaxChars']), (200000, '5m', 12000))
        hook = st['hooks']['PreToolUse'][0]
        self.assertEqual(hook['matcher'], 'Read')
        self.assertIn('readguard.py', hook['hooks'][0]['command'])
        self.assertNotIn('PostToolUse', st['hooks'])             # the batching reminder is off unless asked for
        agents = [a for a in self.launch_of('Developer')['extra_args'] if a.startswith('--agents=')]
        scout = json.loads(agents[0][len('--agents='):])['scout']
        self.assertEqual((scout['model'], scout['tools']), ('sonnet', ['Read', 'Grep', 'Glob']))
        self.assertIn('subagent_type "scout"', dev.sent[0])                       # the charter tells it so
        # the brief: one scout turn before the milestone, in the Developer's task, on the board, in the usage
        self.assertEqual(len(self.scout_calls), 1)
        self.assertIn('Milestone 1 of 2: Step 1', self.scout_calls[0])
        self.assertIn('<brief>\nBrief: the code lives in app.py.\n</brief>', dev.sent[0])
        self.assertIn(('scout', 'brief', 'developer'), [(b['speaker'], b['kind'], b['to']) for b in c['board']])
        self.assertEqual(self.crews.summary(c)['usage']['roles']['scout']['out'], 20)
        self.assertEqual(c['plan']['milestones'][0]['scout'], 'done')
        dev.reply(fenced({'status': 'done', 'summary': 'ok'}))
        self.drive(c, self.waiting_on(c, 'tester'))
        tester = self.launch_of('Tester')
        self.assertEqual(self.settings(tester)['autoCompactWindow'], 200000)
        self.assertFalse([a for a in tester['extra_args'] if a.startswith('--agents=')])   # only writers get the scout
        self.assertNotIn('subagent_type "scout"', self.role(c, 'tester').sent[0])

    def test_without_the_scout_and_with_claude_codes_own_window(self):
        c = self.new(scout=False, context_window=0)
        dev = self.to_developer(c)
        launch = self.launch_of('Developer')
        self.assertNotIn('autoCompactWindow', self.settings(launch))
        self.assertFalse([a for a in launch['extra_args'] if a.startswith('--agents=')])
        self.assertEqual(self.scout_calls, [])
        self.assertNotIn('<brief>', dev.sent[0])
        self.assertNotIn('subagent_type "scout"', dev.sent[0])

    def test_a_failed_scout_does_not_stop_the_milestone(self):
        crew.scout_run = lambda c, p: (None, None, None, 'no answer (TimeoutExpired)')
        c = self.new(scout=True)
        dev = self.to_developer(c)
        self.assertNotIn('<brief>', dev.sent[0])
        self.assertEqual(c['plan']['milestones'][0]['scout'], 'failed')
        self.assertIn('The scout could not prepare a brief (no answer (TimeoutExpired)); the Developer reads the project '
                      'itself.', [b['text'] for b in c['board']])

    def test_the_options(self):
        base = crew.DEFAULT_OPTIONS
        self.assertEqual(crew.clean_options({'context_window': 50000}, base)['context_window'], 100000)
        self.assertEqual(crew.clean_options({'context_window': 5000000}, base)['context_window'], 1000000)
        self.assertEqual(crew.clean_options({'context_window': 0}, base)['context_window'], 0)
        self.assertEqual(crew.clean_options({'scout_model': ' opus '}, base)['scout_model'], 'opus')
        with self.assertRaises(server.KovanError):
            crew.clean_options({'scout_model': 'opus; rm -rf /'}, base)
        with self.assertRaises(server.KovanError):
            crew.clean_options({'context_window': 'auto'}, base)
        old = dict(base)                    # a crew from before these options keeps working
        for k in ('context_window', 'scout', 'scout_model'):
            old.pop(k)
        self.assertIn('"autoCompactWindow":200000', crew.role_settings({'options': old}))
        self.assertTrue({'context_window', 'scout', 'scout_model'} <= crew.EDITABLE_OPTIONS)

    def test_a_usage_limit_at_the_end_of_a_turn_pauses_and_the_same_session_continues(self):
        c = self.new()
        dev = self.to_developer(c)
        dev.reply("You've hit your 5-hour limit · resets 1pm (Europe/Istanbul)")
        self.drive(c, lambda c: c['phase'] == 'paused')
        self.assertEqual((c['reason'], c['pause_kind'], c['wait']['resume']), ('usage limit', 'quota', True))
        self.assertGreater(c['resume_at'], crew.now_ms() + 20 * 60 * 1000)    # no reset time known: half an hour
        self.assertEqual(len(dev.sent), 1)                                      # no "reply again with the JSON"
        self.crews.note(c['id'], 'Mind the SAML variants.', 'developer')       # left during the pause
        c['resume_at'] = crew.now_ms() - 1                                      # the window resets
        self.drive(c, lambda c: len(dev.sent) == 2)
        self.assertTrue(dev.sent[1].startswith(crew.CONTINUE))
        self.assertIn('Mind the SAML variants.', dev.sent[1])                   # the note goes with the resume
        self.assertIs(self.role(c, 'developer'), dev)                          # the same session
        dev.reply(fenced({'status': 'done', 'summary': 'finished after the pause'}))
        self.drive(c, self.waiting_on(c, 'reviewer'))

    def test_the_usage_pause_interrupts_a_running_turn(self):
        c = self.new(quota_pause=90)
        dev = self.to_developer(c)
        server.MANAGER.limit = {'five_hour': {'percent': 93, 'resets_at': time.time() + 3600}, 'seven_day': None}
        self.drive(c, lambda c: c['phase'] == 'paused')
        self.assertEqual((dev.interrupted, c['wait']['resume'], c['reason']), (1, True, 'usage limit'))
        texts = [b['text'] for b in c['board']]
        self.assertIn('Developer stops mid-turn and continues where it stopped after the pause.', texts)
        dev.reply('[Request interrupted by user]')                             # what the interrupted turn leaves
        server.MANAGER.limit = {'five_hour': {'percent': 3, 'resets_at': time.time() + 5 * 3600}, 'seven_day': None}
        c['resume_at'] = crew.now_ms() - 1
        self.drive(c, lambda c: len(dev.sent) == 2)
        self.assertEqual(dev.sent[1], crew.CONTINUE)
        self.assertEqual(c['phase'], 'building')

    def test_each_milestone_reports_its_share_of_the_5_hour_window(self):
        reset = time.time() + 4 * 3600
        server.MANAGER.limit = {'five_hour': {'percent': 10, 'resets_at': reset}, 'seven_day': {'percent': 30}}
        c = self.new()
        dev = self.to_developer(c, n=1)
        server.MANAGER.limit = {'five_hour': {'percent': 34, 'resets_at': reset}, 'seven_day': {'percent': 31}}
        dev.last_usage = {'in': 1, 'out': 100, 'cache_read': 0, 'cache_write': 0, 'ms': 1}
        dev.reply(fenced({'status': 'done', 'summary': 'ok'}))
        self.drive(c, self.waiting_on(c, 'reviewer'))
        server.MANAGER.limit = {'five_hour': {'percent': 36, 'resets_at': reset}, 'seven_day': {'percent': 31}}
        self.role(c, 'reviewer').last_usage = {'in': 1, 'out': 10, 'cache_read': 0, 'cache_write': 0, 'ms': 1}
        self.role(c, 'reviewer').reply(fenced({'verdict': 'approve', 'summary': 'ok', 'commit_message': 'feat: one'}))
        self.drive(c, lambda c: c['phase'] == 'done')
        self.assertEqual(c['plan']['milestones'][0]['usage']['five_used'], 26)
        self.assertTrue(any('this milestone about 26% of a 5-hour window' in b['text'] for b in c['board']))

    def test_round_trips_go_to_the_usage_the_trace_and_the_finance_line(self):
        c = self.new()
        dev = self.to_developer(c, n=1)
        dev.last_usage = {'in': 1, 'out': 100, 'cache_read': 9000, 'cache_write': 10, 'ms': 1, 'context': 9000}
        dev.turn_trips = {'m1': [1, True, 4000, 'search'], 'm2': [3, True, 5000, 'mixed'], 'm3': [1, False, 6000, 'edit'],
                          'm4': [1, True, 5000, 'search']}
        dev.reply(fenced({'status': 'done', 'summary': 'ok'}))
        self.drive(c, self.waiting_on(c, 'reviewer'))
        rev = self.role(c, 'reviewer')
        rev.last_usage = {'in': 1, 'out': 10, 'cache_read': 0, 'cache_write': 0, 'ms': 1}      # no trips: not measured
        rev.reply(fenced({'verdict': 'approve', 'summary': 'ok', 'commit_message': 'feat: one'}))
        self.drive(c, lambda c: c['phase'] == 'done')
        roles = c['usage']['roles']
        self.assertEqual({k: roles['developer'][k] for k in ('turns', 'measured', 'trips', 'read_trips', 'parallel_trips')},
                         {'turns': 1, 'measured': 1, 'trips': 4, 'read_trips': 3, 'parallel_trips': 1})
        self.assertNotIn('trips', roles['reviewer'])
        self.assertEqual(roles['developer']['spend'], {'search': [2, 9000], 'mixed': [1, 5000], 'edit': [1, 6000]})
        self.assertEqual(roles['developer']['resent'], 20000)
        self.assertEqual(c['plan']['milestones'][0]['usage']['trips'], 4)
        self.assertTrue(any('4 requests with tools, 75% of them only reads; 45% of the resent context went to searches' in b['text']
                            for b in c['board']))
        with open(os.path.join(self.state, 'traces', c['id'] + '.jsonl')) as f:
            turns = [json.loads(l) for l in f if '"turn"' in l]
        dev_turn = next(t for t in turns if t['kind'] == 'turn' and t['role'] == 'developer')
        self.assertEqual(dev_turn['trips'], {'trips': 4, 'tools': 6, 'read': 3, 'parallel': 1, 'context': 20000,
                                             'spend': {'search': [2, 9000], 'mixed': [1, 5000], 'edit': [1, 6000]}})
        self.assertEqual(crew.localize({'options': {'lang': 'tr'}}, '2 role turns so far; 4 requests with tools, 75% of them only reads; '
                                                                   '45% of the resent context went to searches.'),
                         'Şu ana kadar 2 rol turu; araçlı 4 istek, yalnız okuma: %75; yeniden gönderilen bağlamın %45 kadarı '
                         'aramalara gitti.')

    def test_turkish_lines(self):
        tr = {'options': {'lang': 'tr'}}
        for en, want in (('5 role turns so far; this milestone about 26% of a 5-hour window; 5-hour usage 36%.',
                          'Şu ana kadar 5 rol turu; bu taş 5 saatlik pencerenin yaklaşık %26 kadarını kullandı; '
                          '5 saatlik kullanım %36.'),
                         ('Developer stops mid-turn and continues where it stopped after the pause.',
                          'Geliştirici turun ortasında duruyor; duraklama bitince kaldığı yerden sürecek.'),
                         ('The scout reads the project and prepares the Developer’s brief.',
                          'Kâşif projeyi okuyup Geliştirici için taş özetini hazırlıyor.')):
            self.assertEqual(crew.localize(tr, en), want)


class ReadGuardTests(unittest.TestCase):
    def setUp(self):
        from kovan import readguard
        self.rg = readguard
        self.dir = tempfile.mkdtemp(prefix='kovan-readguard-')

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
        return path

    def test_a_whole_large_document_is_answered_with_its_outline(self):
        doc = ''.join('## KR-%d Karar\n\n%s\n\n' % (i, 'Gerekçe metni. ' * 60) for i in range(1, 41))
        path = self.write('kararlar.md', doc)
        out = self.rg.decide({'tool_name': 'Read', 'tool_input': {'file_path': path}})
        hso = out['hookSpecificOutput']
        self.assertEqual((hso['hookEventName'], hso['permissionDecision']), ('PreToolUse', 'deny'))
        self.assertIn('1: ## KR-1 Karar', hso['permissionDecisionReason'])
        self.assertIn('Read with offset and limit', hso['permissionDecisionReason'])
        # a part of it, a small document, source code and other tools go through
        self.assertIsNone(self.rg.decide({'tool_name': 'Read', 'tool_input': {'file_path': path, 'offset': 10, 'limit': 40}}))
        self.assertIsNone(self.rg.decide({'tool_name': 'Read', 'tool_input': {'file_path': self.write('a.md', '# a\n')}}))
        big_java = self.write('Big.java', 'class Big {}\n' * 5000)
        self.assertIsNone(self.rg.decide({'tool_name': 'Read', 'tool_input': {'file_path': big_java}}))
        self.assertIsNone(self.rg.decide({'tool_name': 'Grep', 'tool_input': {'pattern': 'x'}}))
        self.assertIsNone(self.rg.decide({'tool_name': 'Read', 'tool_input': {'file_path': '/nonexistent/x.md'}}))

    def test_it_fails_open(self):
        r = subprocess.run([sys.executable, self.rg.__file__], input='not json', capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, ''))


class DenyRuleTests(CrewTestCase):
    def test_denied_patterns_become_claude_code_deny_rules(self):
        self.assertEqual(crew.deny_rules(['docker compose ** config **']), [
            'Bash(docker compose config)', 'Bash(docker compose config *)', 'Bash(docker compose * config)',
            'Bash(docker compose * config *)'])
        self.assertEqual(crew.deny_rules(['ssh **', 'curl ** http://127.0.0.1:1808[0-5]*']), [
            'Bash(ssh)', 'Bash(ssh *)', 'Bash(curl http://127.0.0.1:1808*)', 'Bash(curl * http://127.0.0.1:1808*)'])
        self.assertEqual(crew.deny_rules(['weird (pattern)', 'a,b']), [])              # would break the rule syntax
        self.assertEqual(crew.deny_rules([]), [])

    def test_every_role_gets_them_whatever_the_policy(self):
        c = self.new(policy='trusted', deny=['printenv **'])
        self.drive(c, self.waiting_on(c, 'planner'))
        launch = server.MANAGER.launches[-1]
        st = json.loads([a for a in launch['extra_args'] if a.startswith('--settings=')][0][len('--settings='):])
        self.assertEqual(st['permissions']['deny'], ['Bash(printenv)', 'Bash(printenv *)'])
        self.assertNotIn('permissions', json.loads(crew.role_settings({'options': {}})))


class PauseTests(CrewTestCase):
    def test_a_pause_stops_the_running_turn_and_resume_continues_it(self):
        c = self.new()
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, self.waiting_on(c, 'developer'))
        dev = self.role(c, 'developer')
        self.crews.act(c['id'], 'pause', '', None, False)
        self.assertEqual((c['phase'], dev.interrupted, c['wait']['resume']), ('paused', 1, True))
        dev.reply('[Request interrupted by user]')
        for _ in range(5):
            self.crews.tick()
        self.assertEqual(len(dev.sent), 1)                       # nothing happens while paused
        self.crews.act(c['id'], 'resume', '', None, False)
        self.drive(c, lambda c: len(dev.sent) == 2)
        self.assertEqual(dev.sent[1], crew.CONTINUE)              # the same session goes on, no "reply with the JSON"
        dev.reply(fenced({'status': 'done', 'summary': 'ok'}))
        self.drive(c, self.waiting_on(c, 'reviewer'))


class NightShiftTests(CrewTestCase):
    def test_the_end_of_the_working_hours_stops_a_running_turn(self):
        c = self.new()
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, self.waiting_on(c, 'developer'))
        dev = self.role(c, 'developer')
        now = time.localtime()
        ended = '%02d:%02d' % divmod(max(now.tm_hour * 60 + now.tm_min - 1, 1), 60)
        self.crews.update_options(c['id'], {'hours': {'days': list(range(7)), 'start': '00:00', 'end': ended}})
        self.drive(c, lambda c: c['phase'] == 'paused')
        self.assertEqual((c['pause_kind'], dev.interrupted, c['wait']['resume']), ('hours', 1, True))
        self.assertIn('Developer stops at the end of the working hours and continues where it stopped at the next start.',
                      [b['text'] for b in c['board']])
        dev.reply('[Request interrupted by user]')
        self.crews.update_options(c['id'], {'hours': None})
        c['resume_at'] = crew.now_ms() - 1                                     # the next start
        self.drive(c, lambda c: len(dev.sent) == 2)
        self.assertEqual(dev.sent[1], crew.CONTINUE)

    def test_a_limit_that_resets_within_the_working_hours_resumes_the_same_night(self):
        now = time.time()
        lt = time.localtime(now)
        start = '%02d:%02d' % divmod(max(lt.tm_hour * 60 + lt.tm_min - 30, 0), 60)
        end = '%02d:%02d' % divmod(min(lt.tm_hour * 60 + lt.tm_min + 120, 23 * 60 + 59), 60)
        hours = {'days': list(range(7)), 'start': start, 'end': end}
        if start == '00:00' or end == '23:59':
            self.skipTest('too close to midnight for this scenario')
        c = self.new(hours=hours)
        server.MANAGER.limit = {'five_hour': {'percent': 100, 'resets_at': now + 3600}, 'seven_day': {'percent': 20}}
        self.crews.tick()
        self.assertEqual((c['phase'], c['pause_kind']), ('paused', 'quota'))
        self.assertEqual(c['resume_at'], int((now + 3600) * 1000))                # the reset is within the hours: then
        server.MANAGER.limit = {'five_hour': {'percent': 0, 'resets_at': now + 5 * 3600}, 'seven_day': {'percent': 20}}
        c['resume_at'] = crew.now_ms() - 1                                      # the window resets
        self.drive(c, self.waiting_on(c, 'planner'))                           # … and the crew starts by itself

    def test_a_limit_that_resets_after_the_working_hours_waits_for_the_next_start(self):
        now = time.time()
        lt = time.localtime(now)
        if lt.tm_hour * 60 + lt.tm_min + 3 * 60 >= 24 * 60:
            self.skipTest('the reset would fall after midnight, inside the next day\'s hours')
        hours = {'days': list(range(7)), 'start': '00:00', 'end': '%02d:%02d' % divmod(lt.tm_hour * 60 + lt.tm_min + 30, 60)}
        c = self.new(hours=hours)
        server.MANAGER.limit = {'five_hour': {'percent': 100, 'resets_at': now + 3 * 3600}, 'seven_day': {'percent': 20}}
        self.crews.tick()
        self.assertEqual(c['resume_at'], int(crew.next_open(hours, now + 3 * 3600) * 1000))


class ScanAndReportTests(CrewTestCase):
    """Security scans kovan runs before the security gate, and the report when a working shift ends."""

    def team_crew(self, team=None, work=None, **opts):
        options = {'check': '%s -c "import sys; sys.exit(0)"' % PY, 'plan_approval': False, 'replan': 'always',
                   'scout': False}
        options.update(opts)
        if work:
            os.makedirs(work, exist_ok=True)
        return self.crews.create('Team crew', 'Build a tiny thing.', '', 'goal', work or self.work, options, team=team)

    def to_gate(self, c, name='app.py', text='x = 1\n'):
        self.drive(c, self.waiting_on(c, 'developer'))
        with open(os.path.join(self.work, name), 'w') as f:
            f.write(text)
        self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': 'Wrote it.', 'files': [name]}))
        self.drive(c, self.waiting_on(c, 'reviewer'))
        self.role(c, 'reviewer').reply(fenced({'verdict': 'approve', 'summary': 'Good.', 'issues': [],
                                               'commit_message': 'feat: a'}))
        self.drive(c, self.waiting_on(c, 'security'))
        return self.role(c, 'security')

    def scanner(self, code=1):
        runs = os.path.join(self.tmp, 'scan-runs')
        script = os.path.join(self.tmp, 'scan.sh')
        with open(script, 'w') as f:
            f.write('echo run >> "%s"\necho "Gates: secrets PASS · SAST FINDING 1"\necho "rule-x  app.py:1  a finding"\n'
                    'exit %d\n' % (runs, code))
        return 'sh %s' % script, runs

    def runs(self, path):
        with open(path) as f:
            return len(f.read().split())

    def test_the_security_gate_reads_the_scans_once_per_tree(self):
        command, runs = self.scanner()
        c = self.team_crew(team=['security'], scan_command=command)
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        audit = self.to_gate(c)
        task = audit.sent[0]
        self.assertIn('Automated security scans kovan ran on this tree (`%s`, exit code 1)' % command, task)
        self.assertIn('rule-x  app.py:1  a finding', task)
        self.assertLess(task.index('```diff'), task.index('Automated security scans'))   # after the diff, before the rules
        self.assertIn(('kovan', 'check', 'security'), [(b['speaker'], b['kind'], b['to']) for b in c['board']
                                                       if b['text'].startswith('Security scans finished (exit 1, ')])
        self.assertIn('Gates: secrets PASS · SAST FINDING 1', [b['text'] for b in c['board']][-2])
        self.assertEqual(self.runs(runs), 1)
        m = c['plan']['milestones'][0]
        self.assertIs(self.crews.run_scans(c, m, 'security', m['scan']['tree']), m['scan'])   # same tree: no new run
        self.assertEqual(self.runs(runs), 1)
        audit.reply(fenced({'verdict': 'changes', 'summary': 'Fix it.', 'findings': [
            {'severity': 'high', 'file': 'app.py', 'line': 1, 'note': 'bad', 'fix': 'better'}]}))
        self.drive(c, lambda c: len(self.role(c, 'developer').sent) == 2)
        with open(os.path.join(self.work, 'app.py'), 'w') as f:
            f.write('x = 2\n')
        self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': 'Fixed.', 'files': ['app.py']}))
        self.drive(c, self.waiting_on(c, 'reviewer'))
        self.role(c, 'reviewer').reply(fenced({'verdict': 'approve', 'summary': 'Good.', 'issues': [],
                                               'commit_message': 'feat: a'}))
        self.drive(c, lambda c: len(audit.sent) == 2)
        self.assertEqual(self.runs(runs), 2)                                    # a new tree: scanned again
        audit.reply(fenced({'verdict': 'approve', 'summary': 'Fine.', 'findings': []}))
        self.drive(c, lambda c: c['phase'] == 'done')
        self.assertEqual(c['stats']['scans'], 2)

    def test_scans_only_for_the_security_gate_and_the_options(self):
        command, runs = self.scanner(0)
        c = self.team_crew(team=['docs'], scan_command=command)
        self.assertFalse(crew.scans_for(c, crew.team_role(c, 'docs')))
        self.assertFalse(crew.scans_for(c, None))
        c2 = self.team_crew(team=['security'], work=os.path.join(self.tmp, 'other'))
        self.assertFalse(crew.scans_for(c2, crew.team_role(c2, 'security')))  # no command: no scans
        o = crew.clean_options({'scan_command': '  make scan  ', 'scan_timeout': 5}, crew.DEFAULT_OPTIONS)
        self.assertEqual((o['scan_command'], o['scan_timeout'], o['report']), ('make scan', 60, True))
        self.crews.update_options(c2['id'], {'scan_command': command, 'report': False})
        self.assertTrue(crew.scans_for(c2, crew.team_role(c2, 'security')))
        self.assertFalse(c2['options']['report'])
        self.assertTrue(crew.localize({'options': {'lang': 'tr'}}, 'Security scans finished (exit 1, 12s): x')
                        .startswith('Güvenlik taramaları bitti (çıkış kodu 1, 12 sn): x'))

    def shift(self):
        lt = time.localtime()
        now = lt.tm_hour * 60 + lt.tm_min
        if now < 80 or now > 23 * 60 + 50:
            self.skipTest('too close to midnight for this scenario')
        day = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
        start, end = now - 70, now - 10
        hours = {'days': list(range(7)), 'start': '%02d:%02d' % divmod(start, 60), 'end': '%02d:%02d' % divmod(end, 60)}
        return hours, day + start * 60, day + end * 60

    def test_a_report_once_when_the_shift_ends(self):
        c = self.new(replan='auto')
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(2)))
        self.drive(c, self.waiting_on(c, 'developer'))
        with open(os.path.join(self.work, 'a.txt'), 'w') as f:
            f.write('a\n')
        self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': 'ok', 'files': ['a.txt']}))
        self.drive(c, self.waiting_on(c, 'reviewer'))
        self.role(c, 'reviewer').reply(fenced({'verdict': 'approve', 'summary': 'Good.', 'issues': [],
                                               'commit_message': 'feat: a'}))
        self.drive(c, lambda c: c['plan']['milestones'][0]['status'] == 'done' and c['current'] == 1)
        hours, start, end = self.shift()
        mid = int((start + end) / 2 * 1000)
        c['created_at'] = int(start * 1000) - 3600000
        m = c['plan']['milestones'][0]
        m['done_at'] = mid
        for b in c['board']:
            b['ts'] = mid                                                      # everything happened in the shift
        c['options']['hours'] = hours
        c.setdefault('usage', {})['seen'] = {'five': 42, 'five_reset': end - 60, 'week': 61, 'week_reset': end + 86400,
                              'at': int(end - 1800)}                           # the crew's last reading in the shift
        self.crews.shift_report(c)
        r = c['report']
        self.assertEqual(r['id'], int(end))
        self.assertEqual(r['title'], 'Test crew · shift report (%s–%s)' % (hours['start'], hours['end']))
        first, done = r['body'].splitlines()[:2]
        self.assertTrue(first.startswith('1 done (%s); milestone 2/2 “Step 2”' % m['commit']), first)
        self.assertEqual(done, 'Done this shift: Step 1 — commit %s.' % m['commit'])
        self.assertIn('Usage at the last reading (%s): 5-hour 42%% (reset at %s), 7-day 61%% (resets ' % (
            crew.when(end - 1800), crew.when(end - 60)), r['body'])
        self.assertEqual([b['kind'] for b in c['board']].count('report'), 1)
        c['usage']['seen']['at'] = int(start - 60)                             # a reading from before the shift…
        self.assertNotIn('Usage', self.crews.report_text(c, start, end)[1])    # …is not this shift's usage
        c['usage']['seen']['at'] = int(end - 1800)
        self.crews.shift_report(c)                                              # once per shift
        self.assertEqual([b['kind'] for b in c['board']].count('report'), 1)
        c['options']['lang'] = 'tr'
        title, body = self.crews.report_text(c, start, end)
        self.assertIn('vardiya raporu', title)
        self.assertIn('kullanım: 5 saatlik %42 (', body)
        del m['done_at']                                                       # finished before 0.7.0: the boardroom says when
        self.assertEqual(crew.done_time(c, m), mid)

    def test_no_report_for_an_idle_shift_a_late_one_or_without_hours(self):
        hours, start, end = self.shift()
        c = self.new()
        c['created_at'] = int(start * 1000) - 3600000
        self.crews.shift_report(c)                                              # no hours: nothing
        self.assertNotIn('report_for', c)
        c['options']['hours'] = hours
        for b in c['board']:
            b['ts'] = int(start * 1000) - 60000                                 # nothing happened in the shift
        self.crews.shift_report(c)
        self.assertEqual((c.get('report'), c['report_for']), (None, int(end)))
        c['options']['report'] = False
        c.pop('report_for')
        self.crews.shift_report(c)
        self.assertNotIn('report_for', c)                                       # switched off

    def test_a_shift_the_usage_limit_took_is_reported_once(self):
        hours, start, end = self.shift()
        c = self.new()
        c['created_at'] = int(start * 1000) - 3600000
        c['options']['hours'] = hours
        for b in c['board']:
            b['ts'] = int(start * 1000) - 60000                                 # no work in the shift
        c.update(phase='paused', pause_kind='quota', resume_at=int((end + 86400) * 1000),
                 paused_at=int(start * 1000) + 60000)                          # the 7-day limit at the shift's start
        c.setdefault('usage', {})['seen'] = {'five': 0, 'five_reset': None, 'week': 74, 'week_reset': end + 3600,
                                             'at': int(start + 60)}
        self.crews.shift_report(c)
        lines = c['report']['body'].splitlines()
        self.assertIn('nothing finished; ', lines[0])
        self.assertIn('paused at the usage limit, resumes %s' % crew.when(end + 86400), lines[0])
        self.assertEqual(lines[1], 'The usage limit took this shift: no work was done.')
        self.assertIn('7-day 74%', lines[2])
        c['options']['lang'] = 'tr'
        self.assertIn('Bu vardiyayı kullanım sınırı aldı', self.crews.report_text(c, start, end)[1])
        c.pop('report_for')
        c.pop('report')
        c['paused_at'] = int(start * 1000) - 86400000                           # the next shift of the same pause…
        self.crews.shift_report(c)
        self.assertIsNone(c.get('report'))                                      # …is quiet

    def test_the_trace_records_turns_decisions_and_interventions(self):
        from kovan import trace
        c = self.new(replan='auto')
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(2)))
        self.drive(c, self.waiting_on(c, 'developer'))
        self.crews.note(c['id'], 'Keep it small.', 'developer')
        with open(os.path.join(self.work, 'a.txt'), 'w') as f:
            f.write('a\n')
        self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': 'ok', 'files': ['a.txt']}))
        self.drive(c, self.waiting_on(c, 'reviewer'))
        self.role(c, 'reviewer').reply(fenced({'verdict': 'approve', 'summary': 'Good.', 'issues': [],
                                               'commit_message': 'feat: a'}))
        self.drive(c, lambda c: c['plan']['milestones'][0]['status'] == 'done')
        events = trace.read(os.path.dirname(self.crews.dir), c['id'])
        kinds = {e['kind'] for e in events}
        self.assertTrue({'state', 'board', 'turn', 'action', 'milestone'} <= kinds, kinds)
        self.assertTrue(all(e['v'] == trace.VERSION and e['crew'] == c['id'] and e['ts'] for e in events))
        turns = [e for e in events if e['kind'] == 'turn']
        self.assertEqual([t['role'] for t in turns], ['planner', 'developer', 'reviewer'])
        review = turns[-1]
        self.assertEqual((review['step'], review['reply']['verdict']), ('review', 'approve'))
        self.assertEqual(review['milestone'], c['plan']['milestones'][0]['id'])
        self.assertTrue(all(t['prompts'] == crew.PROMPT_VERSION and len(t['prompt_sha']) == 16 for t in turns))
        self.assertEqual(len({t['prompt_sha'] for t in turns}), 3)          # three different task texts
        self.assertIn('Keep it small.', [e.get('feedback') for e in events if e['kind'] == 'action'])
        done = [e for e in events if e['kind'] == 'milestone'][0]
        self.assertEqual(done['status'], 'done')
        states = [(e['phase'], e['step']) for e in events if e['kind'] == 'state']
        self.assertIn(('building', 'review'), states)
        self.assertEqual(len(states), len(set(map(tuple, [[e['phase'], e['step'], e['milestone'], e['reason'], e['ts']]
                                                          for e in events if e['kind'] == 'state']))))
        self.assertEqual(oct(os.stat(trace.path(os.path.dirname(self.crews.dir), c['id'])).st_mode & 0o777), '0o600')
        c['options']['trace'] = False
        n = len(trace.read(os.path.dirname(self.crews.dir), c['id']))
        self.crews.note(c['id'], 'Not traced.', 'developer')
        self.assertEqual(len(trace.read(os.path.dirname(self.crews.dir), c['id'])), n)
        trace.write('/nonexistent/forbidden', 'x', 'state')                     # never raises

    def test_roles_refuse_messages_from_other_sessions(self):
        c = self.new()
        self.assertEqual(json.loads(crew.role_settings(c))['crossSessionInbound'], 'refuse')
        self.drive(c, self.waiting_on(c, 'planner'))
        args = server.MANAGER.launches[-1]['extra_args']
        settings = json.loads(next(a for a in args if a.startswith('--settings='))[len('--settings='):])
        self.assertEqual(settings['crossSessionInbound'], 'refuse')

    def test_a_note_for_a_later_milestone_waits_for_it(self):
        c = self.new(replan='auto')
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(2)))
        self.drive(c, self.waiting_on(c, 'developer'))
        second = c['plan']['milestones'][1]['id']
        self.crews.note(c['id'], 'Pin the base image by digest.', 'developer', 2)
        self.crews.note(c['id'], 'Check the digest pin.', None, second)
        self.assertEqual(self.crews.pending_notes(c, 'developer'), '')            # milestone 1: not yet
        with self.assertRaisesRegex(server.KovanError, 'unknown milestone'):
            self.crews.note(c['id'], 'x', None, 'nope')
        c['current'] = 1
        notes = self.crews.pending_notes(c, 'developer')
        self.assertIn('Pin the base image by digest.', notes)
        self.assertIn('Check the digest pin.', notes)
        self.assertEqual(self.crews.pending_notes(c, 'developer'), '')            # once

    def test_a_long_usage_pause_rests_the_crew_a_short_one_does_not(self):
        c = self.new()
        c['phase'] = 'building'
        with mock.patch.object(self.crews, 'run_idle') as idle:
            server.MANAGER.limit = {'seven_day': {'percent': 99, 'resets_at': time.time() + 2 * 86400},
                                    'five_hour': {'percent': 3}}
            self.assertTrue(self.crews.quota_exceeded(c))
            idle.assert_called_once_with(c)
            c['phase'] = 'building'
            server.MANAGER.limit = {'five_hour': {'percent': 99, 'resets_at': time.time() + 600},
                                    'seven_day': {'percent': 3}}
            self.assertTrue(self.crews.quota_exceeded(c))
            idle.assert_called_once()                                               # ten minutes: no rest

    def test_branch_links(self):
        with mock.patch.object(ci, 'remote_url', return_value='git@gitlab.example.org:group/proj.git'):
            self.assertEqual(crew.branch_link(self.work, {'branch': 'feature/m1', 'base': 'main'}),
                             'https://gitlab.example.org/group/proj/-/commits/feature/m1')
        with mock.patch.object(ci, 'remote_url', return_value='https://github.com/me/proj.git'):
            self.assertEqual(crew.branch_link(self.work, {'branch': 'kovan/x', 'base': 'main'}),
                             'https://github.com/me/proj/commits/kovan/x')
        self.assertIsNone(crew.branch_link(self.work, None))
