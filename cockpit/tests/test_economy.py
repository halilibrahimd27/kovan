"""Round trips: which tool calls only read, and how a session counts the requests of a turn."""
import json
import os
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
