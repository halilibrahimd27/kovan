"""What the crew page shows next to the plan: waiting notes (and withdrawing one), push evidence, carried findings,
alerts and the usage windows.

    python -m unittest discover -s tests -v
"""
import http.client
import json
import os
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kovan import crew, server  # noqa: E402
from test_crews import CrewTestCase, fenced  # noqa: E402


def ms(i, status='pending', **kw):
    return dict({'id': 'm%d' % i, 'title': 'Step %d' % i, 'status': status, 'attempts': 0}, **kw)


def a_crew(plan, current=0, phase='building', git=None, notes=None, **options):
    return {'id': 'c1', 'phase': phase, 'current': current, 'step': 'develop', 'git': git, 'notes': notes or [],
            'reason': None, 'plan': {'milestones': plan}, 'options': dict(crew.DEFAULT_OPTIONS, **options)}


class NoteScheduleTests(unittest.TestCase):
    def when(self, c):
        return [(n['text'], n['when'], n['why'], n['number']) for n in crew.note_schedule(c)]

    def test_each_rule_of_pending_notes_and_clean(self):
        notes = [{'ts': 1, 'text': 'any', 'role': None, 'delivered': False},
                 {'ts': 2, 'text': 'dev now', 'role': 'developer', 'delivered': False},
                 {'ts': 3, 'text': 'dev later', 'role': 'developer', 'milestone': 'm3', 'delivered': False},
                 {'ts': 4, 'text': 'planner', 'role': 'planner', 'delivered': False},
                 {'ts': 5, 'text': 'planner at 2', 'role': 'planner', 'milestone': 'm2', 'delivered': False},
                 {'ts': 6, 'text': 'gone', 'role': None, 'milestone': 'old', 'delivered': False},
                 {'ts': 7, 'text': 'tester', 'role': 'tester', 'delivered': False},
                 {'ts': 8, 'text': 'planner at 3', 'role': 'planner', 'milestone': 'm3', 'delivered': False},
                 {'ts': 9, 'text': 'sent', 'role': None, 'delivered': True},
                 {'ts': 11, 'text': 'too late', 'role': 'tester', 'milestone': 'm1', 'delivered': False},
                 {'ts': 10, 'text': 'expired', 'role': None, 'delivered': False, 'expired': True}]
        c = a_crew([ms(1, 'done'), ms(2, 'active'), ms(3)], current=1, notes=notes)
        self.assertEqual(self.when(c), [
            ('any', 'next', None, 2),
            ('dev now', 'next', None, 2),
            ('dev later', 'milestone', None, 3),
            ('planner', 'replan', None, 2),           # after the current milestone, even a clean one
            ('planner at 2', 'replan', None, 2),
            ('gone', 'never', 'gone', None),          # its milestone left the plan
            ('tester', 'never', 'role', 2),           # this crew has no Tester
            ('planner at 3', 'replan', None, 3),      # the last milestone still gives a waiting note its turn
            ('too late', 'never', 'past', 1)])        # its milestone is finished

    def test_planner_notes_before_the_plan_and_after_the_last_milestone(self):
        note = {'ts': 1, 'text': 'p', 'role': 'planner', 'delivered': False}
        self.assertEqual(self.when(a_crew([], phase='planning', notes=[note])), [('p', 'planning', None, None)])
        last = a_crew([ms(1, 'done'), ms(2, 'active')], current=1, notes=[note])
        self.assertEqual(self.when(last), [('p', 'replan', None, 2)])         # a Planner turn after the last one
        finished = a_crew([ms(1, 'done'), ms(2, 'done')], phase='done', current=2, notes=[note])
        self.assertEqual(self.when(finished), [('p', 'next_goal', None, None)])

    def test_the_schedule_agrees_with_clean(self):
        """A planner note that the schedule says gets a turn after the milestone keeps clean() from skipping it."""
        crews = crew.Crews.__new__(crew.Crews)
        for milestone in (None, 'm1'):
            note = {'ts': 1, 'text': 'p', 'role': 'planner', 'milestone': milestone, 'delivered': False}
            c = a_crew([ms(1, 'active'), ms(2)], notes=[note])
            self.assertEqual(crew.note_schedule(c)[0]['when'], 'replan')
            self.assertFalse(crews.clean(c, c['plan']['milestones'][0]))
        for milestone in (None, 'm2'):                  # the last milestone: planner_note_waits gives the turn
            note = {'ts': 1, 'text': 'p', 'role': 'planner', 'milestone': milestone, 'delivered': False}
            c = a_crew([ms(1, 'done'), ms(2, 'active')], current=1, notes=[note])
            self.assertEqual(crew.note_schedule(c)[0]['when'], 'replan')
            self.assertTrue(crews.planner_note_waits(c, c['plan']['milestones'][1]))


