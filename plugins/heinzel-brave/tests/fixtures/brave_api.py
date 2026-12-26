"""A made-up Brave Search on this computer. It answers as Brave's documentation says and notes who asked what."""

import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

KEY = "BSA-made-up-key-0123456789"
PAGE = "https://larch.example/trees"
FOUND = {
    "grounding": {
        "generic": [{"url": PAGE, "title": "Larches", "snippets": ["A larch drops its needles.", "It grows."]}],
        "map": [],
    },
    "sources": {
        PAGE: {
            "title": "Larches",
            "hostname": "larch.example",
            "age": ["Tuesday, December 1, 2026", "2026-12-01", "25 days ago", "2026-12-01T08:00:00Z"],
            "snippet": "All about larches.",
        }
    },
}


def error(status, code):
    return (
        status,
        {"type": "ErrorResponse", "error": {"id": "1", "status": status, "code": code, "detail": f"key {KEY}"}},
        {},
    )


class BraveApi:
    def __init__(self):
        self.asked, self.answers, self.port = [], [], 0
        self.headers = {
            "X-RateLimit-Limit": "50, 15000",
            "X-RateLimit-Remaining": "49, 14321",
            "X-RateLimit-Reset": "1, 1419704",
        }

    def answer(self, path, query, headers):
        self.asked.append((path, query, headers))
        if self.answers:
            return self.answers.pop(0)
        if headers.get("X-Subscription-Token") != KEY:
            return error(422, "SUBSCRIPTION_TOKEN_INVALID")
        return 200, FOUND, self.headers


@contextmanager
def serving(api):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            there = urlsplit(self.path)
            status, body, more = api.answer(there.path, dict(parse_qsl(there.query)), dict(self.headers))
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            for name, value in {**more, "Content-Length": str(len(data))}.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    api.port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield api
    finally:
        server.shutdown()
        server.server_close()
