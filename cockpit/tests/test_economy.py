"""Round trips: which tool calls only read, and how a session counts the requests of a turn."""
import os
import sys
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
        self.assertEqual(economy.trip_stats(trips), {'trips': 4, 'tools': 5, 'read': 3, 'parallel': 1})
        self.assertIsNone(economy.trip_stats({}))

    def test_the_count_is_bounded(self):
        trips = {}
        for i in range(30):
            economy.count_trip(trips, 'm%d' % i, 'Read', {}, limit=10)
        economy.count_trip(trips, 'm0', 'Read', {}, limit=10)              # a known request still counts its calls
        self.assertEqual(economy.trip_stats(trips), {'trips': 10, 'tools': 11, 'read': 10, 'parallel': 1})

    def test_a_session_counts_the_requests_of_its_turn(self):
        s = server.ManagedSession('t-trips', 'trips', False, '/tmp')
        def tool(mid, name, inp):
            s.handle({'type': 'assistant', 'message': {'id': mid, 'content': [{'type': 'tool_use', 'name': name, 'input': inp}]}})
        tool('m1', 'Bash', {'command': 'sed -n 1,5p a.py'})
        tool('m1', 'Read', {'file_path': '/tmp/b'})
        tool('m2', 'Edit', {'file_path': '/tmp/b'})
        s.handle({'type': 'assistant', 'parent_tool_use_id': 'x',                 # a subagent's call is not the role's
                  'message': {'id': 'm9', 'content': [{'type': 'tool_use', 'name': 'Read', 'input': {}}]}})
        self.assertEqual(economy.trip_stats(s.turn_trips), {'trips': 2, 'tools': 3, 'read': 1, 'parallel': 1})


if __name__ == '__main__':
    unittest.main()
