"""Synthetic CRUD through nginx; only own UUID-tagged notes are changed/deleted."""
import json
import os
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError

BASE = os.getenv('TARGET_URL', 'http://frontend.notes.svc.cluster.local')
INTERVAL = float(os.getenv('PROBE_INTERVAL', '5'))
lock = threading.Lock()
state = dict(total=0, failures=0, success=0, duration=0, last=0)
pending = set()


def request(method, path, body=None, demo=True):
    headers = {'Content-Type': 'application/json'}
    if demo:
        headers['X-SLO-Demo'] = '1'
    req = Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                  headers=headers, method=method)
    with urlopen(req, timeout=4) as response:
        data = response.read()
        return response.status, json.loads(data) if data else None


def cycle():
    # Retry cleanup without injected faults; only IDs created by this process.
    for note_id in list(pending):
        try:
            request('DELETE', f'/api/notes/{note_id}', demo=False)
            pending.discard(note_id)
        except HTTPError as exc:
            if exc.code == 404:
                pending.discard(note_id)
        except Exception:
            pass
    marker = 'slo-probe-' + uuid.uuid4().hex
    note_id = None
    try:
        code, note = request('POST', '/api/notes', {'title': marker, 'content': marker})
        assert code == 201 and note['title'] == marker
        note_id = note['id']
        pending.add(note_id)
        code, note = request('GET', f'/api/notes/{note_id}')
        assert code == 200 and note['content'] == marker
        code, note = request('PUT', f'/api/notes/{note_id}', {'title': marker, 'content': 'updated'})
        assert code == 200 and note['content'] == 'updated'
        code, _ = request('DELETE', f'/api/notes/{note_id}')
        assert code == 204
        pending.discard(note_id)
        try:
            request('GET', f'/api/notes/{note_id}')
            raise AssertionError('deleted note still exists')
        except HTTPError as exc:
            assert exc.code == 404
        return 1
    finally:
        if note_id in pending:
            try:
                request('DELETE', f'/api/notes/{note_id}', demo=False)
                pending.discard(note_id)
            except Exception:
                pass


def run():
    while True:
        started = time.monotonic()
        try:
            success = cycle()
        except Exception as exc:
            success = 0
            print(json.dumps({'level': 'warning', 'message': 'CRUD probe failed', 'error': str(exc)}), flush=True)
        duration = time.monotonic() - started
        with lock:
            state.update(total=state['total'] + 1, failures=state['failures'] + (1-success),
                         success=success, duration=duration, last=time.time())
        time.sleep(max(.1, INTERVAL-duration))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        with lock:
            s = dict(state)
        metrics = {'notes_probe_cycles_total': s['total'], 'notes_probe_failures_total': s['failures'],
                   'notes_probe_success': s['success'], 'notes_probe_duration_seconds': s['duration'],
                   'notes_probe_last_run_timestamp_seconds': s['last']}
        body = ''.join(f'{k} {v}\n' for k, v in metrics.items()).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/plain; version=0.0.4')
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *_):
        pass


if __name__ == '__main__':
    threading.Thread(target=run, daemon=True).start()
    ThreadingHTTPServer(('0.0.0.0', 9115), Handler).serve_forever()
