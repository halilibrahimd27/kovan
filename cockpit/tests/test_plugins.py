"""Environment plugins (Faz 5, plugins.py): commands, skills, notes and first settings for the tools around a project,
suggested by the files kovan finds in the folder.

    python -m unittest tests.test_plugins -v
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kovan import crew, plugins, server, skills  # noqa: E402
from test_crews import CrewTestCase, fenced  # noqa: E402


class PluginLibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='kovan-plugin-test-')
        self.saved = server.CONFIG_DIR, server.STATE_DIR      # kovan's own picks live in the state folder
        server.CONFIG_DIR = os.path.join(self.tmp, 'config')
        server.STATE_DIR = os.path.join(self.tmp, 'state')

    def tearDown(self):
        server.CONFIG_DIR, server.STATE_DIR = self.saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    def own(self, name, body, link=False):
        d = os.path.join(plugins.user_dir(), name)
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, 'plugin.json')
        if link:
            target = os.path.join(self.tmp, name + '.json')
            with open(target, 'w') as f:
                json.dump(body, f)
            os.symlink(target, path)
        else:
            with open(path, 'w') as f:
                json.dump(body, f)
        return d

    def test_the_bundled_plugins(self):
        have = plugins.by_name()
        self.assertEqual(sorted(have), ['docker', 'github', 'gitlab', 'jenkins', 'sentry'])
        for p in have.values():
            self.assertEqual(p['source'], 'kovan')
            self.assertTrue(p['description'])
            for role, names in p['skills'].items():                        # every skill they name exists
                lib = {s['name'] for s in skills.library()}
                self.assertTrue(set(names) <= lib, (p['name'], names))
        self.assertIn('docker push **', have['docker']['deny'])
        self.assertIn('glab ci lint **', have['gitlab']['allow'])

    def test_yours_win_and_bad_ones_are_left_out(self):
        self.own('docker', {'description': 'My docker', 'allow': ['docker ps'], 'options': {'idle_command': 'make down',
                                                                                         'ci': True}})
        self.own('Bad Name', {'description': 'x'})
        self.own('linked', {'description': 'x'}, link=True)
        self.own('broken', {'description': 'x'})
        with open(os.path.join(plugins.user_dir(), 'broken', 'plugin.json'), 'w') as f:
            f.write('{not json')
        have = plugins.by_name()
        self.assertEqual((have['docker']['source'], have['docker']['allow']), ('yours', ['docker ps']))
        self.assertEqual(have['docker']['options'], {'idle_command': 'make down'})   # only the known settings
        self.assertNotIn('linked', have)
        self.assertNotIn('broken', have)
        self.assertNotIn('Bad Name', have)

    def test_detect_by_files_contents_and_the_git_remote(self):
        d = os.path.join(self.tmp, 'proj')
        os.makedirs(os.path.join(d, '.git'))
        for name, text in (('Dockerfile', 'FROM python:3.12-slim\n'), ('.gitlab-ci.yml', 'stages: [test]\n'),
                           ('package.json', '{"dependencies": {"@sentry/browser": "^8"}}')):
            with open(os.path.join(d, name), 'w') as f:
                f.write(text)
        with open(os.path.join(d, '.git', 'config'), 'w') as f:
            f.write('[core]\n\tbare = false\n[remote "origin"]\n\turl = git@github.com:someone/proj.git\n')
        self.assertEqual(plugins.detect(d), ['docker', 'github', 'gitlab', 'sentry'])
        with open(os.path.join(d, 'package.json'), 'w') as f:
            f.write('{"dependencies": {}}')
        with open(os.path.join(d, '.git', 'config'), 'w') as f:
            f.write('[remote "origin"]\n\turl = https://gitlab.example.org/team/proj.git\n')
        self.assertEqual(plugins.detect(d), ['docker', 'gitlab'])

    def test_first_settings_only_where_empty_and_domains_only_for_a_sandbox(self):
        self.own('deploy', {'description': 'x', 'options': {'push_command': 'acme-push {branch}', 'idle_command': 'make down'},
                            'egress': ['registry.example.org']})
        o = plugins.apply({'plugins': ['deploy'], 'push_command': '', 'idle_command': 'make stop', 'egress': []})
        self.assertEqual((o['push_command'], o['idle_command'], o['egress']), ('acme-push {branch}', 'make stop', []))
        o = plugins.apply({'plugins': ['deploy', 'docker'], 'sandbox': True, 'egress': ['pypi.org']})
        self.assertEqual(o['egress'], ['pypi.org', 'registry.example.org', 'registry-1.docker.io', 'auth.docker.io',
                                       'production.cloudflare.docker.com'])

    def test_unknown_plugins_are_refused(self):
        self.assertEqual(crew._plugin_list('docker, github docker'), ['docker', 'github'])
        with self.assertRaises(server.KovanError):
            crew._plugin_list(['docker', 'nope'])


class PluginCrewTests(CrewTestCase):
    def test_a_crew_with_plugins_lets_their_commands_run_and_tells_the_roles(self):
        c = self.new(plugins=['docker', 'github'], allow=['make **'])
        o = c['options']
        allow = lambda cmd: crew.auto_allow(o['policy'], 'devops', 'Bash', {'command': cmd}, '', self.work,
                                            plugins.allow(c), plugins.deny(c))
        self.assertTrue(allow('docker compose config -q'))
        self.assertTrue(allow('gh pr view 12'))
        self.assertTrue(allow('make test'))                                     # the crew's own patterns still count
        self.assertFalse(allow('docker push registry/app:1'))
        self.crews.update_options(c['id'], {'allow': ['make **', 'docker **', 'gh **']})
        self.assertFalse(allow('docker push registry/app:1'))                   # a plugin's deny beats an allow
        self.assertFalse(allow('gh pr merge 12'))
        self.assertTrue(allow('docker compose up -d'))
        self.assertIn('docker push', crew.role_settings(c))                     # and is a deny rule for Trusted
        text = crew.charter(c, 'developer')
        self.assertIn("The project's environment (kovan plugins):\n- docker: The project runs in Docker; keep", text)
        self.assertIn('- github: The repository is on GitHub.', text)
        self.assertIn('docker-compose', [s['name'] for s in skills.for_role(c, 'devops')])
        self.assertIn('`docker compose config **`', self.crews.commands_note(c))
        self.assertEqual(self.crews.detail(c)['options']['plugins'], ['docker', 'github'])

    def test_crews_without_plugins_send_the_same_prompts(self):
        c = self.new(allow=['make **'])
        self.assertNotIn('kovan plugins', crew.charter(c, 'developer'))
        self.assertEqual(self.crews.commands_note(c).count('`'), 2)              # only make **
        self.assertEqual(plugins.allow(c), ['make **'])

    def test_a_new_goal_starts_the_working_roles_fresh_so_they_see_the_archive(self):
        c = self.new(replan='auto')
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, self.waiting_on(c, 'developer'))
        with open(os.path.join(self.work, 'a.txt'), 'w') as f:
            f.write('a\n')
        first = c['roles']['developer']
        self.assertNotIn('Company archive', self.role(c, 'developer').sent[0])
        self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': 'Wrote a.', 'files': ['a.txt']}))
        self.drive(c, self.waiting_on(c, 'reviewer'))
        self.role(c, 'reviewer').reply(fenced({'verdict': 'approve', 'summary': 'Good.', 'issues': [],
                                               'commit_message': 'feat: a'}))
        self.drive(c, lambda c: c['phase'] == 'done')
        self.crews.act(c['id'], 'next', 'Add b.')
        self.assertIn('New goal, fresh sessions: Developer, Reviewer.', [b['text'] for b in c['board']])
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, self.waiting_on(c, 'developer'))
        self.assertNotEqual(c['roles']['developer'], first)
        self.assertIn('Company archive for this project:', self.role(c, 'developer').sent[0])


if __name__ == '__main__':
    unittest.main()
