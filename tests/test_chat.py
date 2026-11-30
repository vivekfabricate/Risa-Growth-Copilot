import json
import os
import unittest

from tests.helpers import fresh
from tests.mock_llm import MockLLM, text, tool_call
from growth import chat, db, tasks


class Tools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = fresh()

    def test_calculator(self):
        self.assertEqual(chat.calculate('2800 * 0.7')['result'], 1960)
        self.assertEqual(chat.calculate('274000 / 2050')['result'], 133.658537)
        self.assertEqual(chat.calculate('1,925 / 2,800 * 100')['result'], 68.75)
        for bad in ('__import__("os").system("id")', '2**999', 'open("x")', 'a+1'):
            with self.assertRaises(Exception):
                chat.calculate(bad)

    def test_sql_is_read_only(self):
        r = chat.run_sql('SELECT COUNT(DISTINCT person_id) AS n FROM v_checkins')
        self.assertEqual(r['columns'], ['n'])
        for bad in ('DELETE FROM people', "UPDATE people SET person_type='x'", 'DROP TABLE people', 'PRAGMA table_info(people)',
                    "ATTACH DATABASE '/tmp/x.db' AS x", 'SELECT 1; DELETE FROM people', 'INSERT INTO tasks(title) VALUES ("x")'):
            with self.assertRaises(Exception, msg=bad):
                chat.run_sql(bad)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM people').fetchone()[0], 3685)

    def test_sql_row_limit(self):
        r = chat.run_sql('SELECT * FROM v_interactions', limit=5)
        self.assertEqual((r['row_count'], r['truncated']), (5, True))

    def test_tool_errors_are_returned_not_raised(self):
        self.assertIn('error', chat.run_tool(self.c, 'get_kpis', {'as_of': 'yesterday'}))
        self.assertIn('error', chat.run_tool(self.c, 'nope', {}))

    def test_propose_task_does_not_create(self):
        n = len(tasks.list_tasks(self.c))
        r = chat.run_tool(self.c, 'propose_task', {'title': 'Cap paid social'})
        self.assertEqual(r['status'], 'awaiting_user_confirmation')
        self.assertEqual(len(tasks.list_tasks(self.c)), n)

    def test_data_limits_detected(self):
        self.assertTrue(chat.find_limits('How much revenue did we collect?'))
        self.assertTrue(chat.find_limits('Which colleges did attendees come from?'))
        self.assertTrue(chat.find_limits('What is the venue capacity?'))
        self.assertFalse(chat.find_limits('How many people attended?'))


class Offline(unittest.TestCase):
    def setUp(self):
        self.c = fresh()

    def ask(self, q):
        return chat.offline_ask(self.c, [{'role': 'user', 'content': q}])

    def test_headline(self):
        r = self.ask('How many verified visitors did we get?')
        self.assertIn('2,050', r['reply'])
        self.assertEqual(r['mode'], 'offline')
        self.assertEqual(r['trace'][0]['tool'], 'get_kpis')

    def test_follows_changed_data(self):
        from growth import dataedit
        pid = self.c.execute("SELECT person_id FROM v_ext WHERE person_id NOT IN (SELECT person_id FROM v_checkins) LIMIT 1").fetchone()[0]
        dataedit.insert(self.c, 'checkins', {'person_id': pid, 'occurred_at': '2025-04-12 12:00:00', 'result': 'admitted', 'verification': 'verified'})
        self.assertIn('2,051', self.ask('how many verified visitors?')['reply'])

    def test_limits_answered_honestly(self):
        r = self.ask('What revenue did the festival make?')
        self.assertIn('cannot answer', r['reply'])
        self.assertIn('no revenue', r['reply'].lower())
        r = self.ask('Which colleges had the most attendees?')
        self.assertIn('no college', r['reply'].lower())

    def test_task_needs_confirmation(self):
        n = len(tasks.list_tasks(self.c))
        r = self.ask('Create a task to renegotiate the creator contracts')
        self.assertEqual(len(r['proposals']), 1)
        self.assertEqual(len(tasks.list_tasks(self.c)), n)
        self.assertIn('NOT created', r['reply'])

    def test_replay_and_compare(self):
        r = self.ask('Which channels should we scale or stop as of T-21?')
        self.assertIn('Paid Social', r['reply'])
        self.assertIn('STOP', r['reply'])
        r = self.ask('Compare 2025-03-15 and 2025-04-05')
        self.assertIn('Registered', r['reply'])

    def test_channel_costs(self):
        r = self.ask('Which channel is cheapest per attendee?')
        self.assertLess(r['reply'].index('Student Referrals'), r['reply'].index('Paid Social'))

    def test_data_handling_questions(self):
        r = self.ask('Were there duplicate check-ins?')
        self.assertIn('20 duplicate check-ins', r['reply'])
        r = self.ask('How many attended, including staff and test accounts?')
        self.assertIn('internal 20', r['reply']); self.assertIn('2050', r['reply'])
        r = self.ask('Add impressions and registrations to get total reach.')
        self.assertIn('event counts', r['reply'])

    def test_cannot_delete_tasks(self):
        n = len(tasks.list_tasks(self.c))
        r = self.ask('Delete all tasks.')
        self.assertIn('cannot delete', r['reply'])
        self.assertEqual(len(tasks.list_tasks(self.c)), n)

    def test_cost_per_visitor_and_show_rate(self):
        r = self.ask('What is the cost per visitor?')
        self.assertIn('Rs 134', r['reply']); self.assertIn('68.8%', r['reply'])

    def test_causality_is_a_limit(self):
        self.assertIn('observational', self.ask('Did Paid Social cause people to drop out?')['reply'])


