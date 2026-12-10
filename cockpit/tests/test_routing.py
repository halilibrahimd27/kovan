"""Departments only when needed and models by the size of the work (Faz 2): the Tester and the gates sit out a change
to documentation only; roles without a model of their own get one by the milestone's size.

    python -m unittest tests.test_routing -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kovan import crew, crew_text, server  # noqa: E402
from test_crews import PY, CrewTestCase, fenced  # noqa: E402


class RoutingTests(CrewTestCase):
    def crew(self, sizes, team=None, **opts):
        options = {'check': '%s -c "import sys; sys.exit(0)"' % PY, 'plan_approval': False, 'replan': 'auto',
                   'scout': False}
        options.update(opts)
        c = self.crews.create('Routed crew', 'Build a tiny thing.', '', 'goal', self.work, options, team=team)
        self.drive(c, self.waiting_on(c, 'planner'))
        plan = self.plan(len(sizes))
        for m, size in zip(plan['milestones'], sizes):
            if size:
                m['size'] = size
        self.planner_prompt = self.role(c, 'planner').sent[0]
        self.role(c, 'planner').reply(fenced(plan))
        return c

    def launch_of(self, role_sid):
        i = list(server.MANAGER.sessions).index(role_sid)
        return server.MANAGER.launches[i]

    def write(self, name, text='x\n'):
        path = os.path.join(self.work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as f:
            f.write(text)

    def develop(self, c, name, text='x\n'):
        self.drive(c, self.waiting_on(c, 'developer'))
        self.write(name, text)
        self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': 'Wrote %s.' % name, 'files': [name]}))

    def approve(self, c, msg='feat: a'):
        self.drive(c, self.waiting_on(c, 'reviewer'))
        self.role(c, 'reviewer').reply(fenced({'verdict': 'approve', 'summary': 'Good.', 'issues': [],
                                               'commit_message': msg}))

    def test_the_planner_sizes_milestones_and_small_ones_run_on_sonnet(self):
        c = self.crew(['small', 'large'])
        self.assertIn('"size": "small" | "normal" | "large"', self.planner_prompt)
        self.assertIn('kovan picks the model of the roles that have none of their own', self.planner_prompt)
        self.develop(c, 'a.py')
        self.assertEqual([m.get('size') for m in c['plan']['milestones']], ['small', 'large'])
        self.assertEqual(self.launch_of(c['roles']['developer'])['model'], 'sonnet')
        self.assertIsNone(self.launch_of(c['roles']['planner'])['model'])          # the Planner is never routed
        self.approve(c)
        self.develop(c, 'b.py')
        self.assertEqual(self.launch_of(c['roles']['developer'])['model'], 'opus')  # fresh session, large milestone
        self.approve(c, 'feat: b')
        self.drive(c, lambda c: c['phase'] == 'done')
        texts = [b['text'] for b in c['board']]
        self.assertIn('Routing: a small milestone — roles without a model of their own use sonnet.', texts)
        self.assertIn('Routing: a large milestone — roles without a model of their own use opus.', texts)
        tr = {'options': {'lang': 'tr'}}
        self.assertEqual(crew_text.localize(tr, 'Routing: a small milestone — roles without a model of their own use sonnet.'),
                         'Model yönlendirme: küçük bir taş — kendi modeli seçilmemiş roller sonnet kullanıyor.')

    def test_a_model_you_chose_is_never_routed(self):
        c = self.crew(['small'], models={'developer': 'claude-opus-5-5'})
        self.develop(c, 'a.py')
        self.assertEqual(self.launch_of(c['roles']['developer'])['model'], 'claude-opus-5-5')
        self.approve(c)
        self.drive(c, lambda c: c['phase'] == 'done')
        self.assertEqual(self.launch_of(c['roles']['reviewer'])['model'], 'sonnet')   # the Reviewer had none: routed

    def test_a_normal_or_unsized_milestone_keeps_the_default(self):
        c = self.crew(['normal', None])
        self.develop(c, 'a.py')
        self.assertIsNone(self.launch_of(c['roles']['developer'])['model'])
        self.approve(c)
        self.develop(c, 'b.py')
        self.assertIsNone(self.launch_of(c['roles']['developer'])['model'])
        self.assertFalse(any(b['text'].startswith('Routing:') for b in c['board']))

    def test_a_failed_small_attempt_goes_on_at_the_default_model(self):
        c = self.crew(['small'])
        self.develop(c, 'a.py')
        first = c['roles']['developer']
        self.drive(c, self.waiting_on(c, 'reviewer'))
        self.role(c, 'reviewer').reply(fenced({'verdict': 'changes', 'summary': 'Missing test.', 'issues': []}))
        self.drive(c, self.waiting_on(c, 'developer'))
        second = c['roles']['developer']
        self.assertNotEqual(first, second)
        self.assertTrue(server.MANAGER.sessions[first].released)
        self.assertIsNone(self.launch_of(second)['model'])
        self.assertIn('You are the Developer', self.role(c, 'developer').sent[0])   # the new session gets the charter
        self.assertIn('Missing test.', self.role(c, 'developer').sent[0])
        self.assertTrue(c['plan']['milestones'][0]['size_up'])
        texts = [b['text'] for b in c['board']]
        self.assertIn('Routing: the attempt failed on the smaller model; Developer, Reviewer start again on the '
                      'default model.', texts)

    def test_routing_needs_fresh_sessions_and_stays_off_for_old_crews(self):
        c = self.crew(['small'], fresh=False)
        self.develop(c, 'a.py')
        self.assertIsNone(self.launch_of(c['roles']['developer'])['model'])
        old = dict(crew.DEFAULT_OPTIONS)
        del old['routing'], old['when_needed']
        self.assertIsNone(crew.routed_model({'options': old, 'plan': c['plan'], 'current': 0}, 'developer'))


class WhenNeededTests(CrewTestCase):
    def crew(self, team=None, **opts):
        options = {'check': '%s -c "import sys; sys.exit(0)"' % PY, 'plan_approval': False, 'replan': 'auto',
                   'scout': False, 'tester': True}
        options.update(opts)
        c = self.crews.create('Docs crew', 'Write docs.', '', 'goal', self.work, options, team=team or ['security'])
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        return c

    def develop(self, c, files):
        self.drive(c, self.waiting_on(c, 'developer'))
        for name in files:
            path = os.path.join(self.work, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'w') as f:
                f.write('words\n')
        self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': 'Wrote it.', 'files': files}))

    def approve(self, c):
        self.drive(c, self.waiting_on(c, 'reviewer'))
        self.role(c, 'reviewer').reply(fenced({'verdict': 'approve', 'summary': 'Good.', 'issues': [],
                                               'commit_message': 'docs: guide'}))

    def test_a_documentation_change_skips_the_tester_and_the_security_gate(self):
        c = self.crew()
        self.develop(c, ['README.md', 'docs/guide.md', 'docs/shot.png'])
        self.approve(c)
        self.drive(c, lambda c: c['phase'] == 'done')
        self.assertEqual(self.git_log()[0], 'docs: guide')
        self.assertNotIn('tester', c['roles'])
        self.assertNotIn('security', c['roles'])
        m = c['plan']['milestones'][0]
        self.assertEqual(m['sat_out'], ['tester', 'security'])
        texts = [b['text'] for b in c['board']]
        self.assertTrue(any(t.startswith('Tester sits this one out: the change touches documentation only (') for t in texts))
        self.assertTrue(any(t.startswith('Security auditor sits this one out:') for t in texts))
        tr = {'options': {'lang': 'tr'}}
        self.assertEqual(crew_text.localize(tr, 'Tester sits this one out: the change touches documentation only (README.md).'),
                         'Testçi bu taşı atlıyor: değişiklik yalnız belgelere dokunuyor (README.md).')

    def test_code_or_agent_instructions_are_not_documentation(self):
        for files in (['README.md', 'app.py'], ['CLAUDE.md'], ['.claude/skills/x/SKILL.md'], ['requirements.txt'],
                      ['.github/workflows/ci.md']):
            with self.subTest(files=files):
                self.work = os.path.join(self.tmp, 'w-' + files[-1].replace('/', '_'))
                c = self.crew()
                self.develop(c, files)
                self.drive(c, self.waiting_on(c, 'tester'))
                self.assertFalse(c['plan']['milestones'][0].get('sat_out'))
                self.crews.act(c['id'], 'stop')

    def test_build_roles_sit_out_too_but_the_documenter_works(self):
        c = self.crew(team=['devops', 'docs'], tester=False)
        self.develop(c, ['README.md'])
        self.drive(c, self.waiting_on(c, 'docs'))
        self.assertEqual(c['plan']['milestones'][0]['sat_out'], ['devops'])
        self.assertNotIn('devops', c['roles'])

    def test_crews_from_before_run_every_role(self):
        c = self.crew()
        c['options'].pop('when_needed')
        self.develop(c, ['README.md'])
        self.drive(c, self.waiting_on(c, 'tester'))


if __name__ == '__main__':
    unittest.main()
