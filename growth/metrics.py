"""Every metric is computed here, by query, from the stored rows. Nothing is cached or hard-coded.

Conventions (from the dataset's Read me and the assignment):
- Counts of people are DISTINCT person_id. Impressions, clicks, reach, sessions and form starts are EVENT counts and are
  never summed into people or chained to person rows.
- Only external people count toward targets. Only 'admitted' + 'verified' check-ins count as attendance.
- Duplicates (import retries) are removed by the v_* views (one row per stable id).
- "As of" a date (no time) means the END of that day, IST. A date with a time ("2025-03-22 10:00:00") is used as given.
  No record after the as-of moment is read, so no later outcome leaks into an earlier snapshot.
- Registration status is a history: the latest version on or before the as-of moment wins.
- Spend is net of credit rows (negative amounts). The target version in force is the latest one effective by the as-of moment.
- Channel credit is FIRST TOUCH (people.first_campaign_id). In this dataset first-touch, registration and check-in
  campaigns agree for every person, so any attribution rule gives the same answer. Walk-ins have no campaign.
"""
import datetime as dt
import re

from . import db

FMT = '%Y-%m-%d %H:%M:%S'


# ---------------------------------------------------------------- dates
def end_of_day(s):
    s = str(s).strip()
    if len(s) <= 10:
        return s + ' 23:59:59'
    if len(s) == 16:
        return s + ':00'
    return s


def _asof(conn, v=None):
    """None -> end of data; 'T-21' -> 21 days before the event opens; a date -> end of that day; a datetime as given."""
    if v is None or str(v).strip() == '':
        return end_of_day(default_asof(conn))
    m = re.match(r'^[Tt]\s*-\s*(\d+)$', str(v).strip())
    if m:
        return t_minus(conn, int(m.group(1)))
    return end_of_day(v)


def parse(s):
    return dt.datetime.strptime(end_of_day(s)[:19], FMT)


def shift(s, days):
    return (parse(s) + dt.timedelta(days=days)).strftime(FMT)


def event(conn):
    return dict(conn.execute('SELECT * FROM event LIMIT 1').fetchone())


def default_asof(conn):
    return event(conn)['history_end'][:10]


def t_minus(conn, n):
    """The as-of moment 'T-n': n days before the event opens, same clock time as the opening (10:00)."""
    return shift(event(conn)['event_starts_at'], -n)


def days_to_event(conn, asof):
    ev = parse(event(conn)['event_starts_at'])
    return round((ev - parse(asof)).total_seconds() / 86400, 1)


def _one(conn, sql, params=()):
    r = conn.execute(sql, params).fetchone()
    return r[0] if r and r[0] is not None else 0


def _by(conn, sql, params):
    return {r[0]: r[1] for r in conn.execute(sql, params)}


def channels(conn):
    return [dict(r) for r in conn.execute(
        'SELECT campaign_id, campaign_name AS name, channel, target_audience, owner_name FROM campaigns ORDER BY campaign_id')]


def targets_in_force(conn, asof):
    a = end_of_day(asof)
    r = conn.execute('SELECT * FROM targets WHERE effective_at<=? ORDER BY effective_at DESC LIMIT 1', (a,)).fetchone()
    return dict(r) if r else None


_LATEST_STATUS = ("(SELECT h.status FROM v_reg_history h WHERE h.registration_id=r.registration_id AND h.effective_at<=:a "
                  "ORDER BY h.effective_at DESC, h.history_id DESC LIMIT 1)")


def _pct(x, y):
    return round(100.0 * x / y, 1) if y else None


