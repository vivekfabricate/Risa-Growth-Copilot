"""Metrics must reproduce the figures worked out independently from the raw workbook, and must react to data changes."""
import unittest

from tests.helpers import fresh
from growth import dataedit, db, metrics, model


class Baseline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = fresh()

    def test_headline_numbers(self):
        k = metrics.kpis(self.c)
        self.assertEqual(k['verified_visitors'], 2050)
        self.assertEqual(k['registered'], 2800)
        self.assertEqual(k['identified'], 3625)          # 3,500 from campaigns + 125 walk-ins
        self.assertEqual(k['identified_from_campaigns'], 3500)
        self.assertEqual(k['spend_net'], 274000)
        self.assertEqual((k['attended_registered'], k['show_rate_registered']), (1925, 68.8))
        self.assertEqual(k['target_version'], 'Attendee revised plan')
        self.assertEqual(k['goals'], {'identified': 3600, 'registered': 3200, 'verified_visitors': 2200, 'spend_limit': 300000})

    def test_spend_is_net_of_credits(self):
        k = metrics.kpis(self.c)
        self.assertLess(k['credits_in_spend'], 0)
        self.assertEqual(k['spend_if_credits_ignored'], k['spend_net'] - k['credits_in_spend'])
        self.assertGreater(k['spend_if_credits_ignored'], k['spend_net'])

    def test_duplicates_are_flagged_not_deleted(self):
        n = self.c.execute('SELECT COUNT(*) FROM checkins').fetchone()[0]
        dups = self.c.execute('SELECT COUNT(*) FROM checkins WHERE dup=1').fetchone()[0]
        self.assertGreater(dups, 0)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM v_checkins').fetchone()[0], n - dups)

    def test_channel_table(self):
        eco = {r['campaign_id']: r for r in metrics.channel_economics(self.c)['channels']}
        expect = {'C05': (19000, 410, 350, 275, 69), 'C06': (14000, 290, 250, 195, 72), 'C04': (31000, 500, 450, 385, 81),
                  'C07': (16000, 250, 200, 165, 97), 'C01': (42000, 600, 520, 390, 108), 'C02': (93000, 960, 680, 340, 274),
                  'C03': (59000, 490, 350, 175, 337)}
        for cid, (sp, idn, reg, att, cpa) in expect.items():
            r = eco[cid]
            self.assertEqual((r['spend'], r['identified'], r['registered'], r['attended']), (sp, idn, reg, att), cid)
            self.assertEqual(int(r['cost_per_attendee'] + 0.5), cpa, cid)
        t = metrics.channel_economics(self.c)['totals']
        self.assertEqual((t['attended_from_campaigns'], t['walkins_attended']), (1925, 125))

    def test_funnel_keeps_events_and_people_apart(self):
        f = metrics.funnel(self.c)
        units = {s['stage']: s['unit'] for s in f['stages']}
        self.assertEqual(units['Impressions'], 'events')
        self.assertEqual(units['Registered'], 'people')
        self.assertEqual(f['verified_visitors'], 2050)

    def test_as_of_snapshot_uses_target_in_force_and_no_later_rows(self):
        before = metrics.kpis(self.c, '2025-03-14')
        after = metrics.kpis(self.c, '2025-03-15')           # revision effective 15 Mar 09:00; as-of = end of day
        self.assertEqual(before['goals']['verified_visitors'], 1800)
        self.assertEqual(after['goals']['verified_visitors'], 2200)
        self.assertEqual(before['verified_visitors'], 0)       # no check-in exists before the event
        self.assertLess(before['registered'], metrics.kpis(self.c)['registered'])

    def test_t_minus_replay_matches_deck(self):
        b = {r['campaign_id']: r for r in metrics.decision_board(self.c, 'T-21')['rows']}
        for cid, v in {'C06': 77, 'C05': 100, 'C07': 109, 'C04': 116, 'C01': 120, 'C02': 263, 'C03': 452}.items():
            self.assertEqual(round(b[cid]['cost_per_expected_attendee']), v, cid)
        self.assertEqual(b['C02']['status'], 'stop')
        self.assertEqual(b['C05']['status'], 'scale')

    def test_arrivals(self):
        a = metrics.arrivals(self.c)
        self.assertEqual(sum(a['unique_per_day'].values()) - a['attended_both_days'], 2050)   # distinct people across both days
        self.assertEqual(a['peak_scan_hour']['hour'], 18)