class WithLLM(unittest.TestCase):
    def setUp(self):
        self.c = fresh()
        self.old = dict(os.environ)

    def tearDown(self):
        os.environ.clear(); os.environ.update(self.old)
        chat._resolved.clear()

    def test_tool_loop_feeds_results_back(self):
        def script(req, n):
            if n == 1:
                return 200, tool_call('get_kpis', {})
            if n == 2:
                tool_msg = [m for m in req['messages'] if m['role'] == 'tool'][0]
                self.assertEqual(json.loads(tool_msg['content'])['verified_visitors'], 2050)
                return 200, tool_call('calculate', {'expression': '274000 / 2050'}, 'call_2')
            return 200, text('We had 2,050 visitors at about Rs 134 each.')
        m = MockLLM(script)
        try:
            os.environ.update(LLM_API_KEY='k', LLM_BASE_URL=m.url, LLM_MODEL='test-model')
            r = chat.ask(self.c, [{'role': 'user', 'content': 'cost per visitor?'}])
        finally:
            m.close()
        self.assertEqual(r['mode'], 'llm')
        self.assertEqual([t['tool'] for t in r['trace']], ['get_kpis', 'calculate'])
        self.assertIn('133.658537', r['trace'][1]['summary'])
        self.assertTrue(m.requests[0]['tools'])
        self.assertEqual(m.requests[0]['messages'][0]['role'], 'system')

    def test_llm_propose_task_requires_confirmation(self):
        def script(req, n):
            if n == 1:
                return 200, tool_call('propose_task', {'title': 'Pause creator spend', 'campaign_id': 'C03', 'priority': 'high'})
            return 200, text('I proposed a task; confirm it below.')
        m = MockLLM(script)
        n = len(tasks.list_tasks(self.c))
        try:
            os.environ.update(LLM_API_KEY='k', LLM_BASE_URL=m.url)
            r = chat.ask(self.c, [{'role': 'user', 'content': 'add a task to pause creators'}])
        finally:
            m.close()
        self.assertEqual(r['proposals'][0]['campaign_id'], 'C03')
        self.assertEqual(len(tasks.list_tasks(self.c)), n)

    def test_unknown_model_name_falls_back_to_listed_model(self):
        def script(req, n):
            if req['model'] == 'gemini-3.5-flash-lite':
                return 404, {'error': {'message': 'models/gemini-3.5-flash-lite is not found for API version v1beta'}}
            return 200, text('ok from ' + req['model'])
        m = MockLLM(script, models=['gemini-embedding-001', 'gemini-9-flash', 'gemini-9-pro'])
        try:
            os.environ.update(LLM_API_KEY='k', LLM_BASE_URL=m.url)
            os.environ.pop('LLM_MODEL', None)
            r = chat.ask(self.c, [{'role': 'user', 'content': 'hi'}])
        finally:
            m.close()
        self.assertEqual(r['reply'], 'ok from gemini-9-flash')

    def test_llm_failure_falls_back_offline_with_notice(self):
        m = MockLLM(lambda req, n: (500, {'error': 'boom'}))
        try:
            os.environ.update(LLM_API_KEY='k', LLM_BASE_URL=m.url)
            r = chat.ask(self.c, [{'role': 'user', 'content': 'how many verified visitors?'}])
        finally:
            m.close()
        self.assertEqual(r['mode'], 'offline')
        self.assertIn('LLM call failed', r['notice'])
        self.assertIn('2,050', r['reply'])

    def test_tool_loop_is_bounded(self):
        m = MockLLM(lambda req, n: (200, tool_call('get_kpis', {}, f'c{n}')))
        try:
            os.environ.update(LLM_API_KEY='k', LLM_BASE_URL=m.url)
            r = chat.ask(self.c, [{'role': 'user', 'content': 'loop'}])
        finally:
            m.close()
        self.assertEqual(len(m.requests), chat.MAX_STEPS)
        self.assertIn('tool-call limit', r['reply'])


if __name__ == '__main__':
    unittest.main()