# ---------------------------------------------------------------- headline KPIs: targets vs actuals
def kpis(conn, as_of=None):
    asof = _asof(conn, as_of)
    p = {'a': asof}
    ident_all = _one(conn, 'SELECT COUNT(*) FROM v_ext WHERE first_seen_at<=:a', p)
    ident_camp = _one(conn, "SELECT COUNT(*) FROM v_ext WHERE first_seen_at<=:a AND COALESCE(first_campaign_id,'')<>''", p)
    registered = _one(conn, 'SELECT COUNT(DISTINCT r.person_id) FROM v_registrations r JOIN v_ext e ON e.person_id=r.person_id '
                            'WHERE r.registered_at<=:a', p)
    confirmed = _one(conn, 'SELECT COUNT(DISTINCT r.person_id) FROM v_registrations r JOIN v_ext e ON e.person_id=r.person_id '
                           f'WHERE r.registered_at<=:a AND {_LATEST_STATUS}=\'confirmed\'', p)
    visitors = _one(conn, "SELECT COUNT(DISTINCT c.person_id) FROM v_checkins c JOIN v_ext e ON e.person_id=c.person_id "
                          "WHERE c.result='admitted' AND c.verification='verified' AND c.occurred_at<=:a", p)
    spend = _one(conn, 'SELECT SUM(marketing_spend_inr) FROM v_marketing WHERE activity_date<=:a', p)
    credits = _one(conn, 'SELECT SUM(marketing_spend_inr) FROM v_marketing WHERE activity_date<=:a AND marketing_spend_inr<0', p)
    tg = targets_in_force(conn, asof)
    walk_as_ident = db.get_setting(conn, 'walkins_count_as_identified', True)
    identified = ident_all if walk_as_ident else ident_camp
    out = {
        'as_of': asof, 'days_to_event': days_to_event(conn, asof), 'target_version': tg['target_version'] if tg else None,
        'target_effective_at': tg['effective_at'] if tg else None,
        'identified': identified, 'identified_from_campaigns': ident_camp, 'walkins_identified': ident_all - ident_camp,
        'registered': registered, 'confirmed': confirmed, 'verified_visitors': visitors,
        'spend_net': spend, 'credits_in_spend': credits, 'spend_if_credits_ignored': spend - credits,
        'goals': None, 'pct_of_goal': None,
    }
    if tg:
        g = {'identified': tg['identified_external_people_goal'], 'registered': tg['registration_goal'],
             'verified_visitors': tg['unique_external_visitors_goal'], 'spend_limit': tg['marketing_budget_inr']}
        out['goals'] = g
        out['pct_of_goal'] = {'identified': _pct(identified, g['identified']), 'registered': _pct(registered, g['registered']),
                              'verified_visitors': _pct(visitors, g['verified_visitors']),
                              'spend_limit': _pct(spend, g['spend_limit'])}
    att_reg = _one(conn, "SELECT COUNT(DISTINCT c.person_id) FROM v_checkins c JOIN v_ext e ON e.person_id=c.person_id "
                         "JOIN v_registrations r ON r.person_id=c.person_id AND r.registered_at<=:a "
                         "WHERE c.result='admitted' AND c.verification='verified' AND c.occurred_at<=:a", p)
    out['attended_registered'] = att_reg
    out['show_rate_registered'] = _pct(att_reg, registered) if registered and att_reg else None   # walk-ins never registered: excluded
    out['cost_per_visitor'] = round(spend / visitors, 1) if visitors else None
    return out


