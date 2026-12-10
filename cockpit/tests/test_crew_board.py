"""Board storage: the boardroom lives in an append-only <state>/crews/<id>.board.jsonl; the crew JSON no longer holds it.

    python -m unittest tests.test_crew_board -v
"""
import json
import os
import stat
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kovan import crew  # noqa: E402
from test_crews import CrewTestCase  # noqa: E402


class BoardStorageTests(CrewTestCase):
    def files(self, c):
        d = os.path.join(self.state, 'crews')
        return os.path.join(d, c['id'] + '.json'), os.path.join(d, c['id'] + '.board.jsonl')

    def lines(self, path):
        with open(path, encoding='utf-8') as f:
            return [json.loads(x) for x in f]

    def mode(self, path):
        return stat.S_IMODE(os.stat(path).st_mode)

    def test_the_board_is_appended_to_its_own_file(self):
        c = self.new()
        for i in range(5):
            self.crews.say(c, 'kovan', 'line %d ' % i + 'x' * 5000, save=i % 2 == 0)
        path, board = self.files(c)
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        self.assertNotIn('board', data)                                  # the JSON no longer carries the board
        self.assertLess(os.path.getsize(path), 8000)
        self.assertEqual([e['id'] for e in self.lines(board)], [e['id'] for e in c['board']])
        self.assertEqual((self.mode(path), self.mode(board), self.mode(os.path.dirname(path))), (0o600, 0o600, 0o700))
        self.assertEqual([x for x in os.listdir(os.path.dirname(path)) if x.endswith('.tmp')], [])
        again = crew.Crews(self.state).items[c['id']]
        self.assertEqual(again['board'], c['board'])                    # a restart reads it back
        self.crews.act(c['id'], 'delete')
        self.assertFalse(os.path.exists(path) or os.path.exists(board))

    def test_memory_keeps_the_last_entries_the_file_keeps_all(self):
        c = self.new()
        with mock.patch.object(crew, 'BOARD_LIMIT', 20):
            for i in range(30):
                self.crews.say(c, 'kovan', 'line %d' % i, save=False)
            self.crews.save(c)
            self.assertEqual(len(c['board']), 20)
            _, board = self.files(c)
            self.assertEqual(len(self.lines(board)), 32)                    # two lines from create(), then 30
            again = crew.Crews(self.state).items[c['id']]
            self.assertEqual([e['text'] for e in again['board']], ['line %d' % i for i in range(10, 30)])

    def test_an_old_crew_file_with_its_board_inside_is_moved_on_its_first_save(self):
        c = self.new()
        path, board = self.files(c)
        old = {k: v for k, v in c.items()}
        old['board'] = [{'id': 'b%03d' % i, 'ts': 1000 + i, 'speaker': 'kovan', 'to': None, 'kind': 'status',
                         'text': 'old line %d' % i, 'milestone': None} for i in range(300)]
        os.remove(board)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(old, f, ensure_ascii=False, indent=1)
        with open(path, 'rb') as f:
            raw = f.read()
        loaded = crew.Crews(self.state)
        c2 = loaded.items[c['id']]
        self.assertEqual(c2['board'], old['board'])                     # loads unchanged…
        with open(path, 'rb') as f:
            self.assertEqual(f.read(), raw)                             # …and nothing is written until a save
        self.assertFalse(os.path.exists(board))
        loaded.say(c2, 'kovan', 'the first new line')                   # appends, then saves: the move happens
        with open(path, encoding='utf-8') as f:
            self.assertNotIn('board', json.load(f))
        self.assertEqual([e['text'] for e in self.lines(board)], ['old line %d' % i for i in range(300)] + ['the first new line'])
        self.assertEqual(self.mode(board), 0o600)
        loaded.say(c2, 'kovan', 'and another')
        self.assertEqual(len(self.lines(board)), 302)                   # appended once, not rewritten
        again = crew.Crews(self.state).items[c['id']]
        self.assertEqual([e['id'] for e in again['board']], [e['id'] for e in c2['board']])

    def test_a_move_cut_short_by_a_crash_loses_nothing(self):
        c = self.new()
        path, board = self.files(c)
        old = dict(c, board=[{'id': 'b%d' % i, 'ts': i, 'speaker': 'kovan', 'kind': 'status', 'text': 'old %d' % i}
                             for i in range(3)])
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(old, f)
        with open(board, 'w', encoding='utf-8') as f:                   # the board file was written, the JSON was not
            for e in old['board'] + [{'id': 'new', 'ts': 9, 'speaker': 'kovan', 'kind': 'status', 'text': 'new'}]:
                f.write(json.dumps(e) + '\n')
        again = crew.Crews(self.state).items[c['id']]
        self.assertEqual([e['text'] for e in again['board']], ['old 0', 'old 1', 'old 2', 'new'])

    def test_a_half_written_line_and_a_large_file(self):
        c = self.new()
        _, board = self.files(c)
        with open(board, 'a', encoding='utf-8') as f:
            f.write('{"id": "cut", "te')                                 # a crash in the middle of a line
        loaded = crew.Crews(self.state)
        c2 = loaded.items[c['id']]
        self.assertEqual(len(c2['board']), 2)
        loaded.say(c2, 'kovan', 'after the crash', save=False)
        self.assertEqual([e['text'] for e in self.lines(board)][-1], 'after the crash')
        with mock.patch.object(crew, 'BOARD_FILE_MAX', 200), mock.patch.object(crew, 'BOARD_LIMIT', 2):
            for i in range(10):
                loaded.say(c2, 'kovan', 'line %d' % i, save=False)
            crew.Crews(self.state)
            self.assertEqual([e['text'] for e in self.lines(board)], ['line 8', 'line 9'])   # cut to the last entries

    def test_the_tail_is_read_from_the_end_of_a_long_file(self):
        path = os.path.join(self.tmp, 'long.jsonl')
        with open(path, 'w', encoding='utf-8') as f:
            for i in range(300):
                f.write(crew.board_line({'id': i, 'text': 'é' * (i % 7) * 900}))
        entries, size, whole = crew.read_tail(path, 25)
        self.assertEqual([e['id'] for e in entries], list(range(275, 300)))
        self.assertEqual((size, whole), (os.path.getsize(path), True))
        self.assertEqual([e['id'] for e in crew.read_tail(path, 1000)[0]], list(range(300)))
        self.assertEqual(crew.read_tail(os.path.join(self.tmp, 'missing.jsonl'), 5), ([], 0, True))

    def test_crew_files_are_written_atomically(self):
        c = self.new()
        path, _ = self.files(c)
        with mock.patch.object(crew.json, 'dumps', side_effect=ValueError('boom')):
            with self.assertRaises(ValueError):
                self.crews.save(c)
        with open(path, encoding='utf-8') as f:
            self.assertEqual(json.load(f)['id'], c['id'])               # the old file is intact, no temp file left
        self.assertEqual([x for x in os.listdir(os.path.dirname(path)) if x.endswith('.tmp')], [])


if __name__ == '__main__':
    unittest.main()
