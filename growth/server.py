"""Stdlib HTTP server: JSON API + static single-page app. No third-party packages."""
import csv
import io
import json
import mimetypes
import os
import re
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import chat, db, dataedit, metrics, model, tasks

WEB = os.path.join(db.ROOT, 'web')


def _asof(conn, q):
    v = (q.get('asof') or [''])[0].strip()
    return chat._a(conn, v) if v else None


def _int(q, k, d):
    try:
        return int((q.get(k) or [d])[0])
    except ValueError:
        return d


class Handler(BaseHTTPRequestHandler):
    server_version = 'GrowthCenter/1.0'

    def log_message(self, fmt, *args):
        if os.environ.get('GROWTH_QUIET') != '1':
            super().log_message(fmt, *args)

    # ------------------------------------------------------------ helpers
    def _send(self, code, body, ctype='application/json; charset=utf-8', extra=None):
        data = body if isinstance(body, bytes) else json.dumps(body, default=str, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get('Content-Length') or 0)
        if not n:
            return {}
        if n > 2_000_000:
            raise ValueError('request too large')
        return json.loads(self.rfile.read(n).decode() or '{}')

    def _dispatch(self, method):
        u = urlparse(self.path)
        path, q = u.path, parse_qs(u.query)
        if not path.startswith('/api/'):
            return self._static(path)
        conn = db.connect()
        try:
            res = self.route(conn, method, path, q)
            if isinstance(res, tuple):  # (bytes, content-type, headers)
                return self._send(200, res[0], res[1], res[2] if len(res) > 2 else None)
            self._send(200, res)
        except KeyError as e:
            self._send(404, {'error': str(e).strip("'\"")})
        except (ValueError, json.JSONDecodeError) as e:
            self._send(400, {'error': str(e)})
        except Exception as e:
            traceback.print_exc()
            self._send(500, {'error': f'{type(e).__name__}: {e}'})
        finally:
            conn.close()

    def do_GET(self):
        self._dispatch('GET')

    def do_POST(self):
        self._dispatch('POST')

    def do_PUT(self):
        self._dispatch('PUT')

    def do_DELETE(self):
        self._dispatch('DELETE')

    def _static(self, path):
        if path in ('', '/'):
            path = '/index.html'
        full = os.path.normpath(os.path.join(WEB, unquote(path).lstrip('/')))
        if not full.startswith(WEB + os.sep) or not os.path.isfile(full):
            return self._send(404, b'not found', 'text/plain')
        ctype = mimetypes.guess_type(full)[0] or 'application/octet-stream'
        with open(full, 'rb') as f:
            self._send(200, f.read(), ctype + ('; charset=utf-8' if ctype.startswith('text') or 'javascript' in ctype else ''))

    # ------------------------------------------------------------ routes
    def route(self, c, method, path, q):
        p = path[5:].strip('/')
        parts = p.split('/')
        a = lambda: _asof(c, q)  # noqa: E731

        if method == 'GET':
            if p == 'meta':
                cfg = chat.llm_config()
                return {'event': metrics.event(c), 'campaigns': metrics.channels(c), 'default_asof': metrics.default_asof(c),
                        'thresholds': db.get_setting(c, 'thresholds'), 'plan': db.get_setting(c, 'plan'),
                        'expected_show_rate': db.get_setting(c, 'expected_show_rate'),
                        'walkins_count_as_identified': db.get_setting(c, 'walkins_count_as_identified', True),
                        'counts': dataedit.counts(c), 'tables': dataedit.tables(), 'tasks': tasks.summary(c),
                        'llm': {'enabled': chat.llm_enabled(), 'model': cfg['model'], 'endpoint': cfg['base'] if chat.llm_enabled() else None},
                        'checkpoints': {f'T-{n}': metrics.t_minus(c, n) for n in (28, 21, 14, 7, 3, 1)}}
            if p == 'kpis':
                return metrics.kpis(c, a())
            if p == 'funnel':
                return metrics.funnel(c, a(), (q.get('campaign') or [None])[0])
            if p == 'channels':
                return metrics.channel_economics(c, a())
            if p == 'timeseries':
                return metrics.timeseries(c, a())
            if p == 'board':
                return metrics.decision_board(c, a())
            if p == 'pacing':
                return metrics.pacing(c, a())
            if p == 'arrivals':
                return metrics.arrivals(c, a())
            if p == 'diagnose':
                return metrics.diagnose_channel(c, (q.get('campaign') or [''])[0], a())
            if p == 'plan':
                return {'outcomes': model.plan_outcomes(c), 'sensitivity': model.sensitivity(c)}
            if p == 'campaigns':
                eco = {r['campaign_id']: r for r in metrics.channel_economics(c, a())['channels']}
                rows = []
                for r in c.execute('SELECT c.campaign_id, c.campaign_name, c.channel, c.target_audience, c.objective, c.owner_name AS source_owner, '
                                   'p.planned_budget_inr, p.status, p.owner_name, p.notes, p.planned_start_at, p.planned_end_at '
                                   'FROM campaigns c LEFT JOIN campaign_plan p ON p.campaign_id=c.campaign_id ORDER BY c.campaign_id'):
                    d = dict(r)
                    d['economics'] = {k: eco[d['campaign_id']].get(k) for k in ('spend', 'registered', 'attended', 'cost_per_attendee', 'show_rate_pct')}
                    d['open_tasks'] = c.execute("SELECT COUNT(*) FROM tasks WHERE campaign_id=? AND status<>'done'", (d['campaign_id'],)).fetchone()[0]
                    rows.append(d)
                return {'campaigns': rows}
            if p == 'tasks':
                return {'tasks': tasks.list_tasks(c, (q.get('status') or [None])[0], (q.get('campaign') or [None])[0]), 'counts': tasks.summary(c)}
            if parts[0] == 'data' and len(parts) == 2:
                return dataedit.browse(c, parts[1], (q.get('q') or [''])[0], _int(q, 'limit', 50), _int(q, 'offset', 0), (q.get('dups') or [''])[0] == '1')
            if p == 'audit':
                return {'audit': [dict(r) for r in c.execute('SELECT * FROM audit ORDER BY id DESC LIMIT ?', (_int(q, 'limit', 100),))]}
            if parts[0] == 'export' and len(parts) == 2:
                t = parts[1].replace('.csv', '')
                if t == 'tasks':
                    cols, rows = ['id', 'title', 'description', 'bet', 'campaign_id', 'owner', 'due_date', 'status', 'priority', 'source', 'created_at', 'done_at'], tasks.list_tasks(c)
                else:
                    if t not in db.TABLES:
                        raise KeyError('unknown export')
                    cols = [x for x, _ in db.TABLES[t]]
                    rows = [dict(r) for r in c.execute(f'SELECT {",".join(cols)} FROM {t}')]
                buf = io.StringIO()
                w = csv.DictWriter(buf, fieldnames=cols, extrasaction='ignore')
                w.writeheader()
                w.writerows(rows)
                return buf.getvalue().encode(), 'text/csv; charset=utf-8', {'Content-Disposition': f'attachment; filename={t}.csv'}
            if p == 'health':
                return {'ok': True}

        if method == 'POST':
            b = self._body()
            if p == 'chat':
                return chat.ask(c, b.get('messages') or [])
            if p == 'tasks':
                return tasks.create(c, b, source=b.get('source') or 'manual')
            if p == 'plan/evaluate':
                return model.evaluate(c, b.get('allocation') or {}, float(b.get('e', 0.6)), float(b.get('show_lift_pp', 0)) / 100.0, reserve=float(b.get('reserve', 0)))
            if p == 'plan/optimise':
                e = float(b.get('e', 0.6))
                al = model.optimise(c, float(b['channel_budget']), e, hi=b.get('cap'))
                return {'allocation': al, 'evaluation': model.evaluate(c, al, e)}
            if p == 'plan/save':
                plan = db.get_setting(c, 'plan', {})
                al = {k: int(float(v)) for k, v in (b.get('allocation') or {}).items()}
                plan['allocation'] = al
                if 'reserve' in b:
                    plan['reserve'] = int(float(b['reserve']))
                if 'budget' in b:
                    plan['budget'] = int(float(b['budget']))
                db.set_setting(c, 'plan', plan)
                for cid, v in al.items():
                    c.execute('UPDATE campaign_plan SET planned_budget_inr=? WHERE campaign_id=?', (v, cid))
                db.audit(c, 'plan_save', 'settings', 'plan', plan)
                c.commit()
                return model.plan_outcomes(c)
            if p == 'settings':
                if 'thresholds' in b:
                    t = {k: float(v) for k, v in b['thresholds'].items()}
                    if not t['scale_line'] < t['stop_line']:
                        raise ValueError('scale line must be below the stop line')
                    cur = db.get_setting(c, 'thresholds', {})
                    cur.update({k: (int(v) if k in ('reads_required', 'read_gap_days') else v) for k, v in t.items()})
                    db.set_setting(c, 'thresholds', cur)
                if 'expected_show_rate' in b:
                    db.set_setting(c, 'expected_show_rate', {k: float(v) for k, v in b['expected_show_rate'].items()})
                if 'walkins_count_as_identified' in b:
                    db.set_setting(c, 'walkins_count_as_identified', bool(b['walkins_count_as_identified']))
                db.audit(c, 'settings_update', 'settings', '*', b)
                c.commit()
                return {'ok': True}
            if parts[0] == 'data' and len(parts) == 2:
                return dataedit.insert(c, parts[1], b.get('values') or {})
            if p == 'reset':
                scope = b.get('scope', 'data')
                if scope not in ('data', 'all'):
                    raise ValueError("scope must be 'data' or 'all'")
                db.seed(c, scope)
                return {'ok': True, 'scope': scope, 'kpis': metrics.kpis(c)}

        if method == 'PUT':
            b = self._body()
            if parts[0] == 'tasks' and len(parts) == 2:
                return tasks.update(c, int(parts[1]), b)
            if parts[0] == 'campaign_plan' and len(parts) == 2:
                return tasks.set_plan(c, parts[1], b)
            if parts[0] == 'data' and len(parts) == 3:
                return dataedit.update(c, parts[1], int(parts[2]), b.get('values') or {})

        if method == 'DELETE':
            if parts[0] == 'tasks' and len(parts) == 2:
                tasks.delete(c, int(parts[1]))
                return {'deleted': int(parts[1])}
            if parts[0] == 'data' and len(parts) == 3:
                return dataedit.delete(c, parts[1], int(parts[2]))

        raise KeyError(f'no route for {method} /api/{p}')


def serve(host=None, port=None):
    host = host or os.environ.get('HOST', '0.0.0.0')
    port = int(port or os.environ.get('PORT', 8000))
    db.init().close()
    srv = ThreadingHTTPServer((host, port), Handler)
    print(f'Growth Center running on http://{host if host != "0.0.0.0" else "localhost"}:{port}  '
          f'(AI mode: {"LLM " + chat.llm_config()["model"] if chat.llm_enabled() else "offline rule-based; set LLM_API_KEY for the LLM"})')
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return srv