# ---------------------------------------------------------------- funnel
def funnel(conn, as_of=None, campaign_id=None):
    asof = _asof(conn, as_of)
    p = {'a': asof, 'c': campaign_id}
    cf = ' AND campaign_id=:c' if campaign_id else ''
    m = conn.execute('SELECT COALESCE(SUM(impressions),0) imp, COALESCE(SUM(clicks),0) clk, COALESCE(SUM(reported_reach),0) rch, '
                     'COALESCE(SUM(landing_page_sessions),0) ses, COALESCE(SUM(registration_starts),0) rst, '
                     'COALESCE(SUM(marketing_spend_inr),0) sp FROM v_marketing WHERE activity_date<=:a' + cf, p).fetchone()
    pc = ' AND e.first_campaign_id=:c' if campaign_id else " AND COALESCE(e.first_campaign_id,'')<>''"
    ident = _one(conn, f'SELECT COUNT(*) FROM v_ext e WHERE e.first_seen_at<=:a{pc}', p)
    reg = _one(conn, 'SELECT COUNT(DISTINCT r.person_id) FROM v_registrations r JOIN v_ext e ON e.person_id=r.person_id '
                     f'WHERE r.registered_at<=:a{pc}', p)
    conf = _one(conn, 'SELECT COUNT(DISTINCT r.person_id) FROM v_registrations r JOIN v_ext e ON e.person_id=r.person_id '
                      f'WHERE r.registered_at<=:a AND {_LATEST_STATUS}=\'confirmed\'{pc}', p)
    att = _one(conn, "SELECT COUNT(DISTINCT c.person_id) FROM v_checkins c JOIN v_ext e ON e.person_id=c.person_id "
                     f"WHERE c.result='admitted' AND c.verification='verified' AND c.occurred_at<=:a{pc}", p)
    walk = 0
    if not campaign_id:
        walk = _one(conn, "SELECT COUNT(DISTINCT c.person_id) FROM v_checkins c JOIN v_ext e ON e.person_id=c.person_id "
                          "WHERE c.result='admitted' AND c.verification='verified' AND c.occurred_at<=:a "
                          "AND COALESCE(e.first_campaign_id,'')=''", p)
    stages = [
        {'stage': 'Impressions', 'count': m['imp'], 'unit': 'events', 'note': 'anonymous events, not people'},
        {'stage': 'Clicks', 'count': m['clk'], 'unit': 'events', 'conv_from_prev': _pct(m['clk'], m['imp'])},
        {'stage': 'Landing-page sessions', 'count': m['ses'], 'unit': 'events', 'conv_from_prev': _pct(m['ses'], m['clk'])},
        {'stage': 'Registration starts', 'count': m['rst'], 'unit': 'events', 'conv_from_prev': _pct(m['rst'], m['ses'])},
        {'stage': 'Identified people (campaigns)', 'count': ident, 'unit': 'people'},
        {'stage': 'Registered', 'count': reg, 'unit': 'people', 'conv_from_prev': _pct(reg, ident)},
        {'stage': 'Confirmed (latest status)', 'count': conf, 'unit': 'people', 'conv_from_prev': _pct(conf, reg)},
        {'stage': 'Attended (verified)', 'count': att, 'unit': 'people', 'conv_from_prev': _pct(att, reg),
         'note': 'share of registered'},
    ]
    return {'as_of': asof, 'campaign_id': campaign_id, 'stages': stages, 'walkins_attended': walk,
            'verified_visitors': att + walk if not campaign_id else att, 'spend': m['sp'],
            'note': 'Impressions to registration starts count events; identified people onward count distinct people. '
                    'The two parts cannot be chained.'}


