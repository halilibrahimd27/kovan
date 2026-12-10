"""New departments (Faz 3): frontend and backend developers share the milestones the Planner gives them; a DevOps
engineer works after them; the Product crew template seats them all.

    python -m unittest tests.test_departments -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kovan import crew, crew_text  # noqa: E402
from test_crews import PY, CrewTestCase, fenced  # noqa: E402


class DepartmentTests(CrewTestCase):
    def product(self, **opts):
        options = {'check': '%s -c "import sys; sys.exit(0)"' % PY, 'plan_approval': False, 'replan': 'auto',
                   'scout': False, 'tester': True}       # the template's Tester is the dialog's default
        options.update(opts)
        return self.crews.create('Shop', 'Build a tiny shop.', '', 'goal', self.work, options, template='product')

    def plan(self):
        return {'summary': 'API, then the page.', 'stack': 'Python', 'check_command': '',
                'milestones': [{'title': 'Orders API', 'goal': 'Add the orders endpoint.', 'acceptance': ['GET /orders works'],
                                'owner': 'backend'},
                               {'title': 'Orders page', 'goal': 'Show the orders.', 'acceptance': ['page lists orders'],
                                'owner': 'frontend'},
                               {'title': 'Wiring', 'goal': 'Glue.', 'acceptance': ['it runs'], 'owner': 'nobody'}]}

    def build(self, c, seat, name):
        self.drive(c, self.waiting_on(c, seat))
        with open(os.path.join(self.work, name), 'w') as f:
            f.write('x = 1\n')
        self.role(c, seat).reply(fenced({'status': 'done', 'summary': 'Wrote %s.' % name, 'files': [name]}))

    def pass_milestone(self, c, msg):
        self.drive(c, self.waiting_on(c, 'tester'))
        self.role(c, 'tester').reply(fenced({'status': 'pass', 'summary': 'Covered.', 'tests': []}))
        self.drive(c, self.waiting_on(c, 'devops'))
        self.assertIn('You are the DevOps engineer', self.role(c, 'devops').sent[0])
        self.role(c, 'devops').reply(fenced({'status': 'done', 'summary': 'Nothing to change.', 'files': []}))
        self.drive(c, self.waiting_on(c, 'reviewer'))
        self.role(c, 'reviewer').reply(fenced({'verdict': 'approve', 'summary': 'Good.', 'issues': [],
                                               'commit_message': msg}))

    def test_the_planner_gives_milestones_to_the_frontend_and_backend_developers(self):
        c = self.product()
        self.assertEqual([r['key'] for r in c['team']], ['frontend', 'backend', 'devops'])
        self.assertTrue(crew.TEMPLATES['product']['tester'])
        self.drive(c, self.waiting_on(c, 'planner'))
        task = self.role(c, 'planner').sent[0]
        self.assertIn('Frontend developer (builds the milestones you make it the owner of)', task)
        self.assertIn('DevOps engineer (works after the Developer)', task)
        self.assertIn('"owner": "frontend" | "backend" | "developer"', task)
        self.assertIn('"owner" is who builds the milestone: "frontend" (Frontend developer), "backend" (Backend '
                      'developer), or "developer"', task)
        self.role(c, 'planner').reply(fenced(self.plan()))
        self.build(c, 'backend', 'api.py')
        first = self.role(c, 'backend').sent[0]
        self.assertTrue(first.startswith('You are the Backend developer of a small autonomous software crew.'), first[:80])
        self.assertIn('Your specialty: Your milestones are about the server', first)
        self.assertIn('Milestone 1 of 3: Orders API', first)
        self.assertNotIn('developer', c['roles'])
        self.pass_milestone(c, 'feat: orders api')
        self.build(c, 'frontend', 'page.py')
        self.assertIn('Your specialty: Your milestones are about what the user sees', self.role(c, 'frontend').sent[0])
        self.pass_milestone(c, 'feat: orders page')
        self.build(c, 'developer', 'glue.py')                       # an owner the crew does not have: the Developer
        self.pass_milestone(c, 'feat: wiring')
        self.drive(c, lambda c: c['phase'] == 'done')
        self.assertEqual(self.git_log()[:3], ['feat: wiring', 'feat: orders page', 'feat: orders api'])
        ms = c['plan']['milestones']
        self.assertEqual([m.get('owner') for m in ms], ['backend', 'frontend', 'nobody'])
        self.assertEqual(ms[0]['log'][0]['who'], 'backend')
        texts = [b['text'] for b in c['board']]
        self.assertIn('Milestone 1/3: **Orders API** — Backend developer', texts)
        self.assertIn('Milestone 3/3: **Wiring**', texts)
        self.assertTrue(any(b['speaker'] == 'frontend' and b['kind'] == 'handoff' for b in c['board']))

    def test_a_failed_attempt_goes_back_to_the_owner(self):
        c = self.product(lang='tr', max_attempts=2)
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan()))
        self.build(c, 'backend', 'api.py')
        self.drive(c, self.waiting_on(c, 'tester'))
        self.role(c, 'tester').reply(fenced({'status': 'fail', 'failures': 'GET /orders returns 500'}))
        self.drive(c, lambda c: len(self.role(c, 'backend').sent) == 2)
        self.assertIn('GET /orders returns 500', self.role(c, 'backend').sent[-1])
        self.assertIn('Geri gönderildi: Arka yüz geliştirici (deneme 2/2).', [b['text'] for b in c['board']] +
                      [crew_text.localize(c, b['text']) for b in c['board']])

    def test_crews_without_developers_plan_as_before(self):
        c = self.crews.create('Plain', 'Build a tiny thing.', '', 'goal', self.work,
                              {'plan_approval': False, 'scout': False, 'routing': False})
        self.drive(c, self.waiting_on(c, 'planner'))
        self.assertNotIn('"owner"', self.role(c, 'planner').sent[0])
        self.assertEqual(crew.dev_seat(c, {'owner': 'frontend'}), 'developer')

    def test_a_custom_developer_role(self):
        team = crew.clean_team([{'title': 'Mobile developer', 'job': 'Builds the iOS and Android screens of the app.',
                                 'stage': 'develop'}], 'en')
        self.assertEqual(team[0]['stage'], 'develop')
        self.assertEqual(team[0]['about'], 'builds the milestones the Planner gives it')
        self.assertTrue(crew.writes_code({'team': team}, team[0]['key']))


if __name__ == '__main__':
    unittest.main()
