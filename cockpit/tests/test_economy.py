"""Round trips: which tool calls only read, and how a session counts the requests of a turn."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from kovan import economy, server  # noqa: E402


def bash(cmd):
    return economy.read_only('Bash', {'command': cmd})


class ReadOnlyTests(unittest.TestCase):
    def test_reading_tools_and_printing_commands(self):
        for name in ('Read', 'Grep', 'Glob'):
            self.assertTrue(economy.read_only(name, {}))
        for cmd in ('sed -n 10,60p a.py', 'rg -n "foo|bar" src', 'cd /w/pdp && sed -n 1,80p src/A.java',
                    'sed -n 1,40p a.py; sed -n 5,9p b.py', 'git grep -n token -- services', 'git diff --cached --stat',
                    'grep -rn x src 2>/dev/null | head -20', 'wc -l src/*.py', 'LC_ALL=C sort -u names.txt',
                    'git log --oneline -5', 'cat README.md | head -50', 'rg x 2>&1 | tail -3'):
            self.assertTrue(bash(cmd), cmd)

    def test_work_is_not_reading(self):
        for name in ('Edit', 'Write', 'Agent', 'NotebookEdit'):
            self.assertFalse(economy.read_only(name, {}))
        for cmd in ('sed -i s/a/b/ x.py', 'sed -n -i 1p x', 'make test', 'python3 - <<EOF\nprint(1)\nEOF',
                    'cat a > b', 'echo x >> log', 'git commit -m x', 'git checkout -- a', 'rg x | xargs rm',
                    'cd src && npm test', 'sed -n 1p a\nmake test', 'find . -name x -delete', 'sed s/a/b/ x.py', 'cat $(ls)', 'echo `id`', '', 'tee out.txt'):
            self.assertFalse(bash(cmd), cmd)


class TripTests(unittest.TestCase):
    def test_calls_of_one_message_are_one_request(self):
        trips = {}
        economy.count_trip(trips, 'm1', 'Read', {'file_path': 'a'})
        economy.count_trip(trips, 'm1', 'Bash', {'command': 'sed -n 1,9p b'})
        economy.count_trip(trips, 'm2', 'Edit', {'file_path': 'a'})
        economy.count_trip(trips, 'm3', 'Grep', {'pattern': 'x'})
        economy.count_trip(trips, None, 'Grep', {'pattern': 'y'})          # no id: its own request
        stats = economy.trip_stats(trips)
        self.assertEqual({k: stats[k] for k in ('trips', 'tools', 'read', 'parallel')}, {'trips': 4, 'tools': 5, 'read': 3, 'parallel': 1})
        self.assertIsNone(economy.trip_stats({}))

    def test_the_count_is_bounded(self):
        trips = {}
        for i in range(30):
            economy.count_trip(trips, 'm%d' % i, 'Read', {}, limit=10)
        economy.count_trip(trips, 'm0', 'Read', {}, limit=10)              # a known request still counts its calls
        stats = economy.trip_stats(trips)
        self.assertEqual({k: stats[k] for k in ('trips', 'tools', 'read', 'parallel')}, {'trips': 10, 'tools': 11, 'read': 10, 'parallel': 1})

    def test_a_session_counts_the_requests_of_its_turn(self):
        s = server.ManagedSession('t-trips', 'trips', False, '/tmp')
        def tool(mid, name, inp, ctx):
            s.handle({'type': 'assistant', 'message': {'id': mid, 'content': [{'type': 'tool_use', 'name': name, 'input': inp}],
                                                       'usage': {'input_tokens': 2, 'cache_read_input_tokens': ctx - 12,
                                                                 'cache_creation_input_tokens': 10}}})
        tool('m1', 'Bash', {'command': 'sed -n 1,5p a.py'}, 1000)
        tool('m1', 'Read', {'file_path': '/tmp/b'}, 1000)
        tool('m2', 'Edit', {'file_path': '/tmp/b'}, 1500)
        s.handle({'type': 'assistant', 'parent_tool_use_id': 'x',                 # a subagent's call is not the role's
                  'message': {'id': 'm9', 'content': [{'type': 'tool_use', 'name': 'Read', 'input': {}}]}})
        self.assertEqual(economy.trip_stats(s.turn_trips), {'trips': 2, 'tools': 3, 'read': 1, 'parallel': 1, 'context': 2500,
                                                            'spend': {'read': [1, 1000], 'edit': [1, 1500]}})

    def test_what_a_call_did(self):
        for name, cmd, kind in (('Grep', None, 'search'), ('Glob', None, 'search'), ('Read', None, 'read'),
                                ('Edit', None, 'edit'), ('Write', None, 'edit'), ('Agent', None, 'agent'),
                                ('WebFetch', None, 'web'), ('TodoWrite', None, 'other'),
                                ('Bash', 'cd /w && rg -n foo src | head', 'search'), ('Bash', 'git grep -n x -- src', 'search'),
                                ('Bash', 'sed -n 1,80p a.java; grep -n x b.java', 'search'), ('Bash', 'ls -la src', 'search'),
                                ('Bash', 'sed -n 10,20p a.py', 'read'), ('Bash', 'git diff --cached --stat', 'read'),
                                ('Bash', "sed -i '' 's/a/b/' x", 'edit'), ('Bash', 'echo hi > out.txt', 'edit'),
                                ('Bash', "python3 - <<'EOF'\np='a'\nopen(p,'w').write('x')\nEOF", 'edit'),
                                ('Bash', 'make ci 2>&1 | tail -5', 'run'), ('Bash', 'PATH="$HOME/bin:$PATH" make test', 'run'),
                                ('Bash', 'docker compose ps 2>/dev/null', 'run')):
            self.assertEqual(economy.call_kind(name, {'command': cmd} if cmd else {}), kind, (name, cmd))

    def test_where_the_resent_context_goes(self):
        trips = {}
        usage = lambda ctx: {'input_tokens': 1, 'cache_read_input_tokens': ctx - 1}
        economy.count_trip(trips, 'a', 'Read', {}, usage=usage(100))
        economy.count_trip(trips, 'a', 'Grep', {}, usage=usage(100))       # one request, two kinds: batched
        economy.count_trip(trips, 'b', 'Grep', {}, usage=usage(300))
        economy.count_trip(trips, 'c', 'Grep', {}, usage=None)             # no token counts: the request still counts
        stats = economy.trip_stats(trips)
        self.assertEqual(stats['spend'], {'mixed': [1, 100], 'search': [2, 300]})
        self.assertEqual(stats['context'], 400)
        self.assertEqual(economy.top_spend(stats['spend']), ('search', 75))
        self.assertIsNone(economy.top_spend({}))
        self.assertEqual(economy.trip_stats({'x': [1, True]})['spend'], {})   # a record from before 0.21


if __name__ == '__main__':
    unittest.main()


class HeldTurnTests(unittest.TestCase):
    """A role that asks a subagent (the scout) without waiting and ends its turn: Claude Code goes on with the turn when
    the subagent reports, so kovan holds the first answer and adds both parts up."""

    def session(self, known=True):
        s = server.ManagedSession('t-held', 'held', False, '/tmp')
        s.model_seen = {} if known else None
        s.status = 'working'
        return s

    def result(self, s, text, main, models, error=False):
        keys = ('inputTokens', 'outputTokens', 'cacheReadInputTokens', 'cacheCreationInputTokens')
        s.handle({'type': 'result', 'result': text, 'is_error': error, 'duration_ms': 1000,
                  'usage': dict(zip(('input_tokens', 'output_tokens', 'cache_read_input_tokens',
                                     'cache_creation_input_tokens'), main)),
                  'modelUsage': {m: dict(zip(keys, v)) for m, v in models.items()}})

    def scout_runs(self, s):
        s.handle({'type': 'system', 'subtype': 'task_started', 'task_id': 'a1', 'task_type': 'local_agent',
                  'is_backgrounded': True})
        s.handle({'type': 'system', 'subtype': 'background_tasks_changed', 'tasks': [
            {'task_id': 'a1', 'task_type': 'local_agent'}, {'task_id': 'b1', 'task_type': 'local_bash'}]})

    def test_an_answer_given_while_the_scout_runs_waits_for_its_report(self):
        s = self.session()
        self.scout_runs(s)
        self.result(s, '```json\n{"status": "pending"}\n```', (10, 100, 5000, 200),
                    {'opus': (10, 100, 5000, 200), 'sonnet': (5, 50, 1000, 100)})
        self.assertEqual(s.status, 'working')
        self.assertIsNotNone(s.held_at)
        self.assertFalse(s.held_too_long())
        s.handle({'type': 'system', 'subtype': 'task_notification', 'task_id': 'a1', 'status': 'completed'})
        s.handle({'type': 'system', 'subtype': 'background_tasks_changed',
                  'tasks': [{'task_id': 'b1', 'task_type': 'local_bash'}]})       # a dev server may go on running
        self.assertEqual(s.agent_tasks, set())
        self.result(s, 'done', (2, 40, 6000, 50), {'opus': (12, 140, 11000, 250), 'sonnet': (9, 90, 3000, 150)})
        self.assertEqual((s.status, s.held_at, s.last_result), ('ready', None, 'done'))
        u = s.last_usage
        self.assertEqual((u['in'], u['out'], u['cache_read'], u['cache_write'], u['ms']), (12, 140, 11000, 250, 2000))
        self.assertEqual(u['helpers'], {'in': 9, 'out': 90, 'cache_read': 3000, 'cache_write': 150})   # the scout's
        s.handle({'type': 'user', 'message': {'content': 'next task'}})                # a new prompt: a new turn
        self.result(s, 'ok', (1, 10, 100, 0), {'opus': (13, 150, 11100, 250), 'sonnet': (9, 90, 3000, 150)})
        self.assertEqual((s.last_usage['in'], s.last_usage['out'], s.last_usage.get('helpers')), (1, 10, None))

    def test_a_held_answer_is_taken_when_no_report_follows(self):
        s = self.session()
        self.scout_runs(s)
        self.result(s, 'waiting for the scout', (1, 1, 1, 1), {'opus': (1, 1, 1, 1)})
        s.held_at -= server.HELD_LIMIT + 1
        self.assertTrue(s.held_too_long())
        s = self.session()
        self.scout_runs(s)
        self.result(s, 'error', (1, 1, 1, 1), {'opus': (1, 1, 1, 1)}, error=True)   # an error is not held
        self.assertEqual(s.status, 'ready')
        s = self.session()
        s.handle({'type': 'system', 'subtype': 'task_started', 'task_id': 'f1', 'task_type': 'local_agent',
                  'is_backgrounded': False})                                     # a scout the role waited for
        self.assertEqual(s.agent_tasks, set())
        s.handle({'type': 'system', 'subtype': 'task_started', 'task_id': 'a2', 'task_type': 'local_agent',
                  'is_backgrounded': True})
        s.handle({'type': 'system', 'subtype': 'task_updated', 'task_id': 'a2', 'patch': {'status': 'killed'}})
        self.assertEqual(s.agent_tasks, set())

    def test_helpers_need_known_totals(self):
        s = self.session(known=False)                 # a session kovan found running: its totals so far are unknown
        self.result(s, 'a', (1, 1, 100, 0), {'opus': (50, 50, 9000, 10)})
        self.assertNotIn('helpers', s.last_usage)
        s.handle({'type': 'user', 'message': {'content': 'go on'}})
        self.result(s, 'b', (1, 1, 100, 0), {'opus': (51, 51, 9100, 10)})
        self.assertNotIn('helpers', s.last_usage)    # grew by exactly the main thread's usage
        s.handle({'type': 'user', 'message': {'content': 'again'}})
        self.result(s, 'c', (1, 1, 100, 0), {'opus': (2, 1, 100, 0), 'haiku': (5, 5, 500, 0)})   # a new process
        self.assertEqual(s.last_usage['helpers'], {'in': 6, 'out': 5, 'cache_read': 500, 'cache_write': 0})

    def test_a_resumed_session_counts_on_from_its_last_totals(self):
        totals = {'claude-opus-5-5': {'inputTokens': 64, 'outputTokens': 130359, 'cacheReadInputTokens': 5315030,
                                      'cacheCreationInputTokens': 1033236, 'costUSD': 11.9}}
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 't.jsonl')
            with open(path, 'w') as f:
                f.write(json.dumps({'type': 'user', 'message': {'content': 'cost-state is only a word here'}}) + '\n')
                f.write(json.dumps({'type': 'cost-state', 'modelUsage': {'claude-opus-5-5': {'inputTokens': 1}}}) + '\n')
                f.write(json.dumps({'type': 'cost-state', 'modelUsage': totals}) + '\n')     # the last one counts
                f.write('{not json "cost-state"\n')
            seen = server.restored_usage(path)
            self.assertEqual(server.restored_usage(os.path.join(d, 'missing.jsonl')), {})
        self.assertEqual(seen, {'claude-opus-5-5': {'in': 64, 'out': 130359, 'cache_read': 5315030,
                                                    'cache_write': 1033236}})
        s = self.session()
        s.model_seen = seen                           # the planner's session, resumed for the next milestone
        main = (4, 12072, 86778, 94079)
        self.result(s, 'plan', main, {'claude-opus-5-5': (68, 142431, 5401808, 1127315)})   # restored + this turn
        self.assertNotIn('helpers', s.last_usage)    # the old totals are not this turn's helpers
        s = self.session()
        s.model_seen = seen
        self.result(s, 'plan', main, {'claude-opus-5-5': main})       # the totals were not restored after all
        self.assertNotIn('helpers', s.last_usage)

    def test_kovan_resumes_a_session_from_the_totals_its_transcript_left(self):
        import threading
        import types
        import uuid
        sid = str(uuid.uuid4())
        old = (server.STORE, server.ManagedSession.start)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, sid + '.jsonl')
            with open(path, 'w') as f:
                f.write(json.dumps({'type': 'cost-state', 'modelUsage': {'opus': {'inputTokens': 3, 'outputTokens': 4,
                                    'cacheReadInputTokens': 5, 'cacheCreationInputTokens': 6}}}) + '\n')
            server.STORE = types.SimpleNamespace(
                lock=threading.Lock(), live_sessions=lambda: {}, scan=lambda live: None,
                transcripts={sid: types.SimpleNamespace(path=path, directory=d)})
            server.ManagedSession.start = lambda self: None
            try:
                m = server.Manager([d])
                resumed = m.start(sid=sid)
                fresh = m.start()
            finally:
                server.STORE, server.ManagedSession.start = old
        self.assertEqual(resumed.model_seen, {'opus': {'in': 3, 'out': 4, 'cache_read': 5, 'cache_write': 6}})
        self.assertEqual(fresh.model_seen, {})

    def test_the_department_pays_for_its_helpers(self):
        from kovan import crew as crew_mod
        crews = crew_mod.Crews.__new__(crew_mod.Crews)
        c = {'id': 'c', 'options': {}, 'plan': None}
        crews.note_reading = lambda *a: None
        crews.add_usage(c, 'developer', {'in': 1, 'out': 2, 'cache_read': 30, 'cache_write': 4, 'ms': 5,
                                         'helpers': {'in': 10, 'out': 20, 'cache_read': 300, 'cache_write': 40}}, None)
        row = c['usage']['roles']['developer']
        self.assertEqual((row['in'], row['out'], row['cache_read'], row['cache_write'], row['helpers']),
                         (11, 22, 330, 44, 370))


class ScoutGuardTests(unittest.TestCase):
    """The PreToolUse guard (scoutguard.py) that turns a coding role's long run of searches to the scout."""

    def setUp(self):
        from kovan import scoutguard
        self.sg = scoutguard

    def msg(self, mid, *calls, ctx=0, side=False):
        lines = []
        for i, (name, inp) in enumerate(calls):
            d = {'type': 'assistant', 'message': {'id': mid, 'content': [
                {'type': 'tool_use', 'id': '%s-%d' % (mid, i), 'name': name, 'input': inp}]}}
            if ctx:
                d['message']['usage'] = {'input_tokens': 10, 'cache_read_input_tokens': ctx, 'cache_creation_input_tokens': 0}
            if side:
                d['isSidechain'] = True
            lines.append(json.dumps(d))
            lines.append(json.dumps({'type': 'user', 'message': {'content': [{'type': 'tool_result', 'content': 'x'}]}}))
        return lines

    def searches(self, n, start=0, ctx=120000):
        out = []
        for i in range(start, start + n):
            out += self.msg('s%d' % i, ('Bash', {'command': 'cd svc && grep -rn "Foo%d" src | head; sed -n 1,40p a.java' % i}),
                            ctx=ctx)
        return out

    def ask(self, lines, tool='Bash', inp=None, **event):
        return self.sg.decide(dict({'tool_name': tool, 'tool_input': inp or {'command': 'git grep -n Bar'}}, **event), lines)

    def test_after_a_few_searches_the_next_one_goes_to_the_scout(self):
        self.assertIsNone(self.ask(self.searches(3)))
        out = self.ask(self.searches(4))['hookSpecificOutput']
        self.assertEqual((out['hookEventName'], out['permissionDecision']), ('PreToolUse', 'deny'))
        reason = out['permissionDecisionReason']
        self.assertTrue(reason.startswith(self.sg.MARK))
        self.assertIn('4 searches since you last changed something', reason)
        self.assertIn('about 120k tokens now', reason)
        self.assertIn('subagent_type "scout"', reason)
        self.assertIsNotNone(self.ask(self.searches(9), tool='Grep', inp={'pattern': 'x'}))
        self.assertIsNotNone(self.ask(self.searches(9), tool='Glob', inp={'pattern': '**/*.go'}))

    def test_reading_editing_and_running_are_never_refused(self):
        lines = self.searches(9)
        for tool, inp in (('Read', {'file_path': 'a.java'}), ('Bash', {'command': 'sed -n 10,80p a.java'}),
                          ('Edit', {'file_path': 'a.java'}), ('Bash', {'command': 'make test'}),
                          ('Agent', {'subagent_type': 'scout', 'prompt': 'where is Foo used?'})):
            self.assertIsNone(self.ask(lines, tool, inp), tool)

    def test_a_change_a_command_or_a_scout_answer_starts_a_new_stretch(self):
        for tool, inp in (('Edit', {'file_path': 'a.java'}), ('Bash', {'command': 'make test'}),
                          ('Agent', {'subagent_type': 'scout', 'prompt': 'where is Foo used?'})):
            lines = self.searches(6) + self.msg('x', (tool, inp)) + self.searches(3, 10)
            self.assertIsNone(self.ask(lines), tool)
            self.assertIsNotNone(self.ask(lines + self.searches(1, 20)), tool)

    def test_reads_between_searches_neither_count_nor_end_the_stretch(self):
        lines = []
        for i in range(4):
            lines += self.searches(1, i) + self.msg('r%d' % i, ('Read', {'file_path': 'b%d.java' % i}))
        self.assertIsNotNone(self.ask(lines))
        self.assertIsNone(self.ask(self.searches(2) + self.msg('r', ('Read', {'file_path': 'b.java'})) * 3))

    def test_the_scout_s_own_searches_go_ahead(self):
        self.assertIsNone(self.ask(self.searches(9), tool='Grep', inp={'pattern': 'x'}, agent_id='a1', agent_type='scout'))
        side = []
        for i in range(8):
            side += self.msg('side%d' % i, ('Grep', {'pattern': 'x'}), side=True)
        self.assertIsNone(self.ask(side + self.searches(2)))         # subagent lines are not the role's searches

    def test_the_request_making_the_call_is_not_counted_against_it(self):
        lines = self.searches(3) + self.msg('now', ('Bash', {'command': 'rg Foo'}), ('Grep', {'pattern': 'Bar'}))
        self.assertIsNone(self.ask(lines, tool_use_id='now-0'))          # its parallel calls get the same answer
        self.assertIsNone(self.ask(lines, tool='Grep', inp={'pattern': 'Bar'}, tool_use_id='now-1'))
        self.assertIsNotNone(self.ask(lines))                             # written before: it counts as the 4th

    def test_a_broken_event_or_transcript_fails_open(self):
        self.assertIsNone(self.ask(['not json', '{"type": "assistant"}']))
        proc = subprocess.run([sys.executable, os.path.join(os.path.dirname(self.sg.__file__), 'scoutguard.py')],
                              input='{"tool_name": "Bash", "tool_input": {"command": "grep x"}, "transcript_path": "/nope"}',
                              capture_output=True, text=True, timeout=30)
        self.assertEqual((proc.returncode, proc.stdout), (0, ''))
        path = os.path.join(tempfile.mkdtemp(prefix='kovan-scoutguard-'), 't.jsonl')
        with open(path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(self.searches(5)) + '\n')
        proc = subprocess.run([sys.executable, os.path.join(os.path.dirname(self.sg.__file__), 'scoutguard.py')],
                              input=json.dumps({'tool_name': 'Bash', 'tool_input': {'command': 'grep -rn x .'},
                                                'transcript_path': path}),
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(json.loads(proc.stdout)['hookSpecificOutput']['permissionDecision'], 'deny')


class TripGuardTests(unittest.TestCase):
    """The PostToolUse reminder (tripguard.py) on transcripts shaped like Claude Code's: one line per content block."""

    def setUp(self):
        from kovan import tripguard
        self.tg = tripguard

    def msg(self, mid, *calls, ctx=0, side=False):
        lines = []
        for name, inp in calls:
            d = {'type': 'assistant', 'message': {'id': mid, 'content': [{'type': 'tool_use', 'name': name, 'input': inp}]}}
            if ctx:
                d['message']['usage'] = {'input_tokens': 10, 'cache_read_input_tokens': ctx, 'cache_creation_input_tokens': 0}
            if side:
                d['isSidechain'] = True
            lines.append(json.dumps(d))
            lines.append(json.dumps({'type': 'user', 'message': {'content': [{'type': 'tool_result', 'content': 'x'}]}}))
        return lines

    def reads(self, n, start=0, ctx=90000):
        out = []
        for i in range(start, start + n):
            out += self.msg('m%d' % i, ('Bash', {'command': 'sed -n %d,%dp a.py' % (i, i + 40)}), ctx=ctx)
        return out

    def answer(self, lines, tool='Read', inp=None):
        return self.tg.decide({'tool_name': tool, 'tool_input': inp or {'file_path': 'a.py'}}, lines)

    def test_a_run_of_single_reads_gets_one_reminder_with_the_context_size(self):
        self.assertIsNone(self.answer(self.reads(4)))           # 3 finished single reads before the current one
        out = self.answer(self.reads(5))
        text = out['hookSpecificOutput']['additionalContext']
        self.assertEqual(out['hookSpecificOutput']['hookEventName'], 'PostToolUse')
        self.assertIn('last 4 requests each made a single read', text)
        self.assertIn('about 90k tokens now', text)
        self.assertTrue(text.startswith(self.tg.MARK))

    def test_parallel_work_and_edits_break_the_run(self):
        lines = self.reads(3) + self.msg('p', ('Read', {'file_path': 'a.py'}), ('Read', {'file_path': 'b.py'})) + self.reads(4, 10)
        self.assertIsNone(self.answer(lines))                    # only 3 single reads after the parallel request
        lines = self.reads(3) + self.msg('e', ('Edit', {'file_path': 'a.py'})) + self.reads(4, 10)
        self.assertIsNone(self.answer(lines))
        self.assertIsNone(self.answer(self.reads(8), tool='Edit', inp={'file_path': 'a.py'}))   # the current call works
        self.assertIsNone(self.answer(self.reads(8), tool='Bash', inp={'command': 'make test'}))

    def test_a_reminder_waits_quiet_requests_before_the_next(self):
        mark = json.dumps({'type': 'attachment', 'attachment': {'type': 'hook_additional_context',
                                                                 'content': [self.tg.MARK + '. Your last 4 …']}})
        lines = self.reads(5) + [mark] + self.reads(self.tg.QUIET - 1, 5)
        self.assertIsNone(self.answer(lines))
        self.assertIsNotNone(self.answer(lines + self.reads(2, 100)))

    def test_subagent_lines_are_not_the_role_s_requests(self):
        lines = []
        for i in range(6):
            lines += self.msg('s%d' % i, ('Read', {'file_path': 'x'}), side=True)
        self.assertIsNone(self.answer(lines + self.reads(2)))

    def test_a_cut_tail_and_a_broken_transcript_fail_open(self):
        path = os.path.join(tempfile.mkdtemp(prefix='kovan-tripguard-'), 't.jsonl')
        with open(path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(['{"broken'] + self.reads(6)) + '\n')
        lines = self.tg.tail(path, size=os.path.getsize(path) - 3)
        self.assertNotIn('{"broken', lines[0])
        self.assertIsNotNone(self.answer(lines))
        self.assertIsNone(self.answer(['not json', '{"type": "assistant"}']))