# ---------------------------------------------------------------- channel economics
def channel_economics(conn, as_of=None):
    asof = _asof(conn, as_of)
    p = {'a': asof}
    mk = {r['campaign_id']: dict(r) for r in conn.execute(
        'SELECT campaign_id, SUM(marketing_spend_inr) spend, SUM(impressions) impressions, SUM(clicks) clicks, '
        'SUM(landing_page_sessions) sessions, SUM(registration_starts) form_starts FROM v_marketing '
        'WHERE activity_date<=:a GROUP BY campaign_id', p)}
    ident = _by(conn, "SELECT e.first_campaign_id, COUNT(*) FROM v_ext e WHERE e.first_seen_at<=:a "
                      "AND COALESCE(e.first_campaign_id,'')<>'' GROUP BY 1", p)
    reg = _by(conn, 'SELECT e.first_campaign_id, COUNT(DISTINCT r.person_id) FROM v_registrations r JOIN v_ext e '
                    'ON e.person_id=r.person_id WHERE r.registered_at<=:a GROUP BY 1', p)
    conf = _by(conn, 'SELECT e.first_campaign_id, COUNT(DISTINCT r.person_id) FROM v_registrations r JOIN v_ext e '
                     f'ON e.person_id=r.person_id WHERE r.registered_at<=:a AND {_LATEST_STATUS}=\'confirmed\' GROUP BY 1', p)
    att = _by(conn, "SELECT e.first_campaign_id, COUNT(DISTINCT c.person_id) FROM v_checkins c JOIN v_ext e "
                    "ON e.person_id=c.person_id WHERE c.result='admitted' AND c.verification='verified' "
                    "AND c.occurred_at<=:a GROUP BY 1", p)
    sent = _by(conn, "SELECT e.first_campaign_id, COUNT(*) FROM v_interactions i JOIN v_ext e ON e.person_id=i.person_id "
                     "WHERE i.occurred_at<=:a AND i.event_type='nurture_email_sent' GROUP BY 1", p)
    opt = _by(conn, "SELECT e.first_campaign_id, COUNT(*) FROM v_interactions i JOIN v_ext e ON e.person_id=i.person_id "
                    "WHERE i.occurred_at<=:a AND i.event_type='opted_out' GROUP BY 1", p)
    bro = _by(conn, "SELECT e.first_campaign_id, COUNT(DISTINCT i.person_id) FROM v_interactions i JOIN v_ext e "
                    "ON e.person_id=i.person_id JOIN v_registrations r ON r.person_id=e.person_id AND r.registered_at<=:a "
                    "WHERE i.occurred_at<=:a AND i.event_type='brochure_download' GROUP BY 1", p)
    plan = {r['campaign_id']: dict(r) for r in conn.execute('SELECT * FROM campaign_plan')}
    rows = []
    tot_sp = sum((mk.get(c['campaign_id']) or {}).get('spend', 0) or 0 for c in channels(conn))
    for c in channels(conn):
        cid = c['campaign_id']
        m = mk.get(cid, {})
        sp = m.get('spend', 0) or 0
        i_, r_, k_, a_ = ident.get(cid, 0), reg.get(cid, 0), conf.get(cid, 0), att.get(cid, 0)
        rows.append({
            **c, 'spend': sp, 'spend_share_pct': _pct(sp, tot_sp), 'impressions': m.get('impressions', 0) or 0,
            'clicks': m.get('clicks', 0) or 0, 'sessions': m.get('sessions', 0) or 0, 'form_starts': m.get('form_starts', 0) or 0,
            'cost_per_click': round(sp / m['clicks'], 1) if m.get('clicks') else None,
            'cpm': round(1000.0 * sp / m['impressions'], 0) if m.get('impressions') else None,
            'identified': i_, 'registered': r_, 'confirmed': k_, 'attended': a_,
            'reg_rate_pct': _pct(r_, i_), 'show_rate_pct': _pct(a_, r_) if a_ or days_to_event(conn, asof) < 0 else None,
            'cost_per_registration': round(sp / r_, 1) if r_ else None,
            'cost_per_attendee': round(sp / a_, 1) if a_ else None,
            'optout_per_email_pct': _pct(opt.get(cid, 0), sent.get(cid, 0)) if sent.get(cid) else None,
            'brochure_share_pct': _pct(bro.get(cid, 0), r_) if r_ else None,
            'planned_budget': (plan.get(cid) or {}).get('planned_budget_inr'),
        })
    sp_all = sum(r['spend'] for r in rows); a_all = sum(r['attended'] for r in rows); r_all = sum(r['registered'] for r in rows)
    walk = att.get(None, 0)
    return {'as_of': asof, 'channels': rows,
            'totals': {'spend': sp_all, 'identified': sum(r['identified'] for r in rows), 'registered': r_all, 'attended_from_campaigns': a_all,
                       'walkins_attended': walk, 'cost_per_attributed_attendee': round(sp_all / a_all, 1) if a_all else None,
                       'show_rate_pct': _pct(a_all, r_all) if a_all else None},
            'note': 'Walk-ins have no campaign (unattributed, not free) and are excluded from cost per attendee by channel.'}


