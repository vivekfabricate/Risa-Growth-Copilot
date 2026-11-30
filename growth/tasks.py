"""Campaign/task management: tasks and per-campaign plan rows. Persistent in SQLite; resettable."""
from . import db

STATUSES = ('todo', 'doing', 'done')
PRIORITIES = ('low', 'medium', 'high')
FIELDS = ('title', 'description', 'bet', 'campaign_id', 'owner', 'due_date', 'status', 'priority')


def _clean(d, partial=False):
    out = {}
    for k in FIELDS:
        if k in d and d[k] is not None:
            out[k] = str(d[k]).strip()
    if 'status' in out and out['status'] not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}")
    if 'priority' in out and out['priority'] not in PRIORITIES:
        raise ValueError(f"priority must be one of {PRIORITIES}")
    if not partial and not out.get('title'):
        raise ValueError('title is required')
    if 'title' in out and not out['title']:
        raise ValueError('title cannot be empty')
    return out


def list_tasks(conn, status=None, campaign_id=None):
    sql, p = 'SELECT * FROM tasks WHERE 1=1', []
    if status:
        sql += ' AND status=?'; p.append(status)
    if campaign_id:
        sql += ' AND campaign_id=?'; p.append(campaign_id)
    sql += " ORDER BY CASE status WHEN 'doing' THEN 0 WHEN 'todo' THEN 1 ELSE 2 END, CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, id"
    return [dict(r) for r in conn.execute(sql, p)]


def create(conn, d, source='manual'):
    c = _clean(d)
    now = db.now()
    cur = conn.execute(
        'INSERT INTO tasks(title, description, bet, campaign_id, owner, due_date, status, priority, source, created_at, updated_at) '
        'VALUES (?,?,?,?,?,?,?,?,?,?,?)',
        (c['title'], c.get('description', ''), c.get('bet', ''), c.get('campaign_id', ''), c.get('owner', ''), c.get('due_date', ''),
         c.get('status', 'todo'), c.get('priority', 'medium'), source, now, now))
    db.audit(conn, 'task_create', 'tasks', cur.lastrowid, f"{source}: {c['title']}")
    conn.commit()
    return get(conn, cur.lastrowid)


def get(conn, tid):
    r = conn.execute('SELECT * FROM tasks WHERE id=?', (tid,)).fetchone()
    return dict(r) if r else None


def update(conn, tid, d):
    if not get(conn, tid):
        raise KeyError(f'task {tid} not found')
    c = _clean(d, partial=True)
    if not c:
        return get(conn, tid)
    sets = ', '.join(f'{k}=?' for k in c) + ', updated_at=?'
    vals = list(c.values()) + [db.now()]
    if 'status' in c:
        sets += ', done_at=?'
        vals.append(db.now() if c['status'] == 'done' else None)
    conn.execute(f'UPDATE tasks SET {sets} WHERE id=?', vals + [tid])
    db.audit(conn, 'task_update', 'tasks', tid, c)
    conn.commit()
    return get(conn, tid)


def delete(conn, tid):
    conn.execute('DELETE FROM tasks WHERE id=?', (tid,))
    db.audit(conn, 'task_delete', 'tasks', tid)
    conn.commit()


def summary(conn):
    rows = conn.execute('SELECT status, COUNT(*) n FROM tasks GROUP BY status').fetchall()
    return {r['status']: r['n'] for r in rows}


def set_plan(conn, cid, d):
    row = conn.execute('SELECT * FROM campaign_plan WHERE campaign_id=?', (cid,)).fetchone()
    if not row:
        raise KeyError(f'campaign {cid} not found')
    allowed = ('planned_budget_inr', 'status', 'owner_name', 'notes', 'planned_start_at', 'planned_end_at')
    c = {k: d[k] for k in allowed if k in d}
    if 'planned_budget_inr' in c:
        c['planned_budget_inr'] = int(float(c['planned_budget_inr']))
        if c['planned_budget_inr'] < 0:
            raise ValueError('budget cannot be negative')
    if c:
        conn.execute('UPDATE campaign_plan SET ' + ', '.join(f'{k}=?' for k in c) + ' WHERE campaign_id=?', list(c.values()) + [cid])
        if 'planned_budget_inr' in c:
            plan = db.get_setting(conn, 'plan', {})
            plan.setdefault('allocation', {})[cid] = c['planned_budget_inr']
            db.set_setting(conn, 'plan', plan)
        db.audit(conn, 'campaign_plan_update', 'campaign_plan', cid, c)
        conn.commit()
    return dict(conn.execute('SELECT * FROM campaign_plan WHERE campaign_id=?', (cid,)).fetchone())