class PushStateTests(unittest.TestCase):
    def test_a_failed_push_stays_red_until_a_later_push_carries_it(self):
        plan = [ms(1, 'done', commit='a1', done_note=' and pushed'),
                ms(2, 'done', commit='b2', done_note=' (push failed: rejected)'),
                ms(3, 'done', commit='c3', done_note=' (push failed: rejected)'), ms(4, 'active')]
        g = {'branch': 'kovan/x', 'unpushed': 2, 'push_error': 'rejected'}
        c = a_crew(plan, current=3, git=g)
        self.assertEqual(crew.push_states(c), ['pushed', 'unpushed', 'unpushed', None])
        self.assertEqual(crew.push_states(c, retrying=True), ['pushed', 'pushing', 'pushing', None])
        plan[3].update(status='done', commit='d4', done_note=' and pushed')
        g.update(unpushed=0, push_error=None)
        self.assertEqual(crew.push_states(c), ['pushed'] * 4)

    def test_kovans_retry_at_a_pause_counts_as_pushed(self):
        plan = [ms(1, 'done', commit='a1', done_note=' (push failed: offline)'), ms(2)]
        c = a_crew(plan, current=1, git={'branch': 'kovan/x', 'unpushed': 0})
        self.assertEqual(crew.push_states(c), ['pushed', None])

    def test_without_a_branch_only_a_later_push_helps(self):
        plan = [ms(1, 'done', commit='a1', done_note=' (push failed: no route)'),
                ms(2, 'done', commit='b2', done_note=' (nothing to commit)'), ms(3, 'skipped')]
        self.assertEqual(crew.push_states(a_crew(plan, current=3, push=True)), ['unpushed', None, None])
        self.assertEqual(crew.push_states(a_crew(plan, current=3, push=False)), ['local', None, None])

    def test_ci_crews_push_before_the_ci_and_block_on_a_failed_push(self):
        g = {'branch': 'kovan/x'}
        c = a_crew([ms(1, 'done', commit='a1', done_note=''), ms(2, 'active')], current=1, git=g, ci=True)
        c['step'] = 'ci'
        self.assertEqual(crew.push_states(c), ['pushed', 'pushed'])
        c.update(step='commit', phase='blocked', reason='push failed: denied')
        self.assertEqual(crew.push_states(c), ['pushed', 'unpushed'])


class CarriedAndAlertTests(unittest.TestCase):
    def test_carried_findings_are_counted_from_earlier_done_milestones(self):
        notes = {'security': 'Security auditor:\n- [low] a.py: one\n- [medium] two',
                 'docs': 'Docs:\n- [low] README: three'}
        plan = [ms(1, 'done', commit_notes=notes), ms(2, 'skipped', commit_notes=notes), ms(3, 'active')]
        self.assertEqual(crew.carried_count(a_crew(plan, current=2)), 3)
        self.assertEqual(crew.carried_count(a_crew([ms(1, 'active', commit_notes=notes)])), 0)

    def test_a_push_alert_ends_when_the_commits_reach_the_server(self):
        c = a_crew([ms(1)], git={'branch': 'b', 'unpushed': 2})
        c['alert'] = {'id': 'c1-push-1', 'title': 't', 'body': 'b'}
        self.assertEqual(crew.live_alert(c)['id'], 'c1-push-1')
        c['git']['unpushed'] = 0
        self.assertIsNone(crew.live_alert(c))