# ---------------------------------------------------------------- time series for charts
def timeseries(conn, as_of=None):
    asof = _asof(conn, as_of)
    ev = event(conn)
    start = parse(ev['history_start']).date()
    end = min(parse(asof).date(), parse(ev['history_end']).date())
    p = {'a': asof}
    sp = _by(conn, 'SELECT substr(activity_date,1,10), SUM(marketing_spend_inr) FROM v_marketing WHERE activity_date<=:a GROUP BY 1', p)
    idn = _by(conn, 'SELECT substr(first_seen_at,1,10), COUNT(*) FROM v_ext WHERE first_seen_at<=:a GROUP BY 1', p)
    reg = _by(conn, 'SELECT substr(m,1,10), COUNT(*) FROM (SELECT MIN(r.registered_at) m FROM v_registrations r JOIN v_ext e '
                    'ON e.person_id=r.person_id WHERE r.registered_at<=:a GROUP BY r.person_id) GROUP BY 1', p)
    days, cs, ci, cr = [], [], [], []
    s = i = r = 0
    d = start
    while d <= end:
        k = d.isoformat()
        s += sp.get(k, 0) or 0; i += idn.get(k, 0); r += reg.get(k, 0)
        days.append(k); cs.append(s); ci.append(i); cr.append(r)
        d += dt.timedelta(days=1)
    return {'as_of': asof, 'days': days, 'cum_spend': cs, 'cum_identified': ci, 'cum_registered': cr,
            'event_starts_at': ev['event_starts_at']}


# ---------------------------------------------------------------- event days
def arrivals(conn, as_of=None):
    asof = _asof(conn, as_of)
    p = {'a': asof}
    base = ("FROM v_checkins c JOIN v_ext e ON e.person_id=c.person_id WHERE c.result='admitted' "
            "AND c.verification='verified' AND c.occurred_at<=:a")
    per_day = _by(conn, f'SELECT substr(c.occurred_at,1,10), COUNT(DISTINCT c.person_id) {base} GROUP BY 1', p)
    first = conn.execute(f"SELECT substr(m,1,10) d, substr(m,12,2) h, COUNT(*) n FROM (SELECT c.person_id, c.occurred_at m {base} "
                         "GROUP BY c.person_id, substr(c.occurred_at,1,10) HAVING c.occurred_at=MIN(c.occurred_at)) GROUP BY 1,2", p).fetchall()
    scans = conn.execute(f'SELECT substr(c.occurred_at,1,10) d, substr(c.occurred_at,12,2) h, COUNT(DISTINCT c.person_id) n {base} GROUP BY 1,2', p).fetchall()
    days = sorted(per_day)
    both = 0
    if len(days) >= 2:
        both = _one(conn, f"SELECT COUNT(*) FROM (SELECT c.person_id {base} GROUP BY c.person_id HAVING COUNT(DISTINCT substr(c.occurred_at,1,10))>=2)", p)
    peak = max(scans, key=lambda r: r['n']) if scans else None
    return {'as_of': asof, 'unique_per_day': per_day, 'attended_both_days': both,
            'first_arrivals_by_hour': [{'day': r['d'], 'hour': int(r['h']), 'people': r['n']} for r in first],
            'distinct_people_scanned_by_hour': [{'day': r['d'], 'hour': int(r['h']), 'people': r['n']} for r in scans],
            'peak_scan_hour': {'day': peak['d'], 'hour': int(peak['h']), 'people': peak['n']} if peak else None,
            'note': 'Venue capacity is not in the data; peak-hour scans are a proxy for concurrent load only.'}


# ---------------------------------------------------------------- reference curves (seeded from the original data)
def reference_curves(conn):
    """Registrations (all channels, and per channel) at T-N for N in a fixed ladder, as shares of the final total."""
    ev = event(conn)
    ladder = [90, 84, 77, 70, 63, 56, 49, 42, 35, 28, 21, 14, 7, 3, 1, 0]
    final = kpis(conn, ev['history_end'][:10])['registered']
    per = {}
    chan = {}
    for n in ladder:
        a = shift(ev['event_starts_at'], -n)
        reg = _one(conn, 'SELECT COUNT(DISTINCT r.person_id) FROM v_registrations r JOIN v_ext e ON e.person_id=r.person_id '
                         'WHERE r.registered_at<=?', (a,))
        per[str(n)] = round(reg / final, 4) if final else 0
        by = _by(conn, 'SELECT e.first_campaign_id, COUNT(DISTINCT r.person_id) FROM v_registrations r JOIN v_ext e '
                       'ON e.person_id=r.person_id WHERE r.registered_at<=? GROUP BY 1', (a,))
        for cid, v in by.items():
            if cid:
                chan.setdefault(cid, {})[str(n)] = v
    return per, chan


