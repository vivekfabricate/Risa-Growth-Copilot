"""SQLite storage: schema, CSV seeding, reset, audit log, settings.

Design rules
- The ORIGINAL dataset is loaded as-is (duplicates and all) from data/seed/*.csv. Nothing is cleaned on import.
- Cleaning is a flag, not a delete: rows whose stable id already appeared earlier get dup=1, and the v_* VIEWS read dup=0
  (one row per stable id, earliest copy kept). Every metric is computed by query, so a changed row changes every number.
- User edits are plain INSERT/UPDATE rows (ids start with 'U-'), logged in `audit`. Reset re-seeds from the CSVs.
"""
import csv
import json
import os
import sqlite3
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEED_DIR = os.path.join(ROOT, 'data', 'seed')
DB_PATH = os.environ.get('GROWTH_DB', os.path.join(ROOT, 'data', 'growth.db'))

# table -> (csv file, [(column, type)])
T, I = 'TEXT', 'INTEGER'
TABLES = {
    'event': [('event_name', T), ('history_start', T), ('history_end', T), ('event_starts_at', T), ('event_ends_at', T),
              ('timezone', T), ('currency', T), ('fictional', T)],
    'targets': [('effective_at', T), ('identified_external_people_goal', I), ('registration_goal', I),
                ('unique_external_visitors_goal', I), ('marketing_budget_inr', I), ('target_version', T)],
    'campaigns': [('campaign_name', T), ('channel', T), ('target_audience', T), ('objective', T), ('owner_name', T),
                  ('created_at', T), ('planned_start_at', T), ('planned_end_at', T), ('campaign_id', T), ('owner_id', T)],
    'daily_marketing': [('campaign_name', T), ('owner_name', T), ('activity_date', T), ('impressions', I), ('clicks', I),
                        ('reported_reach', I), ('landing_page_sessions', I), ('registration_starts', I),
                        ('marketing_spend_inr', I), ('platform', T), ('activity_id', T), ('campaign_id', T), ('owner_id', T)],
    'people': [('person_name', T), ('person_type', T), ('first_seen_at', T), ('first_touch_source', T),
               ('first_campaign_name', T), ('owner_name', T), ('person_id', T), ('first_campaign_id', T), ('owner_id', T)],
    'interactions': [('person_name', T), ('campaign_name', T), ('owner_name', T), ('occurred_at', T), ('event_type', T),
                     ('detail', T), ('interaction_id', T), ('person_id', T), ('campaign_id', T), ('owner_id', T)],
    'registrations': [('person_name', T), ('campaign_name', T), ('owner_name', T), ('registered_at', T),
                      ('registration_id', T), ('person_id', T), ('campaign_id', T), ('owner_id', T)],
    'reg_history': [('person_name', T), ('campaign_name', T), ('owner_name', T), ('effective_at', T), ('status', T),
                    ('history_id', T), ('registration_id', T), ('person_id', T), ('campaign_id', T), ('owner_id', T)],
    'checkins': [('person_name', T), ('campaign_name', T), ('owner_name', T), ('occurred_at', T), ('result', T),
                 ('verification', T), ('source', T), ('event_id', T), ('person_id', T), ('registration_id', T),
                 ('campaign_id', T), ('owner_id', T)],
}

INDEXES = [
    'CREATE INDEX IF NOT EXISTS ix_dm_c ON daily_marketing(campaign_id, activity_date)',
    'CREATE INDEX IF NOT EXISTS ix_dm_id ON daily_marketing(activity_id)',
    'CREATE INDEX IF NOT EXISTS ix_p_id ON people(person_id)',
    'CREATE INDEX IF NOT EXISTS ix_p_c ON people(first_campaign_id)',
    'CREATE INDEX IF NOT EXISTS ix_i_p ON interactions(person_id)',
    'CREATE INDEX IF NOT EXISTS ix_i_id ON interactions(interaction_id)',
    'CREATE INDEX IF NOT EXISTS ix_r_id ON registrations(registration_id)',
    'CREATE INDEX IF NOT EXISTS ix_r_p ON registrations(person_id)',
    'CREATE INDEX IF NOT EXISTS ix_h_id ON reg_history(history_id)',
    'CREATE INDEX IF NOT EXISTS ix_h_r ON reg_history(registration_id, effective_at)',
    'CREATE INDEX IF NOT EXISTS ix_c_id ON checkins(event_id)',
    'CREATE INDEX IF NOT EXISTS ix_c_p ON checkins(person_id)',
]

# One row per stable id (earliest copy). Import-retry duplicates are FLAGGED (dup=1), never deleted.
DEDUPE = {'daily_marketing': 'activity_id', 'checkins': 'event_id', 'reg_history': 'history_id',
          'interactions': 'interaction_id', 'registrations': 'registration_id', 'people': 'person_id'}


def _dedupe_view(view, table, key):
    cols = ', '.join(c for c, _ in TABLES[table])
    return f'CREATE VIEW {view} AS SELECT rowid AS rid, {cols} FROM {table} WHERE dup=0'