class Scenario(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = fresh()

    def test_plan_outcomes(self):
        po = model.plan_outcomes(self.c)
        self.assertEqual([po[k]['visitors'] for k in ('base', 'central', 'high', 'stretch')], [2375, 2465, 2564, 2728])
        self.assertEqual(po['base']['spend'] + po['reserve'], 300000)
        self.assertEqual(po['cost_per_visitor_2025'], 134)
        self.assertEqual([po[k]['cost_per_visitor'] for k in ('base', 'central', 'high', 'stretch')], [126, 122, 117, 110])   # reserve included

    def test_optimiser_reproduces_saved_allocation(self):
        al = model.optimise(self.c, 290000, 0.6)
        saved = db.get_setting(self.c, 'plan')['allocation']
        self.assertEqual(sum(al.values()), 290000)
        self.assertLessEqual(max(abs(al[k] - saved[k]) for k in saved), 100)

    def test_sensitivity(self):
        g = {r['cap_x_of_2025']: r for r in model.sensitivity(self.c)['visitors_by_cap_and_e']}
        self.assertEqual((g[1.5]['base'], g[1.5]['central'], g[1.5]['high']), (2286, 2344, 2405))
        self.assertEqual((g[2.0]['base'], g[2.0]['central'], g[2.0]['high']), (2375, 2465, 2564))


class ChangedData(unittest.TestCase):
    """Changing a row must change the dashboard; reset must restore it."""

    def setUp(self):
        self.c = fresh()

    def test_new_verified_checkin_adds_a_visitor_and_duplicate_does_not(self):
        pid = self.c.execute("SELECT person_id FROM v_ext e WHERE person_id NOT IN "
                             "(SELECT person_id FROM v_checkins WHERE result='admitted' AND verification='verified') LIMIT 1").fetchone()[0]
        vals = {'person_id': pid, 'occurred_at': '2025-04-12 11:00:00', 'result': 'admitted', 'verification': 'verified', 'source': 'manual', 'event_id': 'U-TEST-1'}
        dataedit.insert(self.c, 'checkins', vals)
        self.assertEqual(metrics.kpis(self.c)['verified_visitors'], 2051)
        dataedit.insert(self.c, 'checkins', vals)               # same event_id again: an import-retry duplicate
        self.assertEqual(metrics.kpis(self.c)['verified_visitors'], 2051)
        pend = dict(vals, event_id='U-TEST-2', verification='unverified', result='pending', person_id=self.c.execute(
            "SELECT person_id FROM v_ext e WHERE person_id NOT IN (SELECT person_id FROM v_checkins) LIMIT 1").fetchone()[0])
        dataedit.insert(self.c, 'checkins', pend)               # pending/unverified never counts
        self.assertEqual(metrics.kpis(self.c)['verified_visitors'], 2051)

    def test_spend_edit_flows_to_cost_per_attendee(self):
        before = {r['campaign_id']: r for r in metrics.channel_economics(self.c)['channels']}['C05']
        rid, amt = self.c.execute("SELECT rid, marketing_spend_inr FROM v_marketing WHERE campaign_id='C05' AND marketing_spend_inr>0 LIMIT 1").fetchone()
        dataedit.update(self.c, 'daily_marketing', rid, {'marketing_spend_inr': amt + 1000})
        after = {r['campaign_id']: r for r in metrics.channel_economics(self.c)['channels']}['C05']
        self.assertEqual(after['spend'], before['spend'] + 1000)
        self.assertGreater(after['cost_per_attendee'], before['cost_per_attendee'])
        self.assertEqual(metrics.kpis(self.c)['spend_net'], 275000)

    def test_registration_status_history_uses_latest_version(self):
        rid = self.c.execute("SELECT registration_id, person_id FROM v_registrations r WHERE (SELECT status FROM v_reg_history h WHERE "
                             "h.registration_id=r.registration_id ORDER BY effective_at DESC LIMIT 1)='confirmed' LIMIT 1").fetchone()
        n0 = metrics.kpis(self.c)['confirmed']
        dataedit.insert(self.c, 'reg_history', {'registration_id': rid[0], 'person_id': rid[1], 'status': 'cancelled', 'effective_at': '2025-04-19 10:00:00'})
        self.assertEqual(metrics.kpis(self.c)['confirmed'], n0 - 1)
        self.assertEqual(metrics.kpis(self.c, '2025-04-18')['confirmed'], n0)   # earlier snapshot unaffected

    def test_reset_restores_original(self):
        dataedit.insert(self.c, 'daily_marketing', {'campaign_id': 'C01', 'activity_date': '2025-04-01', 'marketing_spend_inr': 5000})
        self.assertEqual(metrics.kpis(self.c)['spend_net'], 279000)
        db.seed(self.c, 'data')
        self.assertEqual(metrics.kpis(self.c)['spend_net'], 274000)
        self.assertEqual(metrics.kpis(self.c)['verified_visitors'], 2050)

    def test_reset_data_keeps_tasks_and_reset_all_restores_defaults(self):
        from growth import tasks
        tasks.create(self.c, {'title': 'my own task'})
        n = len(tasks.list_tasks(self.c))
        db.seed(self.c, 'data')
        self.assertEqual(len(tasks.list_tasks(self.c)), n)
        db.seed(self.c, 'all')
        self.assertEqual(len(tasks.list_tasks(self.c)), 9)

    def test_dashboard_target_version_edit(self):
        dataedit.insert(self.c, 'targets', {'effective_at': '2025-04-01 09:00:00', 'identified_external_people_goal': 4000, 'registration_goal': 3300,
                                            'unique_external_visitors_goal': 2400, 'marketing_budget_inr': 310000, 'target_version': 'Test revision'})
        self.assertEqual(metrics.kpis(self.c)['goals']['verified_visitors'], 2400)
        self.assertEqual(metrics.kpis(self.c, '2025-03-30')['goals']['verified_visitors'], 2200)


if __name__ == '__main__':
    unittest.main()