def _interp(curve, t):
    pts = sorted(((float(k), v) for k, v in curve.items()), reverse=True)  # T descending
    if t >= pts[0][0]:
        return pts[0][1]
    if t <= pts[-1][0]:
        return pts[-1][1]
    for (t1, v1), (t2, v2) in zip(pts, pts[1:]):
        if t2 <= t <= t1:
            w = (t1 - t) / (t1 - t2) if t1 != t2 else 0
            return v1 + w * (v2 - v1)
    return pts[-1][1]


# ---------------------------------------------------------------- pace vs plan
def pacing(conn, as_of=None):
    from . import model
    asof = _asof(conn, as_of)
    curve = db.get_setting(conn, 'pace_curve', {})
    plan = model.plan_outcomes(conn)
    plan_reg = plan['base']['registered']
    t = days_to_event(conn, asof)
    reg = kpis(conn, asof)['registered']
    rows = []
    for n in (28, 21, 14, 7, 3):
        a = shift(event(conn)['event_starts_at'], -n)
        r_n = kpis(conn, a)['registered'] if parse(a) <= parse(asof) else None
        need = round(plan_reg * curve.get(str(n), 0))
        rows.append({'t_minus_days': n, 'as_of': a, 'registered': r_n, 'needed_for_base_plan': need,
                     'pace_pct': _pct(r_n, need) if r_n is not None else None})
    expected_now = plan_reg * _interp(curve, max(t, 0)) if curve else None
    pace = _pct(reg, expected_now) if expected_now else None
    status = None
    if pace is not None and t > 0:
        status = 'on pace' if pace >= 100 else ('watch' if pace >= 90 else 'behind: pull the reserve forward')
    return {'as_of': asof, 'days_to_event': t, 'registered_now': reg, 'base_plan_registrations': round(plan_reg),
            'expected_now_if_on_2025_curve': round(expected_now) if expected_now else None, 'pace_pct': pace,
            'status': status if t > 0 else 'event started or finished', 'checkpoints': rows,
            'rule': 'At T-14 registrations should be at least 80% of the base plan (2025 was at 80.1% of its final); '
                    'below 90% of that, pull the reserve forward.'}


# ---------------------------------------------------------------- decision board
def _classify(cpe, th):
    if cpe is None:
        return 'no data'
    return 'scale' if cpe <= th['scale_line'] else ('change' if cpe <= th['stop_line'] else 'stop')


def _read(conn, asof, exp):
    """One weekly read per channel: spend to date / registrations to date / expected show rate."""
    p = {'a': asof}
    sp = _by(conn, 'SELECT campaign_id, SUM(marketing_spend_inr) FROM v_marketing WHERE activity_date<=:a GROUP BY 1', p)
    rg = _by(conn, 'SELECT e.first_campaign_id, COUNT(DISTINCT r.person_id) FROM v_registrations r JOIN v_ext e '
                   'ON e.person_id=r.person_id WHERE r.registered_at<=:a GROUP BY 1', p)
    out = {}
    for c in channels(conn):
        cid = c['campaign_id']
        s, r = sp.get(cid, 0) or 0, rg.get(cid, 0)
        cpr = s / r if r else None
        sh = exp.get(cid)
        out[cid] = {'spend': s, 'registered': r, 'cost_per_registration': round(cpr, 1) if cpr else None,
                    'cost_per_expected_attendee': round(cpr / sh, 1) if cpr and sh else None}
    return out


