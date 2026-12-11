"""Skills: the library (bundled + yours), what a role is given, and installing skills from a folder.

    python -m unittest tests.test_skills -v
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kovan import crew, server, skills  # noqa: E402
from test_crews import PY, CrewTestCase, fenced  # noqa: E402


def write_skill(root, folder, name, description='Does a thing.', body='Steps.'):
    path = os.path.join(root, folder)
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, 'SKILL.md'), 'w') as f:
        f.write('---\nname: %s\ndescription: %s\n---\n\n%s\n' % (name, description, body))
    return path


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='kovan-skills-test-')
        self.saved = server.CONFIG_DIR, server.STATE_DIR      # kovan's own picks live in the state folder
        server.CONFIG_DIR = os.path.join(self.tmp, 'config')
        server.STATE_DIR = os.path.join(self.tmp, 'state')

    def tearDown(self):
        server.CONFIG_DIR, server.STATE_DIR = self.saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_the_bundled_skills(self):
        lib = {s['name']: s for s in skills.library()}
        self.assertEqual(sorted(k for k, s in lib.items() if s['source'] == 'kovan'),
                         ['docs-writing', 'security-review', 'test-design'])
        self.assertEqual(sorted((k, s['source']) for k, s in lib.items() if s['source'] != 'kovan'),     # plugins' own
                         [('docker-compose', 'plugin:docker'), ('gitlab-ci', 'plugin:gitlab'),
                          ('jenkinsfile', 'plugin:jenkins'), ('sentry-triage', 'plugin:sentry')])
        for s in lib.values():
            self.assertTrue(s['description'])
            self.assertTrue(os.path.isfile(s['path']))
        for role, names in skills.DEFAULTS.items():
            self.assertTrue(set(names) <= set(lib), role)

    def test_yours_win_and_bad_ones_are_left_out(self):
        mine = skills.user_dir()
        write_skill(mine, 'security-review', 'security-review', 'My own audit rules.')
        write_skill(mine, 'x', 'Bad Name')
        write_skill(mine, 'nameless', '')                       # no name: the folder's name
        os.makedirs(os.path.join(mine, 'empty'))
        target = write_skill(self.tmp, 'outside', 'linked')
        os.makedirs(os.path.join(mine, 'linked'))
        os.symlink(os.path.join(target, 'SKILL.md'), os.path.join(mine, 'linked', 'SKILL.md'))
        lib = {s['name']: s for s in skills.library()}
        self.assertEqual(lib['security-review']['source'], 'yours')
        self.assertEqual(lib['security-review']['description'], 'My own audit rules.')
        self.assertIn('nameless', lib)
        self.assertNotIn('linked', lib)                          # a linked SKILL.md could point anywhere
        self.assertFalse(any(' ' in n for n in lib))

    def test_install_from_a_folder(self):
        src = os.path.join(self.tmp, 'collection')
        write_skill(src, 'skills/owasp', 'owasp-check', 'OWASP list.')
        nested = write_skill(src, 'skills/deep/api-review', 'api-review')
        with open(os.path.join(nested, 'notes.md'), 'w') as f:
            f.write('extra file\n')
        secret = os.path.join(self.tmp, 'secret.txt')
        with open(secret, 'w') as f:
            f.write('do not copy\n')
        os.symlink(secret, os.path.join(nested, 'leak.txt'))
        self.assertEqual(skills.install(src), ['api-review', 'owasp-check'])
        copied = os.path.join(skills.user_dir(), 'api-review')
        self.assertTrue(os.path.isfile(os.path.join(copied, 'notes.md')))
        self.assertFalse(os.path.exists(os.path.join(copied, 'leak.txt')))     # links are not followed
        self.assertIn('owasp-check', [s['name'] for s in skills.library()])
        with self.assertRaises(server.KovanError):
            skills.install(os.path.join(self.tmp, 'nothing-here'))
        os.makedirs(os.path.join(self.tmp, 'no-skills'))
        with self.assertRaises(server.KovanError):
            skills.install(os.path.join(self.tmp, 'no-skills'))

    def test_the_setting(self):
        self.assertEqual(crew._skill_map({'tester': 'test-design, docs-writing', 'reviewer': []}),
                         {'tester': ['test-design', 'docs-writing']})
        for bad in ({'tester': ['Not A Name']}, {'Bad Role!': ['x']}, ['x'], {'tester': 5}):
            with self.assertRaises(server.KovanError):
                crew._skill_map(bad)


class CrewSkillTests(CrewTestCase):
    def setUp(self):
        super().setUp()
        self.saved_config = server.CONFIG_DIR, server.STATE_DIR
        server.CONFIG_DIR = os.path.join(self.tmp, 'config')
        server.STATE_DIR = os.path.join(self.tmp, 'state')

    def tearDown(self):
        server.CONFIG_DIR, server.STATE_DIR = self.saved_config
        super().tearDown()

    def team_crew(self, **opts):
        # kovan's own picks (skillpick.py, tests/test_skillpick.py) off: the skills you choose, and the defaults
        options = {'check': '%s -c "import sys; sys.exit(0)"' % PY, 'plan_approval': False, 'replan': 'auto',
                   'scout': False, 'tester': True, 'auto_skills': False}
        options.update(opts)
        return self.crews.create('Skilled crew', 'Build a tiny thing.', '', 'goal', self.work, options, team=['security'])

    def test_a_new_crew_gives_its_roles_the_default_skills(self):
        c = self.team_crew()
        self.assertEqual(c['options']['skills'], {'tester': ['test-design'], 'security': ['security-review']})
        self.drive(c, self.waiting_on(c, 'planner'))
        self.assertNotIn('Skills:', self.role(c, 'planner').sent[0])
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, self.waiting_on(c, 'developer'))
        self.assertNotIn('Skills:', self.role(c, 'developer').sent[0])
        with open(os.path.join(self.work, 'app.py'), 'w') as f:
            f.write('x = 1\n')
        self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': 'Wrote it.', 'files': ['app.py']}))
        self.drive(c, self.waiting_on(c, 'tester'))
        first = self.role(c, 'tester').sent[0]
        self.assertIn('Skills: instructions written for tasks like yours.', first)
        self.assertIn('- test-design — How to write tests', first)
        self.assertIn(os.path.join(skills.BUNDLED, 'test-design', 'SKILL.md'), first)
        self.assertNotIn('security-review', first)
        args = crew.role_launch_args(c, 'tester')
        self.assertIn('--add-dir=' + os.path.join(skills.BUNDLED, 'test-design'), args)
        self.assertFalse(any(a.startswith('--add-dir') for a in crew.role_launch_args(c, 'developer')))
        self.assertIn('- security-review — How to audit', crew.charter(c, 'security'))

    def test_a_role_you_left_empty_keeps_none_and_unknown_names_are_skipped(self):
        c = self.team_crew(skills={'tester': [], 'reviewer': ['security-review', 'not-installed']})
        self.assertEqual(c['options']['skills'], {'reviewer': ['security-review', 'not-installed'],
                                                  'security': ['security-review']})
        self.assertEqual(crew.charter(c, 'tester').count('Skills:'), 0)
        note = crew.charter(c, 'reviewer')
        self.assertIn('- security-review', note)
        self.assertNotIn('not-installed', note)

    def test_skills_change_on_a_running_crew_and_old_crews_have_none(self):
        c = self.team_crew()
        self.crews.update_options(c['id'], {'skills': {'developer': ['docs-writing']}})
        self.assertIn('- docs-writing', crew.charter(c, 'developer'))
        old = dict(c, options={k: v for k, v in c['options'].items() if k != 'skills'})
        self.assertNotIn('Skills:', crew.charter(old, 'tester'))

    def test_your_own_skill_reaches_the_role(self):
        write_skill(skills.user_dir(), 'house-rules', 'house-rules', 'Our team conventions.')
        c = self.team_crew(skills={'developer': ['house-rules']})
        self.assertIn('- house-rules — Our team conventions. (`%s`)' % os.path.join(
            skills.user_dir(), 'house-rules', 'SKILL.md'), crew.charter(c, 'developer'))
        self.assertIn({'name': 'house-rules', 'description': 'Our team conventions.', 'source': 'yours'},
                      crew.catalog('en')['skills'])


if __name__ == '__main__':
    unittest.main()
