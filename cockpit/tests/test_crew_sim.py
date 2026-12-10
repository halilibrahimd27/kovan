"""Long simulated runs: days of a crew in seconds, with the invariants (crew.check_invariants) checked after every tick.

A fake clock stands in for the time module of crew, server and trace; role sessions answer by themselves after a
simulated turn; a fake git commits instantly; a usage meter fills the 5-hour and 7-day windows as roles work; the
background steps (check, diff, commit, pushes…) run when the simulation lets them, so pauses, notes and restarts
fall between them as they do in a real crew.

    python -m unittest tests.test_crew_sim -v
"""
import collections
import os
import random
import shutil
import sys
import tempfile
import threading
import time as _time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kovan import ci, crew, server, trace  # noqa: E402
from test_crews import FakeStore, fenced  # noqa: E402

HOUR = 3600
DAY = 24 * HOUR
LIMIT_TEXT = "You've hit your session limit · resets 4:30am"


def local(days, hhmm, base):
    """Epoch seconds of HH:MM local time ``days`` after the local day of ``base``."""
    lt = _time.localtime(base)
    h, m = map(int, hhmm.split(':'))
    return _time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + days, h, m, 0, 0, 0, -1))


# A quiet month (no daylight saving change) far from today; every time below is local time on its days.
BASE = local(0, '00:00', _time.mktime((2027, 1, 11, 12, 0, 0, 0, 0, -1)))


