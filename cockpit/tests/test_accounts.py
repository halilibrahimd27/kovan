"""Department budgets and the closing accounts (Faz 2/3): with a goal budget each department may get a share of it;
over its share the crew asks you before that role's next turn. When the goal is done the Finance desk closes its books.

    python -m unittest tests.test_accounts -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kovan import crew, crew_text, economy, server  # noqa: E402
from test_crews import CrewTestCase, fenced  # noqa: E402


class ShareOptionTests(unittest.TestCase):
    def test_shares_are_whole_percents_per_role(self):
        f = crew._share_map
        self.assertEqual(f({'tester': '20', 'developer': 0, 'reviewer': ''}), {'tester': 20})
        self.assertEqual(f(None), {})
        for bad in ({'tester': 101}, {'tester': 'x'}, {'tester': 0.5}, {'Bad key!': 5}, ['tester']):
            with self.assertRaises(server.KovanError, msg=bad):
                f(bad)

    def test_weighted_tokens_and_short_numbers(self):
        self.assertEqual(economy.weighted({'in': 100, 'out': 10, 'cache_read': 1000, 'cache_write': 40}), 300)
        self.assertEqual(economy.weighted(None), 0)
        self.assertEqual((economy.kilo(950), economy.kilo(12345), economy.kilo(1234567)), ('950', '12k', '1.2M'))


class AccountsTests(CrewTestCase):
    def test_points_split_by_weighted_tokens_and_codex_roles_are_left_out(self):
        c = self.new(models={'reviewer': 'codex:gpt-6.2-astra'})
        c['usage'] = {'goal_week': 10, 'roles': {'developer': {'in': 100, 'out': 100}, 'planner': {'in': 600},
                                                 'reviewer': {'out': 1000}}}
        self.assertEqual(crew.role_points(c), {'developer': 5.0, 'planner': 5.0})

    def test_a_department_over_its_share_waits_for_you_and_resume_gives_it_another_share(self):
        c = self.new(lang='tr', budget=10, shares={'developer': 20})
        self.drive(c, self.waiting_on(c, 'planner'))
        c.setdefault('usage', {}).update(goal_week=5, roles={'developer': {'in': 1000}, 'planner': {'in': 1000}})  # developer ≈2.5 ≥ 2
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, lambda c: c['phase'] == 'paused')
        self.assertEqual((c['reason'], c['share_role'], c['paused_from'], c.get('resume_at')),
                         ('department budget reached', 'developer', 'building', None))
        self.assertIn('Departman bütçesi doldu: Geliştirici haftalık limitten yaklaşık 2.5 puan kullandı; payı 10 puanlık '
                      'bütçenin %20 kadarı (2.0 puan). Payını ya da bütçeyi artır, ya da sürdür: bir pay daha açılır.',
                      [b['text'] for b in c['board']])
        s = self.crews.summary(c)
        self.assertEqual((s['reason'], s['budget']['share_reached'], s['budget']['shares']),
                         ('departman bütçesi doldu', 'developer', {'developer': {'share': 20, 'used': 2.5}}))
        self.assertFalse(s['budget']['reached'])                                  # the goal's own budget is not
        for _ in range(3):
            self.crews.tick()
        self.assertEqual(c['phase'], 'paused')                                     # it waits for you, not for a clock
        self.crews.act(c['id'], 'resume')
        self.assertEqual(c['usage']['share_base'], {'developer': 2.5})
        self.assertNotIn('share_role', c)
        self.drive(c, self.waiting_on(c, 'developer'))
        self.assertEqual(self.crews.summary(c)['budget']['shares']['developer']['used'], 0)

    def test_without_a_budget_shares_do_nothing(self):
        c = self.new(shares={'developer': 5})
        self.drive(c, self.waiting_on(c, 'planner'))
        c.setdefault('usage', {}).update(goal_week=50, roles={'developer': {'in': 1000}})
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, self.waiting_on(c, 'developer'))
        self.assertIsNone(self.crews.summary(c)['budget'])

    def test_the_finance_desk_closes_the_books_when_the_goal_is_done_and_a_new_goal_starts_from_zero(self):
        c = self.new(lang='tr', budget=10, shares={'reviewer': 10})
        self.drive(c, self.waiting_on(c, 'planner'))
        self.role(c, 'planner').reply(fenced(self.plan(1)))
        self.drive(c, self.waiting_on(c, 'developer'))
        with open(os.path.join(self.work, 'a.txt'), 'w') as f:
            f.write('a\n')
        self.role(c, 'developer').reply(fenced({'status': 'done', 'summary': 'Wrote a.', 'files': ['a.txt']}))
        self.drive(c, self.waiting_on(c, 'reviewer'))
        c.setdefault('usage', {}).update(goal_week=6, roles={'developer': {'in': 3000, 'turns': 1}, 'planner': {'in': 1000, 'turns': 1},
                                              'reviewer': {'in': 2000, 'turns': 1}})
        c['plan']['milestones'][0].setdefault('usage', {})['spend'] = {'read': [4, 300], 'run': [2, 100]}
        self.role(c, 'reviewer').reply(fenced({'verdict': 'approve', 'summary': 'Good.', 'issues': [],
                                               'commit_message': 'feat: a'}))
        self.drive(c, lambda c: c['phase'] == 'done')
        lines = [b['text'] for b in c['board']]
        closing = [t for t in lines if t.startswith('Kapanış muhasebesi')]
        self.assertEqual(closing, ['Kapanış muhasebesi: 1 kilometre taşından 1 tamam, 3 rol turu, haftalık limitten 6 '
                                   'puan. Departmanlara göre: Geliştirici %50 (≈3.0), İnceleyici %33 (≈2.0), Planlayıcı '
                                   '%17 (≈1.0). Payını aşanlar: İnceleyici (pay %10). Yeniden gönderilen bağlamın en büyük '
                                   'payı: dosya yazdırma (%75).'], lines)
        self.assertLess(lines.index(closing[0]), lines.index('Bütün kilometre taşları tamamlandı.'))
        self.assertEqual((c['accounts']['roles'], c['accounts']['over']),
                         ({'developer': 50, 'reviewer': 33, 'planner': 17}, ['reviewer']))
        self.crews.act(c['id'], 'next', 'The next thing.')
        self.assertEqual((crew.goal_roles(c), crew.role_points(c), c['usage']['share_base']), ({}, {}, {}))
        c['usage']['roles']['developer']['in'] += 500
        self.assertEqual(crew.goal_roles(c), {'developer': {'turns': 0, 'in': 500, 'out': 0, 'cache_read': 0,
                                                            'cache_write': 0, 'resent': 0}})

    def test_the_closing_line_reads_in_english_and_names_codex_roles(self):
        c = self.new(models={'reviewer': 'codex:gpt-6.2-astra'})
        c['plan'] = {'milestones': [{'title': 'A', 'status': 'done'}, {'title': 'B', 'status': 'pending'}]}
        c['usage'] = {'roles': {'developer': {'in': 800, 'turns': 2}, 'reviewer': {'out': 12345, 'turns': 1}}}
        self.crews.closing_accounts(c)
        self.assertEqual(c['board'][-1]['text'], 'Closing accounts: 1 of 2 milestones done, 3 role turns. By department: '
                         'Developer 100%. On Codex (your OpenAI plan): Reviewer 12k output tokens.')
        self.assertEqual(crew_text.localize({'options': {'lang': 'tr'}}, c['board'][-1]['text']),
                         'Kapanış muhasebesi: 2 kilometre taşından 1 tamam, 3 rol turu. Departmanlara göre: Geliştirici '
                         '%100. Codex’te (OpenAI planın): İnceleyici 12k çıktı jetonu.')

    def test_no_usage_no_closing_line(self):
        c = self.new()
        n = len(c.get('board') or [])
        self.crews.closing_accounts(c)
        self.assertEqual(len(c.get('board') or []), n)


if __name__ == '__main__':
    unittest.main()