class NoteCancelTests(CrewTestCase):
    def building(self):
        c = self.new(replan='auto')
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(2)))
        self.drive(c, self.waiting_on(c, 'developer'))
        return c

    def test_detail_lists_waiting_notes_and_one_can_be_withdrawn(self):
        c = self.building()
        self.crews.note(c['id'], 'Keep the README short.', role='reviewer')
        self.crews.note(c['id'], 'Check the second step twice.', role='developer', milestone=2)
        c['notes'][0]['ts'], c['notes'][1]['ts'] = 1000, 2000     # the same millisecond has its own test
        d = self.crews.detail(c)
        self.assertEqual([(n['text'], n['role'], n['when'], n['number']) for n in d['pending_notes']], [
            ('Keep the README short.', 'reviewer', 'next', 1), ('Check the second step twice.', 'developer', 'milestone', 2)])
        self.assertEqual(self.crews.summary(c)['notes_waiting'], 2)
        ts, index = d['pending_notes'][1]['ts'], d['pending_notes'][1]['index']
        self.assertEqual(self.crews.cancel_note(c['id'], ts, index), {'ok': True})
        self.assertEqual([n['text'] for n in self.crews.detail(c)['pending_notes']], ['Keep the README short.'])
        self.assertIn('Note withdrawn before it was delivered: “Check the second step twice.”', c['board'][-1]['text'])
        with self.assertRaises(server.KovanError) as e:
            self.crews.cancel_note(c['id'], ts)                  # already gone
        self.assertEqual(e.exception.status, 409)
        with self.assertRaises(server.KovanError):
            self.crews.cancel_note(c['id'], 'x')
        # a delivered note cannot be withdrawn
        self.assertTrue(self.crews.note(c['id'], 'Now.', role='developer')['delivered'])
        with self.assertRaises(server.KovanError):
            self.crews.cancel_note(c['id'], c['notes'][-1]['ts'])
        # the withdrawn note never reaches the Developer of milestone 2
        self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': 'one', 'files': []}))
        self.drive(c, self.waiting_on(c, 'reviewer'))
        self.assertIn('Keep the README short.', self.role(c, 'reviewer').sent[-1])
        self.assertFalse(any('second step twice' in t for s in server.MANAGER.sessions.values() for t in s.sent))

    def test_two_notes_in_the_same_millisecond(self):
        c = self.building()
        c['notes'] = [{'ts': 5, 'text': 'first', 'role': 'reviewer', 'delivered': False},
                      {'ts': 5, 'text': 'second', 'role': 'reviewer', 'delivered': False},
                      {'ts': 6, 'text': 'third', 'role': 'reviewer', 'delivered': False}]
        self.crews.cancel_note(c['id'], 5, 1)
        self.assertEqual([n['text'] for n in c['notes']], ['first', 'third'])
        self.crews.cancel_note(c['id'], 6, 0)                    # a place that moved: the time stamp decides
        self.assertEqual([n['text'] for n in c['notes']], ['first'])
        self.crews.cancel_note(c['id'], 5, True)                 # not a place
        self.assertEqual(c['notes'], [])

    def test_the_turkish_board_line(self):
        c = self.building()
        c['options']['lang'] = 'tr'
        self.crews.note(c['id'], 'Kısa tut.', role='reviewer')
        self.crews.cancel_note(c['id'], c['notes'][-1]['ts'])
        self.assertEqual(c['board'][-1]['text'], 'Not iletilmeden geri çekildi: “Kısa tut.”')

    def test_usage_view_carries_the_crews_reading_and_the_resets(self):
        c = self.building()
        server.MANAGER.limit = {'five_hour': {'percent': 40, 'resets_at': 4102444800},
                                'seven_day': {'percent': 61, 'resets_at': 4102444900}}
        c.setdefault('usage', {})['seen'] = {'five': 39, 'five_reset': 4102444800, 'week': 60, 'week_reset': 4102444900,
                                             'at': 1}
        u = self.crews.summary(c)['usage']
        self.assertEqual((u['five_now'], u['five_reset'], u['week_now'], u['week_reset']), (40, 4102444800, 61, 4102444900))
        self.assertEqual(u['seen']['five'], 39)


class NoteCancelHttpTests(CrewTestCase):
    """The new endpoint sits behind the same Origin + token checks as every other POST."""

    def setUp(self):
        super().setUp()
        self.saved_http = (server.CREWS, server.CFG.demo)
        server.CREWS, server.CFG.demo = self.crews, False
        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.httpd.allowed_hosts = {'127.0.0.1:%d' % self.port}
        self.httpd.allowed_origins = {'http://127.0.0.1:%d' % self.port}
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        server.CREWS, server.CFG.demo = self.saved_http
        super().tearDown()

    def post(self, body, token=True, origin='own'):
        h = {'Host': '127.0.0.1:%d' % self.port, 'Content-Type': 'application/json'}
        if token:
            h['X-Kovan-Token'] = server.TOKEN
        if origin:
            h['Origin'] = 'http://127.0.0.1:%d' % self.port if origin == 'own' else origin
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        conn.request('POST', '/api/crew/note/cancel', body=json.dumps(body), headers=h)
        r = conn.getresponse()
        data = json.loads(r.read() or b'{}')
        conn.close()
        return r.status, data

    def test_cancel_endpoint_is_guarded(self):
        c = self.new()
        self.crews.note(c['id'], 'Later, please.', role='reviewer')
        body = {'id': c['id'], 'ts': c['notes'][0]['ts'], 'index': 0}
        self.assertEqual(self.post(body, token=False)[0], 403)
        self.assertEqual(self.post(body, origin=None)[0], 403)
        self.assertEqual(self.post(body, origin='http://evil.example')[0], 403)
        self.assertEqual(len(c['notes']), 1)
        self.assertEqual(self.post(body), (200, {'ok': True}))
        self.assertEqual(c['notes'], [])
        self.assertEqual(self.post(body)[0], 409)
        self.assertEqual(self.post({'id': 'nope', 'ts': 1})[0], 404)


if __name__ == '__main__':
    unittest.main()
