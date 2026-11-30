"""Scenario model for the next edition (stdlib only).

Each channel i is scaled from its 2025 results: outcome_i(s) = outcome_i(2025) * (s / spend_i(2025)) ** e
with 0 < e < 1 (diminishing returns). Spend per channel is bounded to [lo, hi] x its 2025 spend. Walk-ins are held flat.
The optimiser is a greedy marginal allocation (the objective is concave for 0 < e < 1, so greedy on marginal attendees
per rupee reaches the same answer as a numerical solver). The saved plan allocation is what the dashboard and the chatbot
quote; `optimise` re-derives an allocation from whatever the data currently says.

All base figures are queried from the database (full-history as-of), so editing the data changes the model.
"""
from . import db, metrics

STEP = 100.0


def base_rows(conn):
    """2025-style per-channel base: spend, identified, registered, attended (from the data, at the end of history)."""
    asof = metrics.default_asof(conn)
    eco = metrics.channel_economics(conn, asof)
    rows = {r['campaign_id']: r for r in eco['channels']}
    return rows, eco['totals']['walkins_attended']


def _cfg(conn):
    return db.get_setting(conn, 'plan', {})


def evaluate(conn, alloc, e, show_lift=0.0, show_cap=0.95, reserve=0.0):
    rows, walk = base_rows(conn)
    tot = {'spend': 0.0, 'identified': 0.0, 'registered': 0.0, 'attended': 0.0}
    per = []
    for cid, r in rows.items():
        s = float(alloc.get(cid, 0) or 0)
        S = float(r['spend'] or 0)
        k = (s / S) ** e if S > 0 and s > 0 else 0.0
        ident, reg = r['identified'] * k, r['registered'] * k
        base_show = (r['attended'] / r['registered']) if r['registered'] else 0.0
        show = min(base_show + show_lift, show_cap) if reg else 0.0
        att = reg * show
        per.append({'campaign_id': cid, 'channel': r['name'], 'spend_2025': S, 'spend_plan': s, 'x_of_2025': round(s / S, 2) if S else None,
                    'identified': round(ident), 'registered': round(reg), 'attended': round(att),
                    'show_rate_pct': round(100 * show, 1),
                    'cost_per_attendee': round(s / att, 0) if att else None})
        tot['spend'] += s; tot['identified'] += ident; tot['registered'] += reg; tot['attended'] += att
    out = {k: round(v) for k, v in tot.items()}
    out['walkins'] = walk
    out['visitors'] = round(tot['attended'] + walk)
    out['show_rate_pct'] = round(100 * tot['attended'] / tot['registered'], 1) if tot['registered'] else None
    out['reserve'] = round(reserve)
    # cost per visitor includes the show-up reserve (the whole plan budget), to compare with 2025's total spend
    out['cost_per_visitor'] = round((tot['spend'] + reserve) / (tot['attended'] + walk)) if (tot['attended'] + walk) else None
    return {'e': e, 'show_lift_pp': round(100 * show_lift, 1), 'totals': out, 'channels': per}


def optimise(conn, channel_budget, e, lo=None, hi=None):
    rows, _ = base_rows(conn)
    cfg = _cfg(conn)
    lo = cfg.get('lo', 0.5) if lo is None else lo
    hi = cfg.get('hi', 2.0) if hi is None else hi
    S = {c: float(r['spend'] or 0) for c, r in rows.items()}
    A = {c: float(r['attended'] or 0) for c, r in rows.items()}
    alloc = {c: lo * S[c] for c in S}
    left = channel_budget - sum(alloc.values())
    if left < 0:
        raise ValueError('channel budget is below the floor (lo x 2025 spend)')
    live = [c for c in S if S[c] > 0 and A[c] > 0]
    while left >= STEP - 1e-9 and live:
        best, gain = None, 0.0
        for c in live:
            if alloc[c] + STEP > hi * S[c] + 1e-9:
                continue
            g = A[c] * (((alloc[c] + STEP) / S[c]) ** e - (alloc[c] / S[c]) ** e)
            if g > gain:
                best, gain = c, g
        if best is None:
            break
        alloc[best] += STEP
        left -= STEP
    return {c: round(v) for c, v in alloc.items()}


def plan_outcomes(conn, alloc=None, e_values=None, lift_pp=None):
    cfg = _cfg(conn)
    alloc = alloc or cfg.get('allocation', {})
    ev = e_values or cfg.get('e_values', {'base': 0.5, 'central': 0.6, 'high': 0.7})
    lift = cfg.get('stretch_show_lift_pp', 5.0) if lift_pp is None else lift_pp
    out = {}
    for name, e in ev.items():
        out[name] = evaluate(conn, alloc, e, reserve=cfg.get('reserve', 0))['totals']
    st = evaluate(conn, alloc, ev['high'], show_lift=lift / 100.0, reserve=cfg.get('reserve', 0))
    out['stretch'] = st['totals']
    base_total = out['base']
    rows, walk = base_rows(conn)
    sp25 = sum(float(r['spend'] or 0) for r in rows.values())
    att25 = sum(r['attended'] for r in rows.values()) + walk
    out['spend_2025'] = round(sp25)
    out['visitors_2025'] = round(att25)
    out['cost_per_visitor_2025'] = round(sp25 / att25) if att25 else None
    out['allocation'] = alloc
    out['reserve'] = cfg.get('reserve', 0)
    out['total_budget'] = cfg.get('budget', 300000)
    out['assumptions'] = {
        'diminishing_returns_exponent_e': ev, 'spend_bounds_x_of_2025': [cfg.get('lo', 0.5), cfg.get('hi', 2.0)],
        'walkins_held_at': walk, 'stretch': f"e={ev['high']} plus a {lift:g}pp show-rate lift per channel (capped at 95%)",
        'reserve': 'kept for the show-up engine (reminders, QR pass, calendar links)', 'target_visitors_2026_goal': base_total['visitors'],
    }
    return out


def compare_allocations(conn, alloc_a, alloc_b, e=0.6):
    a, b = evaluate(conn, alloc_a, e), evaluate(conn, alloc_b, e)
    return {'a': a['totals'], 'b': b['totals'], 'difference_visitors': b['totals']['visitors'] - a['totals']['visitors']}


def sensitivity(conn, channel_budget=None):
    cfg = _cfg(conn)
    cb = channel_budget or (cfg.get('budget', 300000) - cfg.get('reserve', 0))
    ev = cfg.get('e_values', {'base': 0.5, 'central': 0.6, 'high': 0.7})
    grid = []
    for hi in (1.5, 2.0):
        row = {'cap_x_of_2025': hi}
        for name, e in ev.items():
            al = optimise(conn, cb, e, hi=hi)
            row[name] = evaluate(conn, al, e)['totals']['visitors']
        grid.append(row)
    return {'channel_budget': cb, 'visitors_by_cap_and_e': grid}
