"""Data editing. The original rows stay as imported; edits are plain row changes, logged in `audit`, undone by Reset."""
import time

from . import db

ID_PREFIX = {'daily_marketing': 'AD', 'checkins': 'CHK', 'reg_history': 'RH', 'interactions': 'LI', 'registrations': 'R', 'people': 'E'}
LABEL = {'daily_marketing': 'Marketing activity', 'checkins': 'Check-ins', 'reg_history': 'Registration status history',
         'interactions': 'Interactions', 'registrations': 'Registrations', 'people': 'People', 'campaigns': 'Campaigns',
         'targets': 'Targets (versions)', 'event': 'Event'}


def tables():
    out = []
    for t, cols in db.TABLES.items():
        out.append({'table': t, 'label': LABEL.get(t, t), 'columns': [c for c, _ in cols], 'key': db.DEDUPE.get(t),
                    'types': {c: ty for c, ty in cols}})
    return out


def counts(conn):
    res = {}
    for t in db.TABLES:
        n = conn.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]
        d = conn.execute(f'SELECT COUNT(*) FROM {t} WHERE dup=1').fetchone()[0] if t in db.DEDUPE else 0
        res[t] = {'rows': n, 'duplicate_rows_ignored': d}
    return res


def _check(table):
    if table not in db.TABLES:
        raise KeyError(f'unknown table {table}')


def browse(conn, table, q='', limit=50, offset=0, dups_only=False):
    _check(table)
    cols = [c for c, _ in db.TABLES[table]]
    where, p = [], []
    if q:
        where.append('(' + ' OR '.join(f'CAST({c} AS TEXT) LIKE ?' for c in cols) + ')')
        p += [f'%{q}%'] * len(cols)
    if dups_only and table in db.DEDUPE:
        where.append('dup=1')
    w = (' WHERE ' + ' AND '.join(where)) if where else ''
    total = conn.execute(f'SELECT COUNT(*) FROM {table}{w}', p).fetchone()[0]
    extra = ', dup' if table in db.DEDUPE else ", 0 AS dup"
    rows = conn.execute(f'SELECT rowid AS _rid, {",".join(cols)}{extra} FROM {table}{w} ORDER BY rowid LIMIT ? OFFSET ?',
                        p + [int(limit), int(offset)]).fetchall()
    return {'table': table, 'columns': cols, 'total': total, 'rows': [dict(r) for r in rows]}


def _coerce(table, values):
    types = dict(db.TABLES[table])
    out = {}
    for k, v in values.items():
        if k not in types:
            raise ValueError(f'unknown column {k}')
        if v is None or str(v).strip() == '':
            out[k] = None
        elif types[k] == db.I:
            try:
                out[k] = int(float(str(v).replace(',', '')))
            except ValueError:
                raise ValueError(f'{k} must be a number')
        else:
            s = str(v).strip()
            if k.endswith('_at') or k == 'activity_date':
                s = s.replace('T', ' ')
                if len(s) == 10:
                    s += ' 00:00:00'
                elif len(s) == 16:
                    s += ':00'
            out[k] = s
    return out


def insert(conn, table, values):
    _check(table)
    v = _coerce(table, values)
    key = db.DEDUPE.get(table)
    if key and not v.get(key):
        v[key] = f"U-{ID_PREFIX[table]}{int(time.time() * 1000)}"
    rid = db.insert_row(conn, table, v)
    db.audit(conn, 'row_insert', table, v.get(key, rid), v)
    conn.commit()
    return {'rid': rid, 'id': v.get(key)}


def update(conn, table, rid, values):
    _check(table)
    key = db.DEDUPE.get(table)
    v = _coerce(table, values)
    if key:
        v.pop(key, None)  # the stable id is what dedupe and joins use: not editable
    if not v:
        return {'rid': rid, 'changed': 0}
    cur = conn.execute(f'UPDATE {table} SET ' + ', '.join(f'{k}=?' for k in v) + ' WHERE rowid=?', list(v.values()) + [rid])
    if not cur.rowcount:
        raise KeyError('row not found')
    db.audit(conn, 'row_update', table, rid, v)
    conn.commit()
    return {'rid': rid, 'changed': cur.rowcount}


def delete(conn, table, rid):
    _check(table)
    r = conn.execute(f'SELECT * FROM {table} WHERE rowid=?', (rid,)).fetchone()
    if not r:
        raise KeyError('row not found')
    conn.execute(f'DELETE FROM {table} WHERE rowid=?', (rid,))
    key = db.DEDUPE.get(table)
    if key:
        # if the deleted row was the kept copy, promote the next earliest copy of that id
        conn.execute(f'UPDATE {table} SET dup=0 WHERE rowid=(SELECT MIN(rowid) FROM {table} WHERE {key}=?)', (r[key],))
    db.audit(conn, 'row_delete', table, rid, dict(r))
    conn.commit()
    return {'deleted': rid}
