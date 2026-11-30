"""HTTP layer: real server on a random port, real requests."""
import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from tests.helpers import fresh
from growth import db
from growth.server import Handler


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fresh().close()
        cls.srv = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.base = f'http://127.0.0.1:{cls.srv.server_address[1]}'
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()

    def setUp(self):
        self.call('POST', '/api/reset', {'scope': 'all'})

    def call(self, method, path, body=None, raw=False):
        req = urllib.request.Request(self.base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req) as r:
                data = r.read()
                return (r.status, data) if raw else (r.status, json.loads(data))
        except urllib.error.HTTPError as e:
            body = e.read()
            try:
                return e.code, json.loads(body or b'{}')
            except ValueError:
                return e.code, {'text': body.decode(errors='replace')}

    def test_static_and_traversal(self):
        s, data = self.call('GET', '/', raw=True)
        self.assertEqual(s, 200); self.assertIn(b'CampusFest Growth Center', data)
        req = urllib.request.Request(self.base + '/../growth/db.py')
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req)
        self.assertEqual(cm.exception.code, 404)
        self.assertEqual(self.call('GET', '/%2e%2e/%2e%2e/etc/passwd', raw=True)[0], 404)

    def test_kpis_and_bad_asof(self):
        s, k = self.call('GET', '/api/kpis')
        self.assertEqual((s, k['verified_visitors'], k['spend_net']), (200, 2050, 274000))
        s, k = self.call('GET', '/api/kpis?asof=T-21')
        self.assertEqual(s, 200); self.assertEqual(k['verified_visitors'], 0)
        self.assertEqual(self.call('GET', '/api/kpis?asof=banana')[0], 400)

    def test_task_lifecycle_and_validation(self):
        s, t = self.call('POST', '/api/tasks', {'title': 'Test task', 'campaign_id': 'C02', 'priority': 'high'})
        self.assertEqual(s, 200); tid = t['id']
        s, t = self.call('PUT', f'/api/tasks/{tid}', {'status': 'done'})
        self.assertEqual((t['status'], bool(t['done_at'])), ('done', True))
        self.assertEqual(self.call('PUT', f'/api/tasks/{tid}', {'status': 'bogus'})[0], 400)
        self.assertEqual(self.call('POST', '/api/tasks', {'title': ''})[0], 400)
        self.assertEqual(self.call('DELETE', f'/api/tasks/{tid}')[0], 200)
        self.assertEqual(self.call('PUT', f'/api/tasks/{tid}', {'status': 'todo'})[0], 404)

    def test_persistence_across_connections(self):
        self.call('POST', '/api/tasks', {'title': 'persist me'})
        conn = db.connect()
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM tasks WHERE title='persist me'").fetchone()[0], 1)
        conn.close()

    def test_data_edit_reset_cycle(self):
        s, r = self.call('POST', '/api/data/daily_marketing', {'values': {'campaign_id': 'C06', 'activity_date': '2025-04-01', 'marketing_spend_inr': 1000}})
        self.assertEqual(s, 200)
        self.assertEqual(self.call('GET', '/api/kpis')[1]['spend_net'], 275000)
        s, d = self.call('GET', f'/api/data/daily_marketing?q={r["id"]}')
        rid = d['rows'][0]['_rid']
        self.call('DELETE', f'/api/data/daily_marketing/{rid}')
        self.assertEqual(self.call('GET', '/api/kpis')[1]['spend_net'], 274000)
        self.call('POST', '/api/data/daily_marketing', {'values': {'campaign_id': 'C06', 'activity_date': '2025-04-01', 'marketing_spend_inr': 1000}})
        self.assertEqual(self.call('POST', '/api/reset', {'scope': 'data'})[1]['kpis']['spend_net'], 274000)
        self.assertEqual(self.call('POST', '/api/data/checkins', {'values': {'occurred_at': 'x', 'campaign_id': 'C01', 'event_id': 'U-1', 'person_id': 1, 'bogus': 1}})[0], 400)
        self.assertEqual(self.call('POST', '/api/reset', {'scope': 'nope'})[0], 400)

    def test_chat_and_plan_endpoints(self):
        s, r = self.call('POST', '/api/chat', {'messages': [{'role': 'user', 'content': 'How many verified visitors?'}]})
        self.assertIn('2,050', r['reply'])
        s, p = self.call('GET', '/api/plan')
        self.assertEqual(p['outcomes']['central']['visitors'], 2465)
        s, o = self.call('POST', '/api/plan/optimise', {'channel_budget': 290000, 'e': 0.6})
        self.assertEqual(sum(o['allocation'].values()), 290000)
        s, ev = self.call('POST', '/api/plan/evaluate', {'allocation': o['allocation'], 'e': 0.6})
        self.assertEqual(ev['totals']['visitors'], 2465)

    def test_settings_validation_and_effect(self):
        self.assertEqual(self.call('POST', '/api/settings', {'thresholds': {'scale_line': 200, 'stop_line': 100}})[0], 400)
        self.call('POST', '/api/settings', {'thresholds': {'scale_line': 80, 'stop_line': 150}})
        rows = {r['campaign_id']: r for r in self.call('GET', '/api/board')[1]['rows']}
        self.assertEqual(rows['C01']['status'], 'change')       # 108 > new scale line of 80
        self.call('POST', '/api/settings', {'walkins_count_as_identified': False})
        self.assertEqual(self.call('GET', '/api/kpis')[1]['identified'], 3500)

    def test_csv_export(self):
        s, data = self.call('GET', '/api/export/tasks.csv', raw=True)
        self.assertEqual(s, 200); self.assertTrue(data.startswith(b'id,title'))
        self.assertEqual(self.call('GET', '/api/export/nothing.csv')[0], 404)


if __name__ == '__main__':
    unittest.main()
