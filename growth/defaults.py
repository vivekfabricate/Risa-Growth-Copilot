"""Default (resettable) application state: the strategy plan from the deck, decision thresholds, starter tasks.

Everything here is a starting point the user can edit in the app. Reference curves and expected show rates are
computed from the original data at seed time, not typed in.
"""
from . import db, metrics

# One saved plan: channel spend (INR) for the next edition. Sums to 2,90,000 + 10,000 show-up reserve = 3,00,000.
ALLOCATION = {'C05': 38000, 'C04': 62000, 'C07': 28500, 'C06': 28000, 'C01': 57500, 'C02': 46500, 'C03': 29500}

PLAN = {
    'budget': 300000, 'reserve': 10000, 'allocation': ALLOCATION,
    'e_values': {'base': 0.5, 'central': 0.6, 'high': 0.7},
    'lo': 0.5, 'hi': 2.0, 'stretch_show_lift_pp': 5.0,
}

THRESHOLDS = {'scale_line': 110, 'stop_line': 150, 'reads_required': 2, 'read_gap_days': 7}

BETS = [
    {'rank': 1, 'name': 'Student referral engine', 'campaign_ids': ['C05'],
     'actions': {'scale': 'Raise the reward pool and open referral links to more clubs.',
                 'change': 'Tighten the ask: referral link in every confirmation message.',
                 'stop': 'Cap spend at the 2025 level and reassign the budget to College partnerships.'}},
    {'rank': 2, 'name': 'Club + community partnerships', 'campaign_ids': ['C04', 'C07'],
     'actions': {'scale': 'Add the next 5 clubs/communities; keep the brochure + talk format.',
                 'change': 'Send the brochure earlier and ask the club lead for a reminder post.',
                 'stop': 'Hold at the 2025 floor and move budget to the referral engine.'}},
    {'rank': 3, 'name': 'Show-up engine (reminders, QR pass)', 'campaign_ids': [],
     'actions': {'scale': 'Roll the reminder cadence out to every channel.',
                 'change': 'Test a second reminder time and a calendar link.',
                 'stop': 'Stop if the 20% holdout shows < +1pp lift or opt-outs exceed 15%.'}},
    {'rank': 4, 'name': 'Search and discovery', 'campaign_ids': ['C06'],
     'actions': {'scale': 'Fund more search landing pages and listing partners.',
                 'change': 'Fix the landing-page conversion before adding spend.',
                 'stop': 'Keep the evergreen pages; do not add paid spend.'}},
    {'rank': 5, 'name': 'Campus ambassadors, re-scoped', 'campaign_ids': ['C01'],
     'actions': {'scale': 'Add ambassadors only where the brochure share stays at or above 55%.',
                 'change': 'Move ambassador pay toward attendance-linked rewards.',
                 'stop': 'Cut to the 0.5x floor and reallocate.'}},
    {'rank': 6, 'name': 'Paid social: prove intent or cut', 'campaign_ids': ['C02'],
     'actions': {'scale': 'Keep only the ad sets whose registrants are showing up.',
                 'change': 'Run the intent test: lead form with a commitment step; watch opt-outs.',
                 'stop': 'Cut to the 0.5x floor and reallocate to the peer-led channels.'}},
    {'rank': 7, 'name': 'Creator partners: cap and retest', 'campaign_ids': ['C03'],
     'actions': {'scale': 'Hold: only add a creator whose audience is Delhi-NCR students.',
                 'change': 'Switch to a pay-per-registration deal.',
                 'stop': 'Cut to the 0.5x floor and reallocate.'}},
]

STARTER_TASKS = [
    ('Launch student-referral links with a reward pool', 'Referral link in every confirmation; track by first_campaign_id.', 'Student referral engine', 'C05', 'T-56', 'high'),
    ('Sign the next wave of college clubs and communities', 'Target the clubs that produced the 2025 brochure-led registrations.', 'Club + community partnerships', 'C04', 'T-56', 'high'),
    ('Build the reminder cadence (WhatsApp/SMS, QR pass, calendar link)', 'Needed before T-14. Keep a 20% holdout to measure lift.', 'Show-up engine (reminders, QR pass)', '', 'T-35', 'high'),
    ('Set up the 20% holdout for reminders', 'Randomise at registration; read lift at the event.', 'Show-up engine (reminders, QR pass)', '', 'T-28', 'medium'),
    ('Refresh search landing pages and listing partners', 'Baseline: 187 search registrations by T-21 in 2025.', 'Search and discovery', 'C06', 'T-49', 'medium'),
    ('Re-scope ambassador roles toward attendance-linked rewards', 'Brochure share of registrants is the early signal.', 'Campus ambassadors, re-scoped', 'C01', 'T-42', 'medium'),
    ('Run the paid-social intent test (commitment step in the lead form)', 'Scale if opt-outs <= 15%, stop if > 20%.', 'Paid social: prove intent or cut', 'C02', 'T-35', 'medium'),
    ('Weekly decision read (from T-28)', 'Open the Decision board; act after two consecutive reads.', '', '', 'T-28', 'high'),
    ('T-14 pace check against the base plan', 'Registrations should be at least 80% of the base plan (about 2,470).', '', '', 'T-14', 'high'),
]


def install(conn):
    """Install the default plan, settings and starter tasks (called by db.seed(scope='all'))."""
    ev = metrics.event(conn)
    eco = metrics.channel_economics(conn, ev['history_end'][:10])
    exp = {}
    for r in eco['channels']:
        if r['registered']:
            exp[r['campaign_id']] = round(r['attended'] / r['registered'], 4)
    pace, chan = metrics.reference_curves(conn)
    db.set_setting(conn, 'thresholds', THRESHOLDS)
    db.set_setting(conn, 'expected_show_rate', exp)
    db.set_setting(conn, 'pace_curve', pace)
    db.set_setting(conn, 'channel_reg_curve', chan)
    db.set_setting(conn, 'plan', PLAN)
    db.set_setting(conn, 'bets', BETS)
    db.set_setting(conn, 'walkins_count_as_identified', True)
    camps = {c['campaign_id']: c for c in metrics.channels(conn)}
    for cid, c in camps.items():
        conn.execute('INSERT OR REPLACE INTO campaign_plan(campaign_id, planned_budget_inr, status, owner_name, notes) VALUES (?,?,?,?,?)',
                     (cid, ALLOCATION.get(cid, 0), 'Planned', c['owner_name'] or '', ''))
    now = db.now()
    for title, desc, bet, cid, due, prio in STARTER_TASKS:
        conn.execute('INSERT INTO tasks(title, description, bet, campaign_id, owner, due_date, status, priority, source, created_at, updated_at) '
                     "VALUES (?,?,?,?,?,?,'todo',?,'starter',?,?)", (title, desc, bet, cid, '', due, prio, now, now))
    conn.commit()
