"""The operator's phone: an ntfy-shaped topic that keeps every push it gets."""

import json
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

PORT, LOG = int(sys.argv[1]), sys.argv[2]


class Topic(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode(
            "utf-8", "replace"
        )
        row = {
            "t": round(time.time(), 2),
            "path": self.path,
            "title": self.headers.get("Title"),
            "click": self.headers.get("Click"),
            "tags": self.headers.get("Tags"),
            "body": body,
        }
        with open(LOG, "a") as out:
            out.write(json.dumps(row) + "\n")
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"id":"ok"}')

    def log_message(self, *args):
        pass


HTTPServer(("127.0.0.1", PORT), Topic).serve_forever()
