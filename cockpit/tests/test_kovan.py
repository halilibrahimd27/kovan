"""Tests run against the synthetic demo data (no Claude Code installation needed).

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

from kovan import crew, demo, server, swarm  # noqa: E402


def setup_demo():
    info = demo.build()
    server.CFG.demo = True
    server.CFG.dirs = info['dirs']
    server.CFG.notes = info['notes']
    server.SETTINGS = server.Settings(os.path.join(info['root'], 'settings.json'), read_only=True)
    server.MANAGER = server.Manager(info['dirs'])
    server.HOLDER = None
    server.STORE = server.Store(info['claude_home'], info['dirs'], info['notes'], info['task_roots'])
    demo.attach(server.MANAGER, server.BUS, info)
    server.CREWS = crew.Crews(info['root'], read_only=True)
    demo.attach_crews(server.CREWS, info)
    server.SWARM = swarm.DemoSwarm(info['swarm'])
    return info


class HelperTests(unittest.TestCase):
    def test_fold_keeps_length_and_ignores_case_and_accents(self):
        for s in ['İstanbul Işık', 'ÇĞÖŞÜ çğöşü', 'Crème brûlée', 'plain ascii']:
            self.assertEqual(len(server.fold(s)), len(s))
        self.assertEqual(server.fold('İSTANBUL'), 'istanbul')
        self.assertIn(server.fold('creme'), server.fold('Crème brûlée'))

    def test_mask_secrets(self):
        cases = {
            'DB_PASSWORD=hunter2': 'hunter2',
            'api_key: "abcd1234efgh"': 'abcd1234efgh',
            'Authorization: Bearer eyJabc.def.ghi': 'eyJabc.def.ghi',
            'postgres://app:s3cretpw@db:5432/x': 's3cretpw',
            'token ghp_' + 'a' * 30: 'ghp_' + 'a' * 30,
            'key AKIA' + 'B' * 16: 'AKIA' + 'B' * 16,
            '-----BEGIN OPENSSH PRIVATE KEY-----\nabc\n-----END OPENSSH PRIVATE KEY-----': 'abc',
        }
        for text, secret in cases.items():
            masked, n = server.mask_secrets(text)
            self.assertGreater(n, 0, text)
            self.assertNotIn(secret, masked, text)
        harmless = 'Ran 24 tests in 3.4s — all green; see src/password_reset.py for the flow'
        self.assertEqual(server.mask_secrets(harmless), (harmless, 0))

    def test_holder_socket_fits_the_unix_path_limit(self):
        short = server.holder_socket(8787, '/home/u/.local/state/kovan')
        self.assertEqual(short, '/home/u/.local/state/kovan/holder-8787.sock')
        deep = '/' + '/'.join(['a-rather-long-directory-name'] * 6)
        path = server.holder_socket(8787, deep)
        self.assertLessEqual(len(path.encode()), server.SOCKET_PATH_MAX)
        self.assertNotEqual(path, server.holder_socket(8787, deep + 'x'))      # one socket per state directory
        st = os.lstat(os.path.dirname(path))
        self.assertTrue(server.stat_is_private_dir(st))

    def test_the_login_shell_path_only_replaces_a_minimal_path(self):
        class R:
            returncode, stdout = 0, '/opt/homebrew/bin:/usr/bin:/bin\n'
        calls = []
        runner = lambda cmd, **kw: calls.append(cmd) or R()       # noqa: E731
        isdir = lambda p: p in ('/opt/homebrew/bin', '/usr/bin', '/bin')    # noqa: E731
        got = server.effective_path({'PATH': '/usr/local/bin:/usr/bin', 'HOME': '/nonexistent'}, runner, isdir)[0]
        self.assertEqual(got, '/usr/local/bin:/usr/bin:/opt/homebrew/bin:/bin')     # a real PATH: kept first, extended
        got = server.effective_path({'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'SHELL': '/bin/zsh', 'HOME': '/nonexistent'},
                                    runner, isdir)[0]
        self.assertEqual(got, '/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin')
        self.assertEqual(calls[-1][:2], ['/bin/zsh', '-l'])
        R.returncode = 1
        self.assertEqual(server.effective_path({'PATH': '/usr/bin:/bin'}, runner, isdir)[0], '/usr/bin:/bin:/opt/homebrew/bin')

    def test_journal_with_day_groups_and_entries(self):
        text = ('# Log\n\n## 12 Kasım 2026\n\n### Envanter\nservers\n### Kararlar\nchoices\n\n'
                '## 2026-11-19 11:20 — standalone entry\nbody\n### 20 Nov 15:02 — appended later\nnewest\n'
                '```\n## not a heading\n```\n')
        e = server.journal_entries(text)
        self.assertEqual([x['heading'] for x in e], ['20 Nov 15:02 — appended later', '2026-11-19 11:20 — standalone entry',
                                                     'Kararlar', 'Envanter'])
        self.assertEqual([x['group'] for x in e], [None, None, '12 Kasım 2026', '12 Kasım 2026'])
        self.assertIn('## not a heading', e[0]['body'])
        self.assertIsNone(server.journal_entries('# Open items\n\n## Infra\n- a\n## Apps\n- b\n'))   # undated: a doc

    def test_new_sessions_can_run_in_any_existing_folder(self):
        import tempfile
        tmp = tempfile.mkdtemp()
        saved = (server.STORE, server.MANAGER, server.SETTINGS)
        try:
            server.STORE = server.Store(os.path.join(tmp, 'claude'), [os.path.join(tmp, 'a')], [])
            server.MANAGER = server.Manager([os.path.join(tmp, 'a')])
            server.SETTINGS = server.Settings(os.path.join(tmp, 'settings.json'))
            new = os.path.join(tmp, 'b')
            os.makedirs(new)
            os.makedirs(os.path.join(tmp, 'a', 'repo1'))
            os.makedirs(os.path.join(tmp, 'a', '.hidden'))
            self.assertEqual(server.STORE.dir_suggestions(), [os.path.join(tmp, 'a'), os.path.join(tmp, 'a', 'repo1')])
            self.assertEqual(server.session_directory(new + '/'), new)
            self.assertIn(new, server.MANAGER.dirs)
            self.assertIn(new, server.STORE.dirs)
            self.assertEqual(server.Settings(os.path.join(tmp, 'settings.json')).data['dirs'], [new])   # remembered
            for bad in ('/', os.path.join(tmp, 'missing')):
                with self.assertRaises(server.KovanError):
                    server.session_directory(bad)
        finally:
            server.STORE, server.MANAGER, server.SETTINGS = saved

    def test_project_folder_encoding(self):
        self.assertTrue(server.project_folder('/h', '/Users/x/my.project').endswith('projects/-Users-x-my-project'))


class StoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.info = setup_demo()
        cls.state = server.STORE.state('', True)
        cls.by_name = {s['name']: s for s in cls.state['sessions']}

    def test_sessions_places_and_statuses(self):
        self.assertEqual(len(self.state['sessions']), 16)       # 8 team sessions + 8 crew role sessions
        self.assertEqual(self.by_name['tablefmt · Developer']['place'], 'kovan')
        self.assertEqual(self.by_name['tablefmt · Developer']['status'], 'working')
        self.assertEqual(self.by_name['API refactor']['place'], 'kovan')
        self.assertEqual(self.by_name['Release prep']['status'], 'awaiting')
        self.assertEqual(self.by_name['Infra']['place'], 'vscode')
        self.assertEqual(self.by_name['Infra']['status'], 'working')
        self.assertEqual(self.by_name['Docs']['place'], 'elsewhere')
        self.assertTrue(self.by_name['Onboarding notes']['archived'])

    def test_messages_are_paired_with_their_receivers(self):
        msgs = [m for m in self.state['messages'] if not m['subagent']]
        self.assertEqual(len(msgs), 3)
        self.assertTrue(all(m['delivered'] for m in msgs))
        api = self.by_name['API refactor']['sid']
        self.assertTrue(any(m['to'] == api for m in msgs))

    def test_tool_results_are_not_kept_in_memory(self):
        for t in server.STORE.transcripts.values():
            for ev in t.events:
                self.assertNotIn('hunter2', json.dumps(ev))

    def test_tool_detail_masks_secrets_and_returns_diffs(self):
        sid = self.by_name['Security review']['sid']
        events = server.STORE.session(sid, '')['events']
        bash = next(e for e in events if e['kind'] == 'tool' and e['tool'] == 'Bash')
        detail = server.STORE.tool_detail(sid, bash['tid'])
        self.assertGreaterEqual(detail['masked'], 3)
        self.assertNotIn('hunter2', detail['result']['text'])
        self.assertIn('••••', detail['result']['text'])
        edit = next(e for e in events if e['kind'] == 'tool' and e['tool'] == 'Edit')
        patch = server.STORE.tool_detail(sid, edit['tid'])['result']['patch']
        self.assertTrue(any(line.startswith('+') for line in patch[0]['lines']))

    def test_background_task_output(self):
        sid = self.by_name['Infra']['sid']
        detail = server.STORE.session(sid, '')
        self.assertEqual(detail['tasks'][0]['status'], 'running')
        out = server.STORE.task_output(sid, detail['tasks'][0]['id'])
        self.assertIn('GET /customers', out['text'])
        with self.assertRaises(server.KovanError):
            server.STORE.task_output(sid, '../../etc/passwd')

    def test_search_finds_messages_and_notes(self):
        results = server.STORE.search('staging')['results']
        kinds = {r['kind'] for r in results}
        self.assertIn('note', kinds)
        self.assertTrue(kinds & {'prompt', 'reply', 'sent', 'received', 'tool'})
        hit = next(r for r in results if r['sid'])
        self.assertEqual(hit['match'].lower(), 'staging')

    def test_unchanged_revision(self):
        rev = server.STORE.state('', False)['revision']
        self.assertEqual(server.STORE.state(rev, False), {'unchanged': True})

    def test_notes(self):
        notes = server.STORE.read_notes()
        self.assertEqual([n['kind'] for n in notes], ['journal', 'doc'])
        self.assertTrue(notes[0]['entries'][0]['heading'].startswith('Thu'))   # newest first


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.info = setup_demo()
        cls.httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.httpd.daemon_threads = True
        cls.port = cls.httpd.server_address[1]
        cls.httpd.allowed_hosts = {'127.0.0.1:%d' % cls.port}
        cls.httpd.allowed_origins = {'http://127.0.0.1:%d' % cls.port}
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        h = {'Host': '127.0.0.1:%d' % self.port}
        h.update(headers or {})
        conn.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = conn.getresponse()
        data = r.read()
        conn.close()
        return r.status, data

    def post(self, path, body, token=True, origin=True, extra=None):
        h = {'Content-Type': 'application/json'}
        if token:
            h['X-Kovan-Token'] = server.TOKEN
        if origin:
            h['Origin'] = 'http://127.0.0.1:%d' % self.port
        h.update(extra or {})
        return self.request('POST', path, body, h)

    def get_json(self, path):
        status, data = self.request('GET', path)
        return status, json.loads(data)

    def test_state_lists_crews_swarm_and_role_tags(self):
        status, d = self.get_json('/api/state')
        self.assertEqual(status, 200)
        self.assertEqual({c['name'] for c in d['crews']}, {'tablefmt', 'Weekend idea', 'shopfront'})
        self.assertEqual(d['swarm']['url'], 'http://127.0.0.1:8080')
        roles = {s['name']: s['crew']['role'] for s in d['sessions'] if s.get('crew')}
        self.assertEqual(roles['tablefmt · Developer'], 'developer')
        self.assertEqual(roles['Weekend idea · Ideator'], 'ideator')

    def test_crew_detail(self):
        status, d = self.get_json('/api/crew?id=c7ab1e5f0')
        self.assertEqual(status, 200)
        self.assertEqual(len(d['plan']['milestones']), 5)
        self.assertEqual(d['board'][-1]['speaker'], 'reviewer')
        self.assertNotIn('prompt', d['wait'] or {})       # role prompts stay server-side
        self.assertEqual(self.request('GET', '/api/crew?id=nope')[0], 404)

    def test_swarm_rooms(self):
        status, d = self.get_json('/api/swarm')
        self.assertEqual([p['name'] for p in d['projects']], ['ledgerline', 'quietpager'])
        pid = d['projects'][0]['id']
        decisions = self.get_json('/api/swarm/board?project=' + pid)[1]['entries']
        everything = self.get_json('/api/swarm/board?all=1&project=' + pid)[1]['entries']
        self.assertTrue(decisions and all(e['kind'] == 'decision' for e in decisions))
        self.assertGreater(len(everything), len(decisions))
        self.assertEqual(self.request('GET', '/api/swarm/board?project=../../etc')[0], 400)

    def test_crew_writes_are_guarded_and_read_only_in_demo(self):
        body = {'id': 'c7ab1e5f0', 'action': 'pause'}
        self.assertEqual(self.post('/api/crew/action', body, token=False)[0], 403)
        self.assertEqual(self.post('/api/crew/action', body, extra={'Origin': 'http://evil.example'})[0], 403)
        self.assertEqual(self.post('/api/crew/action', body)[0], 403)            # demo: read-only
        self.assertEqual(self.post('/api/crew/new', {'name': 'x', 'goal': 'y', 'directory': '/tmp/x'})[0], 403)
        self.assertEqual(self.post('/api/swarm/command', {'intent': 'approve', 'project': 'x'})[0], 403)

    def test_crew_catalog_and_saved_roles(self):
        d = self.get_json('/api/crew/catalog?lang=tr')[1]
        self.assertEqual(d['templates'][3]['title'], 'Güvenlik denetim ekibi')
        self.assertEqual(d['presets'][0]['key'], 'security')
        role = {'title': 'API designer', 'job': 'Reviews every endpoint for consistent naming and errors.',
                'stage': 'gate', 'block_on': ['critical']}
        self.assertEqual(self.post('/api/crew/roles', {'items': [role]}, token=False)[0], 403)
        self.assertEqual(self.post('/api/crew/roles', {'items': [role, dict(role, job='The same name again, ignored.')]})[0], 200)
        self.assertEqual(self.get_json('/api/crew/catalog')[1]['saved'], [role])
        self.assertEqual(self.post('/api/crew/roles', {'items': [{'title': 'x', 'job': 'short'}]})[0], 400)
        self.assertEqual(self.post('/api/crew/roles', {'items': []})[0], 200)
        self.assertEqual(self.get_json('/api/crew/catalog')[1]['saved'], [])

    def test_page_and_state(self):
        status, page = self.request('GET', '/')
        self.assertEqual(status, 200)
        self.assertIn(server.TOKEN.encode(), page)
        status, data = self.request('GET', '/api/state')
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(data)['demo'])

    def raw_get(self, path):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        conn.request('GET', path, headers={'Host': '127.0.0.1:%d' % self.port})
        r = conn.getresponse()
        data, headers = r.read(), dict(r.getheaders())
        conn.close()
        return r.status, headers, data

    def test_office_page_gets_token_and_its_own_csp(self):
        status, headers, page = self.raw_get('/office')
        self.assertEqual(status, 200)
        self.assertIn(server.TOKEN.encode(), page)
        self.assertNotIn(b'__TOKEN__', page)
        self.assertNotIn(b'__LANG__', page)
        self.assertIn("script-src 'self' 'unsafe-inline'", headers['Content-Security-Policy'])
        self.assertIn(b'/static/vendor/three.module.min.js', page)
        self.assertIn(b'id="archive"', page)                                     # the archive: goals, milestones, decisions
        # the control room keeps the stricter policy: no same-origin script files
        _, headers, _ = self.raw_get('/')
        self.assertNotIn("'self' 'unsafe-inline'", headers['Content-Security-Policy'].split('script-src')[1].split(';')[0])

    def test_vendor_files_are_an_allowlist(self):
        for name in server.VENDOR_FILES:
            status, headers, data = self.raw_get('/static/vendor/' + name)
            self.assertEqual(status, 200, name)
            self.assertTrue(headers['Content-Type'].startswith('text/javascript'), name)
            self.assertEqual(headers.get('X-Content-Type-Options'), 'nosniff')
            self.assertGreater(len(data), 1000)
        for bad in ('/static/vendor/THREE-LICENSE', '/static/vendor/../server.py', '/static/vendor/%2e%2e/server.py',
                    '/static/vendor/', '/static/index.html', '/static/vendor/three.module.min.js/x'):
            self.assertEqual(self.raw_get(bad)[0], 404, bad)

    def test_office_name_lists_never_share_a_name_across_genders(self):
        # a name decides the character's look, so no name may sit in both lists
        import re
        with open(os.path.join(os.path.dirname(server.__file__), 'static', 'office.html'), encoding='utf-8') as f:
            html = f.read()
        lists = {}
        for block in ('NAMES', 'KNOWN'):
            body = re.search(r'const %s = \{(.*?)\n\};' % block, html, re.S).group(1)
            for g in ('f', 'm'):
                names = re.findall(r"'([^']+)'", re.search(r'\b%s: \[(.*?)\]' % g, body, re.S).group(1))
                lists.setdefault(g, []).extend(n.lower() for n in names)
                if block == 'NAMES':
                    self.assertGreaterEqual(len(names), 30, g)   # enough for unique names in a full office
        self.assertEqual(set(lists['f']) & set(lists['m']), set())
        self.assertEqual(len(lists['f']), len(set(lists['f'])))
        self.assertEqual(len(lists['m']), len(set(lists['m'])))

    def test_the_general_manager_proposes_a_crew_and_prices_the_work(self):
        status, s = self.get_json('/api/crew/suggest?lang=en&goal=' + 'Fix%20the%20crash%20on%20empty%20input')
        self.assertEqual(status, 200)
        self.assertEqual((s['template'], s['word']), ('bugfix', 'fix'))
        self.assertEqual(s['estimate']['milestones'], 2)              # a typical bug fix, priced from the demo's milestones
        self.assertGreater(s['estimate']['basis'], 0)
        crews = {c['name']: c for c in self.get_json('/api/state')[1]['crews']}
        self.assertGreater(crews['tablefmt']['estimate']['milestones'], 0)   # what the building crew has left

    def test_summary_names_the_role_whose_turn_is_running(self):
        crews = {c['name']: c for c in self.get_json('/api/state')[1]['crews']}
        self.assertEqual(crews['tablefmt']['turn']['role'], 'developer')
        self.assertEqual(crews['tablefmt']['turn']['step'], 'develop')
        self.assertIsNone(crews['Weekend idea']['turn'])

    def test_rejects_foreign_host(self):
        self.assertEqual(self.request('GET', '/api/state', headers={'Host': 'evil.example:%d' % self.port})[0], 403)

    def test_rejects_cross_site_reads(self):
        self.assertEqual(self.request('GET', '/api/state', headers={'Sec-Fetch-Site': 'cross-site'})[0], 403)

    def test_post_requires_token_origin_and_json(self):
        body = {'sid': self.info['ids']['api'], 'archived': True}
        self.assertEqual(self.post('/api/archive', body, token=False)[0], 403)
        self.assertEqual(self.post('/api/archive', body, origin=False)[0], 403)
        self.assertEqual(self.post('/api/archive', body, extra={'Origin': 'http://evil.example'})[0], 403)
        self.assertEqual(self.post('/api/archive', body, extra={'Sec-Fetch-Site': 'cross-site'})[0], 403)
        self.assertEqual(self.post('/api/archive', body, extra={'Content-Type': 'text/plain'})[0], 415)
        self.assertEqual(self.post('/api/archive', body)[0], 200)

    def test_demo_is_read_only(self):
        status, data = self.post('/api/send', {'sid': self.info['ids']['api'], 'text': 'hi'})
        self.assertEqual(status, 403)
        self.assertIn('read-only', json.loads(data)['error'])

    def test_rejects_invalid_ids(self):
        self.assertEqual(self.request('GET', '/api/session?id=../../x')[0], 400)
        self.assertEqual(self.request('GET', '/api/tool?sid=nope&tid=x')[0], 400)

    def test_events_stream_opens(self):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        conn.request('GET', '/api/events', headers={'Host': '127.0.0.1:%d' % self.port})
        r = conn.getresponse()
        self.assertEqual(r.status, 200)
        self.assertIn('text/event-stream', r.getheader('Content-Type'))
        self.assertTrue(r.fp.readline().startswith(b'retry:'))
        conn.close()


if __name__ == '__main__':
    unittest.main()
