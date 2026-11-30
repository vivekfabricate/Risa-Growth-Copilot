"""A tiny OpenAI-compatible server for tests: scripted /chat/completions and /models."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer


class MockLLM:
    def __init__(self, handler_fn, models=None):
        self.requests, self.models = [], models or []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                body = json.dumps({'data': [{'id': 'models/' + m} for m in outer.models]}).encode()
                self.send_response(200); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)

            def do_POST(self):
                n = int(self.headers['Content-Length'])
                req = json.loads(self.rfile.read(n))
                outer.requests.append(req)
                code, resp = handler_fn(req, len(outer.requests))
                body = json.dumps(resp).encode()
                self.send_response(code); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)

        self.srv = HTTPServer(('127.0.0.1', 0), H)
        self.url = f'http://127.0.0.1:{self.srv.server_address[1]}'
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()


def tool_call(name, args, cid='call_1'):
    return {'choices': [{'message': {'role': 'assistant', 'content': None,
                                     'tool_calls': [{'id': cid, 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(args)}}]}}]}


def text(t):
    return {'choices': [{'message': {'role': 'assistant', 'content': t}}]}