def decision_board(conn, as_of=None):
    """The one rule: cost per expected attendee = cost per registration / expected show rate.
    scale <= scale_line, change <= stop_line, stop above; acted on after `reads_required` weekly reads."""
    asof = _asof(conn, as_of)
    th = db.get_setting(conn, 'thresholds', {'scale_line': 110, 'stop_line': 150, 'reads_required': 2, 'read_gap_days': 7})
    exp = db.get_setting(conn, 'expected_show_rate', {})
    prev_asof = shift(asof, -th['read_gap_days'])
    now_r, prev_r = _read(conn, asof, exp), _read(conn, prev_asof, exp)
    econ = {r['campaign_id']: r for r in channel_economics(conn, asof)['channels']}
    bets = db.get_setting(conn, 'bets', [])
    by_c = {}
    for b in bets:
        for cid in b['campaign_ids']:
            by_c.setdefault(cid, []).append(b)
    open_tasks = {}
    for r in conn.execute("SELECT campaign_id, COUNT(*) n FROM tasks WHERE status<>'done' GROUP BY 1"):
        open_tasks[r['campaign_id']] = r['n']
    started = days_to_event(conn, asof) < 0
    rows = []
    for c in channels(conn):
        cid = c['campaign_id']
        a, b = now_r[cid], prev_r[cid]
        st_now, st_prev = _classify(a['cost_per_expected_attendee'], th), _classify(b['cost_per_expected_attendee'], th)
        confirmed = st_now == st_prev and st_now != 'no data'
        if st_now == 'stop' and not confirmed:
            label = 'change'      # one read above the stop line is a warning, not a stop
        else:
            label = st_now
        bet = (by_c.get(cid) or [{}])[0]
        e = econ[cid]
        signals = _signals(conn, cid, asof, e, th)
        rows.append({
            'campaign_id': cid, 'channel': c['name'], 'bet': bet.get('name'), 'bet_rank': bet.get('rank'),
            'spend': a['spend'], 'registered': a['registered'], 'cost_per_registration': a['cost_per_registration'],
            'expected_show_rate_pct': round(100 * exp.get(cid, 0), 1) if exp.get(cid) else None,
            'cost_per_expected_attendee': a['cost_per_expected_attendee'],
            'previous_read': b['cost_per_expected_attendee'], 'status': label, 'raw_read_status': st_now,
            'confirmed_by_reads': confirmed, 'observed_show_rate_pct': e['show_rate_pct'] if started else None,
            'cost_per_attendee_actual': e['cost_per_attendee'] if started else None,
            'action': _action(label, confirmed, bet), 'signals': signals, 'open_tasks': open_tasks.get(cid, 0),
            'planned_budget': e['planned_budget'],
        })
    rows.sort(key=lambda r: (r['bet_rank'] or 99))
    return {'as_of': asof, 'previous_read_as_of': prev_asof, 'thresholds': th, 'rows': rows,
            'rule': f"cost per expected attendee = cost per registration / expected show rate. Scale <= {th['scale_line']}, "
                    f"change <= {th['stop_line']}, stop above; a stop needs {th['reads_required']} weekly reads in a row, "
                    f"one read above the line is shown as 'change'."}


def _action(label, confirmed, bet):
    acts = (bet or {}).get('actions', {})
    key = {'scale': 'scale', 'change': 'change', 'stop': 'stop'}.get(label)
    txt = acts.get(key) if key else None
    if label == 'change' and not confirmed:
        return (txt or 'Review') + ' (first read; confirm next week before acting)'
    return txt or ''


def _signals(conn, cid, asof, e, th):
    """Idea-specific early signals from the deck's slide 3 (computed live)."""
    out = []
    bro = e.get('brochure_share_pct')
    if cid in ('C04', 'C07') and bro is not None:
        st = 'scale' if bro >= 70 else ('change' if bro >= 55 else 'stop')
        out.append({'signal': 'Brochure-download share of registrants', 'value': f'{bro}%', 'rule': 'scale >= 70, stop < 55', 'status': st})
    if cid == 'C01' and bro is not None:
        out.append({'signal': 'Brochure-download share of registrants', 'value': f'{bro}%', 'rule': 'scale >= 55',
                    'status': 'scale' if bro >= 55 else 'change'})
    oo = e.get('optout_per_email_pct')
    if cid in ('C02', 'C03') and oo is not None:
        out.append({'signal': 'Opt-outs per nurture email', 'value': f'{oo}%', 'rule': 'scale <= 15, stop > 20',
                    'status': 'scale' if oo <= 15 else ('change' if oo <= 20 else 'stop')})
    if cid == 'C06':
        curve = db.get_setting(conn, 'channel_reg_curve', {}).get('C06', {})
        if curve:
            t = max(days_to_event(conn, asof), 0)
            base = _interp({k: float(v) for k, v in curve.items()}, t)
            now = e['registered']
            if base:
                ratio = now / base
                out.append({'signal': 'Search registrations vs 2025 at the same point', 'value': f'{now} vs {round(base)} ({ratio:.2f}x)',
                            'rule': 'scale >= 1.5x, stop < 1.1x',
                            'status': 'scale' if ratio >= 1.5 else ('change' if ratio >= 1.1 else 'stop')})
    return out