VIEWS = [
    _dedupe_view('v_marketing', 'daily_marketing', 'activity_id'),
    _dedupe_view('v_checkins', 'checkins', 'event_id'),
    _dedupe_view('v_reg_history', 'reg_history', 'history_id'),
    _dedupe_view('v_interactions', 'interactions', 'interaction_id'),
    _dedupe_view('v_registrations', 'registrations', 'registration_id'),
    _dedupe_view('v_people', 'people', 'person_id'),
    "CREATE VIEW v_ext AS SELECT * FROM v_people WHERE person_type = 'external'",
]

APP_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL, description TEXT DEFAULT '', bet TEXT DEFAULT '', campaign_id TEXT DEFAULT '',
  owner TEXT DEFAULT '', due_date TEXT DEFAULT '', status TEXT DEFAULT 'todo', priority TEXT DEFAULT 'medium',
  source TEXT DEFAULT 'manual', created_at TEXT, updated_at TEXT, done_at TEXT
);
CREATE TABLE IF NOT EXISTS campaign_plan (
  campaign_id TEXT PRIMARY KEY, planned_budget_inr INTEGER DEFAULT 0, status TEXT DEFAULT 'Active',
  owner_name TEXT DEFAULT '', notes TEXT DEFAULT '', planned_start_at TEXT DEFAULT '', planned_end_at TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, action TEXT, table_name TEXT, key TEXT, detail TEXT
);
"""

DATA_TABLES = list(TABLES)


def now():
    return time.strftime('%Y-%m-%d %H:%M:%S')


def connect(path=None):
    path = path or DB_PATH
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA foreign_keys=OFF')
    return conn


def _conv(v, typ):
    if v is None or v == '':
        return None
    if typ == I:
        return int(float(v))
    return v


def _drop_all(conn, scope):
    for v in ('v_marketing', 'v_checkins', 'v_reg_history', 'v_interactions', 'v_registrations', 'v_people', 'v_ext'):
        conn.execute(f'DROP VIEW IF EXISTS {v}')
    for t in DATA_TABLES:
        conn.execute(f'DROP TABLE IF EXISTS {t}')
    if scope == 'all':
        for t in ('tasks', 'campaign_plan', 'settings', 'audit'):
            conn.execute(f'DROP TABLE IF EXISTS {t}')


def seed(conn, scope='all'):
    """(Re)load the original CSVs. scope='data' keeps tasks/campaign plans/settings; 'all' resets everything."""
    _drop_all(conn, scope)
    for table, cols in TABLES.items():
        extra = ', dup INTEGER DEFAULT 0' if table in DEDUPE else ''
        conn.execute(f'CREATE TABLE {table} (' + ', '.join(f'{c} {t}' for c, t in cols) + extra + ')')
        with open(os.path.join(SEED_DIR, table + '.csv'), newline='', encoding='utf-8') as f:
            rd = csv.DictReader(f)
            rows = [tuple(_conv(r.get(c), t) for c, t in cols) for r in rd]
        names = ','.join(c for c, _ in cols)
        conn.executemany(f'INSERT INTO {table}({names}) VALUES (' + ','.join('?' * len(cols)) + ')', rows)
    for ix in INDEXES:
        conn.execute(ix)
    for table, key in DEDUPE.items():
        conn.execute(f'UPDATE {table} SET dup=1 WHERE rowid NOT IN (SELECT MIN(rowid) FROM {table} GROUP BY {key})')
    for v in VIEWS:
        conn.execute(v)
    conn.executescript(APP_SCHEMA)
    conn.commit()
    if scope == 'all':
        from . import defaults
        defaults.install(conn)
    audit(conn, 'reset', '*', scope, f're-seeded from data/seed ({scope})')
    conn.commit()


def init(path=None):
    conn = connect(path)
    have = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='people'").fetchone()
    if not have:
        seed(conn, 'all')
    else:
        conn.executescript(APP_SCHEMA)
    return conn


def insert_row(conn, table, values):
    """Insert one row into a data table (user edits), flagging it dup=1 if its stable id already exists."""
    cols = [c for c, _ in TABLES[table] if c in values]
    cur = conn.execute(f'INSERT INTO {table}({",".join(cols)}) VALUES ({",".join("?" * len(cols))})', [values[c] for c in cols])
    key = DEDUPE.get(table)
    if key and key in values:
        conn.execute(f'UPDATE {table} SET dup=1 WHERE rowid=? AND EXISTS (SELECT 1 FROM {table} x WHERE x.{key}=? AND x.rowid<?)',
                     (cur.lastrowid, values[key], cur.lastrowid))
    return cur.lastrowid


def audit(conn, action, table, key, detail=''):
    conn.execute('INSERT INTO audit(ts, action, table_name, key, detail) VALUES (?,?,?,?,?)',
                 (now(), action, table, str(key), detail if isinstance(detail, str) else json.dumps(detail)))


def get_setting(conn, key, default=None):
    r = conn.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
    return json.loads(r['value']) if r else default


def set_setting(conn, key, value):
    conn.execute('INSERT INTO settings(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                 (key, json.dumps(value)))