def busiest_hour(c):
    """The most boardroom lines in one hour of the crew's life (a loop that pauses and resumes floods the board)."""
    return max(collections.Counter(e['ts'] // 3600000 for e in c['board']).values())


class Clock:
    """Stands in for the time module: time() is simulated, the rest is the real module."""

    def __init__(self, t):
        self.t = float(t)

    def time(self):
        return self.t

    def localtime(self, secs=None):
        return _time.localtime(self.t if secs is None else secs)

    def strftime(self, fmt, tt=None):
        return _time.strftime(fmt, _time.localtime(self.t) if tt is None else tt)

    def sleep(self, _):
        pass

    def __getattr__(self, name):
        return getattr(_time, name)


class Jobs:
    """Stands in for crew.threading: a started thread becomes a job the simulation runs later."""
    RLock = staticmethod(threading.RLock)

    def __init__(self):
        self.queue = []

    def Thread(self, target, daemon=True, name=''):    # noqa: N802 - the threading API
        jobs = self

        class Job:
            def start(self):
                jobs.queue.append((name, target))
        return Job()


class SimSession:
    """A role session that ends its turn by itself once the simulated turn is over (Sim.finish_turns answers)."""

    def __init__(self, sim, sid, name):
        self.sim, self.sid, self.name = sim, sid, name
        self.status = 'ready'
        self.permissions = collections.OrderedDict()
        self.last_result, self.last_result_at, self.last_usage = '', None, None
        self.sent, self.due, self.interrupted = [], None, 0

    def send(self, text, images):
        self.sent.append(text)
        self.sim.prompts.append((self.sid, text))
        self.sim.late_notes(self, text)
        if self.status != 'working':        # a message to a working session joins its turn (a note mid-turn)
            phase = (self.sim.crew or {}).get('phase')
            if phase not in crew.WORKING:     # recorded, not raised: a background step would turn it into a blocker
                self.sim.problems.append('a role started a turn while the crew is %s: %s' % (phase, text[:80]))
            self.status = 'working'
            self.due = self.sim.clock.t + self.sim.turn_seconds(self)

    def finish(self, text):
        self.last_result, self.last_result_at, self.status, self.due = text, self.sim.clock.t, 'ready', None

    def interrupt(self):
        if self.status == 'working':
            self.interrupted += 1
            self.finish('[Request interrupted by user]')

    def answer_permission(self, pid, decision, answers, message):
        self.permissions.pop(pid, None)

    def release(self):
        self.status, self.due = 'closed', None


class SimManager:
    def __init__(self, sim):
        self.sim, self.sessions, self.limit = sim, {}, None

    def owned(self, sid):
        s = self.sessions.get(sid)
        return s if s and s.status != 'closed' else None

    def add_dir(self, d):
        pass

    def start(self, sid=None, name=None, directory=None, permission_mode=None, **launch):
        if sid:
            s = self.sessions.setdefault(sid, SimSession(self.sim, sid, name))
            s.status, s.due = 'ready', None
            return s
        sid = 'sim-%04d' % (len(self.sessions) + 1)
        s = self.sessions[sid] = SimSession(self.sim, sid, name)
        return s

    def restart(self):
        """kovan restarts: every session process is gone, a running turn with it."""
        for s in self.sessions.values():
            s.status, s.due = 'closed', None


class FakeGit:
    """Just enough of git for a crew: every commit is a new tree and a new short id."""

    def __init__(self):
        self.commits = []

    def __call__(self, directory, *args, timeout=60):
        a, n = args, len(self.commits)
        if a[0] == 'rev-parse':
            if '--is-inside-work-tree' in a:
                return 0, 'true\n', ''
            return 0, ('c%06d\n' % n) if '--short' in a else ('c%06d%s\n' % (n, '0' * 33)), ''
        if a[0] == 'write-tree':
            return 0, 't%06d\n' % n, ''
        if a[0] == 'diff':
            if '--name-only' in a:
                return 0, '', ''
            if '--numstat' in a:
                return 0, '1\t0\tapp.py\n', ''
            if '--stat' in a:
                return 0, ' app.py | 1 +\n', ''
            return 0, 'diff --git a/app.py b/app.py\n+x = %d\n' % n, ''
        if a[0] == 'commit':
            self.commits.append(a[a.index('-m') + 1])
            return 0, '', ''
        if a[0] == 'show':
            return 0, '1\t0\tapp.py\n', ''
        if a[0] == 'branch':
            return 0, 'kovan/sim\n', ''
        if a[0] == 'remote':
            return 2, '', 'no such remote'
        return 0, '', ''


class Meter:
    """The account's usage windows. The reading changes only when a turn ends (as Claude Code reports it), so after a
    reset it is stale until the next turn: fresh_limit must ignore it."""
    COST = {'planner': (10, 1), 'developer': (22, 2), 'reviewer': (8, 1)}

    def __init__(self, sim, week=0, week_reset=None):
        self.sim, self.five, self.five_reset = sim, 0, None
        self.week, self.week_reset = week, week_reset or BASE + 7 * DAY

    def use(self, five, week=0):
        now = self.sim.clock.t
        if self.five_reset is None or now >= self.five_reset:
            self.five, self.five_reset = 0, now + 5 * HOUR
        while now >= self.week_reset:
            self.week, self.week_reset = 0, self.week_reset + 7 * DAY
        self.five, self.week = min(self.five + five, 100), min(self.week + week, 100)
        server.MANAGER.limit = {'five_hour': {'percent': self.five, 'resets_at': self.five_reset},
                                'seven_day': {'percent': self.week, 'resets_at': self.week_reset}}

    def turn(self, role):
        self.use(*self.COST.get(role, (5, 1)))


class SimCrews(crew.Crews):
    """Counts what the simulation asserts on: completions, note deliveries, saves."""

    def __init__(self, sim, state_dir):
        self.sim = sim
        super().__init__(state_dir)

    def save(self, c):
        self.sim.saves += 1
        self.sim.save_hours[int(self.sim.clock.t // HOUR)] += 1
        super().save(c)

    def complete(self, c, m, sha, note=''):
        self.sim.completed[m['id']] += 1
        self.sim.done_at[m['id']] = self.sim.clock.t
        return super().complete(c, m, sha, note)

    def shift_report(self, c):
        before = c.get('report')
        super().shift_report(c)
        if c.get('report') is not before:
            self.sim.reported[c['report']['id']] += 1

    def pending_notes(self, c, role):
        before = {id(n) for n in c.get('notes') or [] if n['delivered']}
        out = super().pending_notes(c, role)
        for n in c.get('notes') or []:
            if n['delivered'] and id(n) not in before:
                self.sim.deliveries[n['text']] += 1
        return out

    def note(self, crew_id, text, role=None, milestone=None):
        r = super().note(crew_id, text, role, milestone)
        if r['delivered']:
            self.sim.deliveries[text] += 1
        return r


class Sim:
    def __init__(self, test, start, rng=None, tick=60, job_delay=0):
        self.test, self.rng, self.tick, self.job_delay = test, rng or random.Random(0), tick, job_delay
        self.clock = Clock(start)
        self.jobs, self.git, self.meter = Jobs(), FakeGit(), None
        self.prompts, self.saves, self.events = [], 0, []
        self.completed, self.deliveries, self.reported = collections.Counter(), collections.Counter(), collections.Counter()
        self.save_hours = collections.Counter()
        self.push_ok = lambda: True
        self.pushes = []
        self.reject, self.block, self.limit_hits, self.milestones, self.amend, self.no_json = 0.0, 0.0, 0.0, 4, 0.0, 0.0
        self.ticks, self.problems, self.note_at, self.note_time, self.done_at = 0, [], {}, {}, {}
        self.hold, self.script, self.long_turns, self.trail = None, {}, 0.0, []
        self._active, self._last_board, self._last_phase = start, None, None
        self.tmp = tempfile.mkdtemp(prefix='kovan-sim-')
        self.state, self.work = os.path.join(self.tmp, 'state'), os.path.join(self.tmp, 'work')
        self.patches = []
        manager = SimManager(self)
        for target, name, value in ((crew, 'time', self.clock), (server, 'time', self.clock), (trace, 'time', self.clock),
                                    (crew, 'threading', self.jobs), (crew, 'git', self.git), (crew, 'scout_run', None),
                                    (crew, 'advise', self.advise), (ci, 'wait', self.ci_wait),
                                    (ci, 'push', self.push), (ci, 'snapshot', lambda d, n: None),
                                    (ci, 'prepare', self.prepare), (ci, 'remote_url', lambda d: None),
                                    (server, 'MANAGER', manager), (server, 'STORE', FakeStore()),
                                    (server, 'log', lambda msg: None)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.patches.append(p)
        self.meter = Meter(self)
        self.crews = SimCrews(self, self.state)
        self.crew, self.restarted = None, False

    def close(self):
        for p in reversed(self.patches):
            p.stop()
        self.patches = []
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- the fakes' behaviour
    def prepare(self, directory, options, name, dry=False):
        return {'forge': 'gitlab', 'base': 'main', 'branch': options['branch'], 'pr_url': None} if options.get('branch') else None

    def push(self, directory, git_info, command=''):
        ok = self.push_ok()
        self.pushes.append((self.clock.t, ok))
        return (True, '') if ok else (False, 'remote: connection refused')

    def advise(self, advisor, prompt, crew_dir, info=None):
        """The advisor (a `claude -p` run in real life): approves or revises plans, answers blockers, picks a next goal."""
        r = self.rng.random()
        if 'review its plan' in prompt:
            return fenced({'verdict': 'approve' if r < 0.7 else 'changes', 'changes': ['smaller steps']}), None, ''
        if 'is blocked' in prompt:
            return fenced({'decision': 'retry' if r < 0.6 else 'human', 'note': 'try the other way'}), None, ''
        if 'has finished its goal' in prompt:
            return fenced({'next': r < 0.5, 'goal': 'The next goal.', 'branch': 'kovan/next-%d' % self.ticks,
                           'reason': 'roadmap'}), None, ''
        return '', None, 'unknown question'

    def ci_wait(self, directory, options, git_info, sha, still_wanted, poll=20, first_seen_limit=300, sleep=None):
        """The CI on a pushed commit: mostly green, sometimes red, now and then no result at all."""
        if not still_wanted():
            return None
        r = self.rng.random()
        return ci.Status('green' if r < 0.8 else 'red' if r < 0.95 else 'none', 'pipeline #%d' % self.ticks, 'a job failed')

    def turn_seconds(self, s):
        role = self.role_of(s)
        base = {'developer': 40, 'reviewer': 15, 'planner': 15}.get(role, 10) * 60
        if self.rng.random() < self.long_turns:
            return 4 * HOUR                     # longer than kovan waits for a reply (REPLY_TIMEOUT)
        return base * self.rng.uniform(0.5, 1.5)

    def role_of(self, s):
        roles = (self.crew or {}).get('roles') or {}
        return next((r for r, sid in roles.items() if sid == s.sid), None)

    def answer(self, s):
        c = self.crew
        wait = c.get('wait') or {}
        role = self.role_of(s)
        step = wait.get('step') if role and wait.get('role') == role else None
        if self.meter.five >= 100 or self.rng.random() < self.limit_hits:
            return LIMIT_TEXT                       # the account hit the limit: the turn ends with Claude Code's line
        self.meter.turn(role)
        if self.script.get(step):
            return self.script[step].pop(0)
        if self.rng.random() < self.no_json:
            return 'I looked at it and I think it is fine.'      # no JSON: kovan asks once more, then blocks
        if step == 'ideas':
            return fenced({'ideas': [{'title': 'Idea %d' % i, 'summary': 'x', 'total': 70} for i in range(2)]})
        if step == 'plan':
            return fenced({'summary': 'Simulated plan.', 'check_command': '', 'milestones': [
                {'title': 'Step %d' % (i + 1), 'goal': 'Do step %d.' % (i + 1), 'acceptance': ['works']}
                for i in range(self.milestones)]})
        if step == 'develop':
            if self.rng.random() < self.block:
                return fenced({'status': 'blocked', 'summary': 'stuck', 'blocker': 'need a decision'})
            return fenced({'status': 'done', 'summary': 'Implemented it.', 'files': ['app.py']})
        if step == 'review':
            if self.rng.random() < self.reject:
                return fenced({'verdict': 'changes', 'summary': 'Needs a test.', 'issues': []})
            return fenced({'verdict': 'approve', 'summary': 'Good.', 'issues': [], 'commit_message': 'feat: a step'})
        if step == 'replan':
            if self.rng.random() < self.block:
                return fenced({'action': 'escalate', 'reason': 'unclear', 'question': 'Which database?'})
            if self.rng.random() < self.amend:
                return fenced({'action': 'amend', 'reason': 'tighter', 'milestones': [
                    {'title': 'Amended %d' % i, 'goal': 'x', 'acceptance': ['works']} for i in range(self.rng.randint(1, 2))]})
            return fenced({'action': 'continue', 'reason': 'on track'})
        if step == 'test' and self.rng.random() < self.reject:
            return fenced({'status': 'fail', 'summary': 'a test fails', 'failures': 'test_x'})
        return fenced({'status': 'done', 'verdict': 'approve', 'summary': 'ok', 'findings': []})

    def late_notes(self, s, text):
        """A message to a role carries every note that waits for it (for it or everyone, for now or no milestone)."""
        c, role = self.crew, self.role_of(s)
        if not c or not role or text.startswith('Operator note: '):
            return
        plan = (c.get('plan') or {}).get('milestones') or []
        current = plan[c['current']]['id'] if 0 <= c.get('current', 0) < len(plan) else None
        late = [n['text'] for n in c.get('notes') or [] if not n['delivered'] and n.get('role') in (None, role)
                and n.get('milestone') in (None, current)]
        if late:
            self.problems.append('%s got a message without the notes that wait for it: %s (%s)' % (role, late, text[:60]))

    def finish_turns(self):
        for s in list(server.MANAGER.sessions.values()):
            if s.status == 'working' and s.due is not None and s.due <= self.clock.t:
                s.finish(self.answer(s))

    # ---- driving
    def start(self, mode='goal', team=None, **opts):
        options = {'check': '', 'plan_approval': False, 'replan': 'auto', 'scout': False, 'trace': True}
        options.update(opts)
        self.crew = self.crews.create('Sim crew', 'Build a simulated thing.', 'tools', mode, self.work, options, team=team)
        self.before = crew.invariant_state(self.crew)
        self.check('create')
        return self.crew

    def at(self, t, fn):
        self.events.append((t, fn))
        self.events.sort(key=lambda e: e[0])

    def check(self, where):
        c = self.crew
        broken = crew.check_invariants(c, self.before) + self.problems
        if broken:
            self.test.fail('%s at %s after %s (%s / %s): %s\n%s' % (
                broken, _time.strftime('%d.%m %H:%M', _time.localtime(self.clock.t)), where, c['phase'], c.get('step'),
                self.trail[-12:], [b['text'][:90] for b in c['board'][-6:]]))
        self.before = crew.invariant_state(c)

    def log(self, what):
        """What happened lately, for the failure message."""
        self.trail.append((_time.strftime('%d %H:%M', _time.localtime(self.clock.t)), what))

    def run_jobs(self):
        for _ in range(50):
            if not self.jobs.queue:
                return
            if self.job_delay and self.rng.random() < self.job_delay:
                return                              # the background step takes longer: it ends at a later tick
            ready = [j for j in self.jobs.queue if j[0] != self.hold]
            if not ready:
                return
            self.jobs.queue.remove(ready[0])
            name, fn = ready[0]
            self.log('job ' + name)
            self._active = self.clock.t
            fn()
            self.check('job ' + name)

    def step(self):
        self.clock.t += self.tick
        self.ticks += 1
        while self.events and self.events[0][0] <= self.clock.t:
            _, fn = self.events.pop(0)
            fn()
            self.check('event')
        self.finish_turns()
        self.crews.tick()
        self.check('tick')
        self.run_jobs()
        self.watch()

    def watch(self):
        """Liveness: a crew that should be working (or whose advisor should be deciding) never sits for hours with
        nothing running — no role turn, no background step, no new boardroom line."""
        c = self.crew
        board = len(c['board']) and c['board'][-1]['id']
        busy = self.jobs.queue or any(s.status == 'working' for s in server.MANAGER.sessions.values())
        if busy or board != self._last_board or c['phase'] != self._last_phase:
            self._last_board, self._last_phase, self._active = board, c['phase'], self.clock.t
            return
        expected = c['phase'] in crew.WORKING or (c['phase'] == 'plan_review' and (
            c.get('advising') or c.get('reason') == 'the advisor is reading the plan'))
        if expected and self.clock.t - self._active > 3 * HOUR:
            self.test.fail('stuck: %s / %s since %s with nothing running (%s)' % (
                c['phase'], c.get('step'), _time.strftime('%d %H:%M', _time.localtime(self._active)), c.get('reason')))

    def run(self, until_t, stop=None):
        while self.clock.t < until_t:
            self.step()
            if stop and stop(self.crew):
                return True
        return False

    def restart(self, sessions_survive=False, down=0):
        """kovan restarts after ``down`` seconds off: background steps die with it, the crews load from the state dir;
        the role sessions are gone too, or kept running by the session holder."""
        self.log('restart')
        self.restarted = True
        self.jobs.queue.clear()
        self.clock.t += down
        self._active = self.clock.t
        if not sessions_survive:
            server.MANAGER.restart()
        self.crews = SimCrews(self, self.state)
        self.crew = self.crews.items[self.crew['id']]
        self.check('restart')

    def act(self, action, feedback=''):
        self.log(action)
        try:
            self.crews.act(self.crew['id'], action, feedback)
        except server.KovanError:
            return False
        self.check(action)
        return True

    def pick(self, index):
        self.log('pick')
        self.crews.act(self.crew['id'], 'pick', index=index)
        self.check('pick')

    def note(self, text, role=None, milestone=None):
        self.log('note ' + text)
        self.crews.note(self.crew['id'], text, role, milestone)
        self.note_at[text], self.note_time[text] = len(self.prompts), self.clock.t
        self.check('note')

    def reports(self):
        return [b for b in self.crew['board'] if b['kind'] == 'report']


class InvariantTests(unittest.TestCase):
    def test_broken_states_are_named(self):
        ok = {'phase': 'building', 'step': 'develop', 'current': 0, 'notes': [], 'board': [], 'options': {},
              'plan': {'milestones': [{'id': 'm1', 'status': 'active'}, {'id': 'm2', 'status': 'pending'}]}}
        self.assertEqual(crew.check_invariants(ok), [])
        for change, words in (({'phase': 'paused', 'paused_from': 'building', 'pause_kind': 'quota'}, 'without resume_at'),
                              ({'phase': 'paused', 'paused_from': 'paused', 'reason': 'paused by you'}, 'paused from'),
                              ({'resume_at': 1}, 'pause left over'),
                              ({'phase': 'plan_review', 'wait': {'role': 'planner', 'step': 'plan'}}, 'waiting for a role'),
                              ({'current': 5}, 'outside the plan'),
                              ({'git': {'unpushed': -1}}, 'unpushed'),
                              ({'phase': 'blocked'}, 'without a reason'),
                              ({'phase': 'done'}, 'work left')):
            broken = crew.check_invariants(dict(ok, **change))
            self.assertTrue(any(words in b for b in broken), (change, broken))
        two = dict(ok, plan={'milestones': [{'id': 'm1', 'status': 'active'}, {'id': 'm2', 'status': 'active'}]})
        self.assertIn('2 active milestones', crew.check_invariants(two))
        before = crew.invariant_state(dict(ok, phase='paused', paused_from='planning',
                                           notes=[{'ts': 1, 'text': 'x', 'delivered': True}]))
        later = dict(ok, notes=[{'ts': 1, 'text': 'x', 'delivered': False}])
        self.assertEqual(crew.check_invariants(later, before),
                         ['moved from paused to building', '1 delivered note(s) became undelivered'])
        self.assertEqual(crew.check_invariants(dict(ok, phase='milestone_review', reason='continue to the next milestone'),
                                               crew.invariant_state(dict(ok, phase='planning'))),
                         ['moved from planning to milestone_review'])


class RegressionTests(unittest.TestCase):
    """The bugs the simulations found, one scenario each."""

    def sim(self, milestones=2, **opts):
        sim = Sim(self, local(0, '10:00', BASE))
        self.addCleanup(sim.close)
        sim.milestones = milestones
        sim.start(**opts)
        return sim

    def hold_until_job(self, sim, name):
        """Run with the background steps held until ``name`` is queued (it stays queued)."""
        sim.hold = name
        self.assertTrue(sim.run(sim.clock.t + DAY, stop=lambda c: any(n == name for n, _ in sim.jobs.queue)))
        sim.hold = None

    def test_a_pause_during_the_commit_holds_after_a_clean_milestone(self):
        # The commit step ends a clean milestone by moving to the next one; it used to set the crew building again.
        sim = self.sim()
        self.hold_until_job(sim, 'crew-commit')
        sim.act('pause')
        sim.run_jobs()
        c = sim.crew
        self.assertEqual((c['phase'], c['paused_from'], c['current'], c['step']), ('paused', 'building', 1, 'develop'))
        prompts = len(sim.prompts)
        sim.run(sim.clock.t + 2 * HOUR)
        self.assertEqual(len(sim.prompts), prompts)                  # nothing starts while paused
        sim.act('resume')
        sim.run(sim.clock.t + 3 * HOUR, stop=lambda c: 'Milestone 2 of 2' in sim.prompts[-1][1])
        self.assertIn('Milestone 2 of 2', sim.prompts[-1][1])

    def test_a_stop_during_the_commit_holds(self):
        sim = self.sim(milestone_approval=True)
        self.hold_until_job(sim, 'crew-commit')
        sim.act('stop')
        sim.run_jobs()
        self.assertEqual(sim.crew['phase'], 'stopped')               # not milestone_review, not building
        prompts = len(sim.prompts)
        sim.run(sim.clock.t + 2 * HOUR)
        self.assertEqual((sim.crew['phase'], len(sim.prompts)), ('stopped', prompts))

    def test_a_background_step_that_blocks_during_a_pause_blocks_the_crew(self):
        # A blocker needs you anyway: it ends the pause, with its reason (and no pause left over).
        sim = self.sim(branch='kovan/sim', push=True, push_command='push {branch}', ci=True, ci_command='ci {sha}')
        sim.push_ok = lambda: False
        self.hold_until_job(sim, 'crew-commit')
        sim.act('pause')
        sim.run_jobs()
        c = sim.crew
        self.assertEqual((c['phase'], c['reason'], c.get('paused_from'), c.get('pause_kind')),
                         ('blocked', 'push failed: remote: connection refused', None, None))

    def test_no_task_while_paused_and_no_pause_from_a_pause(self):
        # The diff step built the Reviewer's task after you paused: the task went out anyway, and outside the working
        # hours the crew "paused" from its pause, so resume left it paused and a second resume restarted planning.
        sim = self.sim()
        self.hold_until_job(sim, 'crew-diff')
        sim.act('pause')
        c = sim.crew
        c['options']['hours'] = {'days': list(range(7)), 'start': '01:00', 'end': '02:00'}     # the shift is over
        sim.run_jobs()
        self.assertEqual((c['phase'], c['paused_from'], c['pause_kind']), ('paused', 'building', None))
        self.assertFalse(any('Review it.' in p for _, p in sim.prompts))
        sim.act('resume')
        sim.run(sim.clock.t + 600, stop=lambda c: c['phase'] == 'paused')
        self.assertEqual((c['phase'], c['paused_from'], c['pause_kind']), ('paused', 'building', 'hours'))
        sim.crews.update_options(c['id'], {'hours': None})
        sim.run(sim.clock.t + HOUR, stop=lambda c: any('Review it.' in p for _, p in sim.prompts))
        self.assertTrue(any('Review it.' in p for _, p in sim.prompts))

    def test_a_note_for_the_planner_during_the_last_milestone_gets_a_turn(self):
        sim = self.sim(milestones=1)
        sim.run(sim.clock.t + DAY, stop=lambda c: (c.get('wait') or {}).get('step') == 'develop')
        sim.note('Record the follow-ups.', 'planner')
        sim.run(sim.clock.t + DAY, stop=lambda c: c['phase'] == 'done')
        self.assertEqual(sim.crew['phase'], 'done')
        replans = [p for _, p in sim.prompts if 'just finished' in p]
        self.assertEqual(len(replans), 1)
        self.assertIn('Record the follow-ups.', replans[0])
        self.assertEqual(sim.deliveries['Record the follow-ups.'], 1)

    def advised(self):
        sim = self.sim(approver='advisor', advisor={'name': 'Advisor'}, plan_approval=True)
        self.hold_until_job(sim, 'crew-advisor')
        self.assertEqual((sim.crew['phase'], sim.crew['reason']), ('plan_review', 'the advisor is reading the plan'))
        return sim

    def test_a_restart_while_the_advisor_reads_the_plan_asks_it_again(self):
        # The advisor's reading died with kovan and nothing asked again: the plan sat in review, the operator only watching.
        sim = self.advised()
        sim.restart()
        self.assertTrue(sim.run(sim.clock.t + 2 * HOUR, stop=lambda c: c['phase'] == 'building'))

    def test_a_pause_while_the_advisor_reads_the_plan_asks_it_again_on_resume(self):
        sim = self.advised()
        sim.act('pause')
        sim.run_jobs()                                                # the answer comes while the crew is paused
        self.assertEqual((sim.crew['phase'], sim.crew['paused_from']), ('paused', 'plan_review'))
        sim.act('resume')
        self.assertTrue(sim.run(sim.clock.t + 2 * HOUR, stop=lambda c: c['phase'] == 'building'))

    def test_a_crew_that_waits_for_you_still_says_why_after_a_pause(self):
        sim = self.sim()
        sim.block = 1.0
        sim.run(sim.clock.t + DAY, stop=lambda c: c['phase'] == 'blocked')
        reason = sim.crew['reason']
        self.assertTrue(reason.startswith('Developer needs you: need a decision'))
        sim.act('pause')
        sim.act('resume')
        self.assertEqual((sim.crew['phase'], sim.crew['reason']), ('blocked', reason))

    def escalated(self):
        sim = self.sim(replan='always')
        sim.script['replan'] = [fenced({'action': 'escalate', 'reason': 'unclear', 'question': 'Which database?'})]
        sim.run(sim.clock.t + DAY, stop=lambda c: c['phase'] == 'blocked')
        self.assertEqual(sim.crew['reason'], 'Planner asks: Which database?')
        return sim

    def test_after_the_planner_escalates_retry_asks_it_again_and_keeps_the_finished_milestone(self):
        # Retry sent the finished milestone back to its Developer: it was done, and committed, a second time.
        sim = self.escalated()
        first = sim.crew['plan']['milestones'][0]
        sim.act('retry', 'Use SQLite.')
        sim.run(sim.clock.t + DAY, stop=lambda c: c['phase'] == 'done')
        self.assertEqual((sim.crew['phase'], first['status']), ('done', 'done'))
        self.assertEqual(set(sim.completed.values()), {1})
        self.assertEqual(len(sim.git.commits), 2)
        replans = [p for _, p in sim.prompts if 'just finished' in p]
        self.assertIn('The operator says:\nUse SQLite.', replans[1])
        self.assertFalse(any('Milestone 1 of 2' in p for _, p in sim.prompts[2:]), 'milestone 1 again')

    def test_skipping_after_the_planner_escalates_keeps_the_finished_milestone(self):
        sim = self.escalated()
        sim.act('skip')
        self.assertEqual([m['status'] for m in sim.crew['plan']['milestones']], ['done', 'pending'])
        sim.run(sim.clock.t + DAY, stop=lambda c: c['phase'] == 'done')
        self.assertEqual([m['status'] for m in sim.crew['plan']['milestones']], ['done', 'done'])

    def test_your_action_is_saved_before_a_restart(self):
        # The next goal (and a rename, a retry's feedback) changed the crew after its boardroom line was saved: a restart
        # right after brought the finished crew back with its old goal.
        sim = self.sim(milestones=1)
        sim.run(sim.clock.t + DAY, stop=lambda c: c['phase'] == 'done')
        sim.crews.act(sim.crew['id'], 'next', 'The next goal.')
        sim.crews.act(sim.crew['id'], 'rename', name='Renamed crew')
        sim.restart()
        self.assertEqual((sim.crew['phase'], sim.crew['goal'], sim.crew['name']), ('planning', 'The next goal.', 'Renamed crew'))

    def test_a_deleted_crew_stays_deleted(self):
        # A background step that ended after you deleted the crew saved it again: it came back on the next start.
        sim = self.sim()
        self.hold_until_job(sim, 'crew-commit')
        cid = sim.crew['id']
        sim.crews.act(cid, 'delete')
        sim.run_jobs()
        self.assertEqual([f for f in os.listdir(os.path.join(sim.state, 'crews')) if f.startswith(cid)], [])
        self.assertNotIn(cid, SimCrews(sim, sim.state).items)

    def test_a_restart_while_the_advisor_reads_a_blocker_asks_it_again(self):
        # The blocker went to you instead: the request was taken off the crew before the advisor had answered.
        sim = self.sim(approver='advisor', advisor={'name': 'Advisor'}, plan_approval=True)
        sim.script['develop'] = [fenced({'status': 'blocked', 'summary': 'stuck', 'blocker': 'which port?'})]
        sim.script['plan'] = [fenced({'summary': 'One step.', 'milestones': [{'title': 'Step 1', 'goal': 'x'}]})] * 4
        sim.run(sim.clock.t + DAY, stop=lambda c: (c.get('wait') or {}).get('step') == 'develop')
        sim.hold = 'crew-advisor'
        sim.run(sim.clock.t + DAY, stop=lambda c: c['phase'] == 'blocked' and sim.jobs.queue)
        self.assertEqual(sim.crew['unblock']['blocker'], 'which port?')
        sim.restart()
        sim.hold = None
        asked = []
        sim.advise = lambda advisor, prompt, crew_dir, info=None: (asked.append(prompt), (fenced(
            {'decision': 'retry', 'note': 'use 8080'}), None, ''))[1]
        with mock.patch.object(crew, 'advise', sim.advise):
            sim.run(sim.clock.t + HOUR, stop=lambda c: c['phase'] == 'building')
        self.assertEqual(sim.crew['phase'], 'building')
        self.assertIn('which port?', asked[0])
        self.assertNotIn('unblock', sim.crew)

    def test_stopping_a_paused_crew_clears_the_pause(self):
        sim = self.sim(start_at=int((local(0, '10:00', BASE) + 3 * HOUR) * 1000))
        self.assertEqual(sim.crew['pause_kind'], 'scheduled')
        sim.act('stop')
        self.assertEqual((sim.crew['phase'], sim.crew['pause_kind'], sim.crew['resume_at']), ('stopped', None, None))


class LongRunTests(unittest.TestCase):
    """Three nights of a crew with working hours 02:00–07:00: two 5-hour walls, a weekly pause, a restart, notes left
    while paused, a failed push and its retry."""

    def test_three_nights(self):
        sim = Sim(self, local(0, '01:30', BASE), rng=random.Random(7), tick=60)
        self.addCleanup(sim.close)
        sim.milestones = 9
        sim.meter.week, sim.meter.week_reset = 70, local(2, '05:00', BASE)
        sim.reject = 0.0
        hours = {'days': list(range(7)), 'start': '02:00', 'end': '07:00'}
        c = sim.start(hours=hours, quota_pause=90, weekly_pause=95, branch='kovan/sim', push=True,
                      push_command='push {branch}')
        sim.step()
        self.assertEqual((c['phase'], c['pause_kind']), ('paused', 'hours'))     # created before the shift
        sim.at(local(0, '12:00', BASE), lambda: sim.note('Keep the public API unchanged.'))      # resting
        # night 2: other sessions of the account used the 5-hour window from 23:30, so it resets at 04:30 — within the
        # shift; the pushes fail until 03:40 and the push retried when the crew resumes gets through; kovan restarts
        sim.at(local(0, '23:30', BASE), lambda: sim.meter.use(55))
        sim.push_ok = lambda: not local(1, '02:00', BASE) <= sim.clock.t < local(1, '03:40', BASE)
        sim.at(local(1, '05:40', BASE), sim.restart)
        # night 3: the 7-day window reaches 95% and resets at 05:00
        notes = []

        def note_when_paused(c):
            if c['phase'] == 'paused' and c.get('pause_kind') == 'quota' and not notes:
                notes.extend(['Log every retry.', 'Add a step for the changelog.'])
                sim.note(notes[0], 'developer')
                sim.note(notes[1], 'planner')

        sim.run(local(2, '08:00', BASE), stop=note_when_paused)
        c = sim.crew
        texts = [b['text'] for b in c['board']]
        self.assertEqual(c['phase'], 'done', (c.get('step'), c.get('reason'), texts[-8:]))
        plan = c['plan']['milestones']
        self.assertTrue(all(m['status'] == 'done' for m in plan), [m['status'] for m in plan])
        self.assertEqual(set(sim.completed), {m['id'] for m in plan})
        self.assertEqual(set(sim.completed.values()), {1}, sim.completed)             # each milestone once
        self.assertEqual(len(sim.git.commits), len(plan))
        # the walls and pauses really happened: a 5-hour wall that resets after the shift (night 1), one that resets
        # within it (night 2), the 7-day wall (night 3)
        self.assertGreaterEqual(len([t for t in texts if t.startswith('Pausing: the 5-hour')]), 2, texts)
        self.assertTrue(any(t.startswith('Pausing: the 5-hour') and t.endswith('I will resume at 04:30.') for t in texts))
        self.assertTrue(any(t.startswith('Pausing: the 7-day') for t in texts))
        self.assertGreaterEqual(texts.count('Usage window reset — resuming.'), 3)
        self.assertGreaterEqual(texts.count('Working hours — resuming.'), 2)
        # the failed push reached the server with a retry
        self.assertIn(False, [ok for _, ok in sim.pushes])
        self.assertTrue(any(t.startswith('Pushed kovan/sim — the commits of 1 milestone(s)') for t in texts), texts)
        self.assertEqual(c['git'].get('unpushed', 0), 0)
        # every note once; the Planner's note had its turn
        self.assertEqual(len(notes), 2)
        for text in ['Keep the public API unchanged.'] + notes:
            self.assertEqual(sim.deliveries[text], 1, (text, sim.deliveries))
        self.assertTrue(all(n['delivered'] for n in c['notes']))
        self.assertIn('Add a step for the changelog.', [p for _, p in sim.prompts if 'just finished' in p][0])
        # one report per worked shift, sent when the shift ended; none repeated by the restart
        reports = sim.reports()
        self.assertEqual(len(reports), 3, [r['text'] for r in reports])
        for day, r in enumerate(reports):
            self.assertTrue(0 <= r['ts'] - local(day, '07:00', BASE) * 1000 <= 60000, (day, r['text']))
            self.assertTrue(crew.worked(c, local(day, '02:00', BASE), local(day, '07:00', BASE)))
        # no busy loop: bounded saves and board lines per simulated hour
        hours_run = (sim.clock.t - local(0, '01:30', BASE)) / HOUR
        self.assertLess(sim.saves / hours_run, 10, sim.saves)
        self.assertLessEqual(max(sim.save_hours.values()), 26, 'busy loop?')
        self.assertLessEqual(busiest_hour(c), 26, 'busy loop?')
        self.assertLess(len(c['board']), crew.BOARD_LIMIT)


class RandomRunTests(unittest.TestCase):
    """Short runs with random events from a seeded generator: pauses and resumes, notes for any role and milestone,
    restarts, rejections, blockers, usage walls, failing pushes, working hours that change."""
    RUNS = 200

    def test_random_runs(self):
        failures = []
        for seed in range(self.RUNS):
            try:
                self.one(random.Random(seed))
            except AssertionError as e:
                failures.append('seed %d: %s' % (seed, str(e)[:1500]))
                if len(failures) >= 3:
                    break
        self.assertFalse(failures, '\n\n'.join(failures))

    def one(self, rng):
        sim = Sim(self, local(rng.randrange(7), '%02d:%02d' % (rng.randrange(24), rng.randrange(60)), BASE), rng=rng,
                  tick=rng.choice((120, 300, 300)), job_delay=rng.choice((0, 0.3, 0.7)))
        try:
            self.drive(sim, rng)
        finally:
            sim.close()

    def drive(self, sim, rng):
        sim.milestones = rng.randint(1, 4)
        sim.reject, sim.block, sim.limit_hits = rng.choice((0, 0.2, 0.4)), rng.choice((0, 0, 0.1)), rng.choice((0, 0, 0.05))
        sim.amend, sim.no_json, sim.long_turns = rng.choice((0, 0, 0.3)), rng.choice((0, 0, 0.1)), rng.choice((0, 0, 0, 0.05))
        sim.meter.week, sim.meter.week_reset = rng.choice((0, 60, 90)), sim.clock.t + rng.randrange(1, 3 * DAY)
        start = rng.random()
        hours = None if start < 0.4 else {'days': sorted(rng.sample(range(7), rng.randint(3, 7))),
                                          'start': '%02d:00' % rng.randrange(0, 12), 'end': '%02d:30' % rng.randrange(13, 24)}
        opts = dict(hours=hours, quota_pause=rng.choice((80, 90, 100)), weekly_pause=rng.choice((90, 95, 100)),
                    replan=rng.choice(('auto', 'always')), max_attempts=rng.choice((2, 3)),
                    milestone_approval=rng.random() < 0.2, plan_approval=rng.random() < 0.3, tester=rng.random() < 0.2,
                    team=rng.choice((None, None, ['security'], ['docs'], ['performance', 'security'])))
        if rng.random() < 0.5:
            opts.update(branch='kovan/sim', push=True, push_command='push {branch}', pr=rng.random() < 0.3,
                        ci=rng.random() < 0.3, ci_command='ci-status {sha}')
            fail_until = sim.clock.t + rng.randrange(0, DAY)
            sim.push_ok = lambda: sim.clock.t >= fail_until or rng.random() < 0.3
        if rng.random() < 0.25:
            opts.update(approver='advisor', advisor={'name': 'Advisor'}, plan_approval=True, auto_next=rng.random() < 0.5)
        if rng.random() < 0.15:
            opts['start_at'] = int((sim.clock.t + rng.randrange(600, 6 * HOUR)) * 1000)
        c = sim.start(mode='ideas' if rng.random() < 0.1 else 'goal', **opts)
        began = sim.clock.t
        end = began + rng.choice((1, 2)) * DAY
        n_notes, next_given = 0, False
        while sim.clock.t < end and c['phase'] not in crew.FINISHED:
            sim.step()
            c = sim.crew
            if c['phase'] == 'done' and not next_given and rng.random() < 0.5:
                next_given = True               # you give the finished crew its next goal (on a new branch)
                sim.log('next')
                sim.crews.act(c['id'], 'next', 'The next goal.', branch='kovan/next' if c.get('git') else None)
                sim.check('next')
            if c['phase'] in crew.FINISHED:
                break
            r = rng.random()
            phase = c['phase']
            if phase == 'blocked' and r < 0.3:
                sim.act('retry' if rng.random() < 0.7 else 'skip')
            elif phase == 'plan_review' and r < 0.5 and not sim.crews.advisor_approves(c):
                sim.act('approve' if rng.random() < 0.8 else 'revise', 'smaller')
            elif phase == 'milestone_review' and r < 0.5:
                sim.act('continue')
            elif phase == 'choosing' and r < 0.4:
                sim.pick(0)
            elif phase == 'choosing' and r < 0.5:
                sim.act('more_ideas', 'smaller ones')
            elif phase == 'paused' and c.get('reason') == 'paused by you' and r < 0.2:
                sim.act('resume')
            elif r < 0.03:
                sim.act('pause')
            elif r < 0.06:
                plan = (c.get('plan') or {}).get('milestones') or []
                role = rng.choice((None, None, 'developer', 'reviewer', 'planner'))
                ms = rng.choice([None, None] + [m['id'] for m in plan if m['status'] in ('pending', 'active')])
                n_notes += 1
                sim.note('note %d' % n_notes, role, ms)
            elif r < 0.065:
                sim.restart(sessions_survive=rng.random() < 0.4, down=rng.choice((0, 0, 600, 3 * HOUR, 13 * HOUR)))
                c = sim.crew
            elif r < 0.067:
                sim.meter.use(rng.choice((30, 60, 100)), rng.choice((0, 10)))
            elif r < 0.068:
                key = rng.choice(('quota_pause', 'weekly_pause'))
                sim.crews.update_options(c['id'], {key: rng.choice((80, 90, 95, 100))})
                sim.check('settings')
            elif r < 0.07:
                if hours:
                    sim.crews.update_options(c['id'], {'hours': dict(hours, end='%02d:%02d' % (rng.randrange(13, 24),
                                                                                               rng.randrange(60)))})
                    sim.check('settings')
            elif r < 0.0702:
                sim.act('stop')
        self.assertTrue(all(v <= 1 for v in sim.completed.values()), ('milestone completed twice', sim.completed))
        self.assertTrue(all(v <= 1 for v in sim.deliveries.values()), ('note delivered twice', sim.deliveries))
        self.assertTrue(all(v == 1 for v in sim.reported.values()), ('a shift reported twice', sim.reported))
        hours_run = max((sim.clock.t - began) / HOUR, 1)
        self.assertLess(sim.saves / hours_run, 20, ('busy loop?', sim.saves, hours_run))
        self.assertLessEqual(max(sim.save_hours.values()), 26, ('busy loop?', sim.save_hours.most_common(3)))
        self.assertLessEqual(busiest_hour(c), 26, 'busy loop?')
        if c['phase'] == 'done':
            last = max((n for n, (sid, p) in enumerate(sim.prompts) if 'Review it.' in p), default=-1)
            done = {m['id'] for m in c['plan']['milestones'] if m['status'] == 'done'}
            for n in c['notes']:
                # a note for everyone, left before the last task; a note for the Planner, left for any milestone that
                # was finished (one that was skipped, or ended before a role got another task, may keep its note)
                if n.get('milestone') is None and n.get('role') is None and sim.note_at[n['text']] < last or \
                        n.get('role') == 'planner' and n.get('milestone') in {None} | done and \
                        c['plan']['milestones'][-1]['status'] == 'done' and \
                        sim.note_time[n['text']] < sim.done_at.get(c['plan']['milestones'][-1]['id'], 0):
                    self.assertTrue(n['delivered'], ('note never delivered', n, c['phase']))
        if c['phase'] == 'done':
            plan = c['plan']['milestones']
            self.assertTrue(all(m['status'] in ('done', 'skipped') for m in plan))
            self.assertEqual(sim.completed.keys(), {m['id'] for m in plan if m['status'] == 'done'}
                             | (sim.completed.keys() - {m['id'] for m in plan}))


if __name__ == '__main__':
    unittest.main()