# ---------------------------------------------------------------- diagnosis of one channel
def diagnose_channel(conn, campaign_id, as_of=None):
    asof = _asof(conn, as_of)
    eco = channel_economics(conn, asof)
    row = next((r for r in eco['channels'] if r['campaign_id'] == campaign_id), None)
    if not row:
        return {'error': f'unknown campaign_id {campaign_id}'}
    tot = eco['totals']
    board = next((r for r in decision_board(conn, asof)['rows'] if r['campaign_id'] == campaign_id), {})
    p = {'a': asof, 'c': campaign_id}
    lag = [r[0] for r in conn.execute(
        'SELECT (julianday(MIN(r.registered_at)) - julianday(e.first_seen_at)) FROM v_registrations r JOIN v_ext e '
        'ON e.person_id=r.person_id WHERE e.first_campaign_id=:c AND r.registered_at<=:a GROUP BY r.person_id', p) if r[0] is not None]
    lag.sort()
    med = lag[len(lag) // 2] if lag else None
    # show rate by engagement among registrants of this channel
    flags = {}
    for ev_ in ('brochure_download', 'event_question_submitted', 'nurture_email_opened', 'opted_out'):
        q = conn.execute(
            "SELECT SUM(CASE WHEN f.person_id IS NOT NULL THEN 1 ELSE 0 END) yes_n, "
            "SUM(CASE WHEN f.person_id IS NOT NULL AND a.person_id IS NOT NULL THEN 1 ELSE 0 END) yes_att, "
            "SUM(CASE WHEN f.person_id IS NULL THEN 1 ELSE 0 END) no_n, "
            "SUM(CASE WHEN f.person_id IS NULL AND a.person_id IS NOT NULL THEN 1 ELSE 0 END) no_att "
            "FROM (SELECT DISTINCT r.person_id FROM v_registrations r JOIN v_ext e ON e.person_id=r.person_id "
            "WHERE e.first_campaign_id=:c AND r.registered_at<=:a) reg "
            "LEFT JOIN (SELECT DISTINCT person_id FROM v_interactions WHERE event_type=:ev AND occurred_at<=:a) f ON f.person_id=reg.person_id "
            "LEFT JOIN (SELECT DISTINCT person_id FROM v_checkins WHERE result='admitted' AND verification='verified' AND occurred_at<=:a) a "
            "ON a.person_id=reg.person_id", {**p, 'ev': ev_}).fetchone()
        if q['yes_n'] and q['no_n']:
            flags[ev_] = {'with': q['yes_n'], 'show_rate_with_pct': _pct(q['yes_att'], q['yes_n']),
                          'without': q['no_n'], 'show_rate_without_pct': _pct(q['no_att'], q['no_n'])}
    return {'as_of': asof, 'channel': row['name'], 'economics': row,
            'portfolio': {'cost_per_attributed_attendee': tot['cost_per_attributed_attendee'], 'show_rate_pct': tot['show_rate_pct']},
            'decision': {k: board.get(k) for k in ('status', 'cost_per_expected_attendee', 'previous_read', 'confirmed_by_reads', 'action')},
            'median_days_first_touch_to_registration': round(med, 1) if med is not None else None,
            'show_rate_by_engagement': flags,
            'caution': 'Engagement flags are correlations among registrants, not causes; the data has no control groups '
                       'and no field for why someone did not attend.'}


# ---------------------------------------------------------------- compare two as-of moments
def compare(conn, as_of_a, as_of_b):
    a, b = kpis(conn, as_of_a), kpis(conn, as_of_b)
    keys = ['identified', 'registered', 'confirmed', 'verified_visitors', 'spend_net']
    return {'a': {'as_of': a['as_of'], **{k: a[k] for k in keys}}, 'b': {'as_of': b['as_of'], **{k: b[k] for k in keys}},
            'change_b_minus_a': {k: b[k] - a[k] for k in keys}}
