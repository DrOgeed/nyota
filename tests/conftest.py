import json
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))  # for the examples


def africastalking(service):
    def reply(body, _):
        form = {k: v[0] for k, v in urllib.parse.parse_qs(body, keep_blank_values=True).items()}
        return service(form["sessionId"], form["phoneNumber"], form["text"])
    return reply


def arkesel(service):
    history = {}

    def reply(body, _):
        got = json.loads(body)
        if got["newSession"]:
            history[got["sessionID"]] = []
        else:
            history[got["sessionID"]].append(got["userData"])
        out = service(got["sessionID"], got["msisdn"], "*".join(history[got["sessionID"]]))
        return json.dumps({**{k: got[k] for k in ("sessionID", "userID", "msisdn")}, "message": out[4:], "continueSession": out[:3] == "CON"})
    return reply


def hubtel(service):
    def reply(body, _):
        got = json.loads(body)
        text = "" if got["Type"] == "Initiation" else "*".join(filter(None, [got["ClientState"], got["Message"]]))
        out = service(got["SessionId"], got["Mobile"], text)
        return json.dumps({"SessionId": got["SessionId"], "Type": "response" if out[:3] == "CON" else "release", "Message": out[4:], "ClientState": text})
    return reply


@pytest.fixture
def serve():
    """serve(reply) runs an HTTP service and gives its address."""
    running = []

    def start(reply):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                try:
                    out, status = reply(self.rfile.read(int(self.headers["Content-Length"])).decode(), self.headers), 200
                except Exception:
                    out, status = "Traceback (most recent call last):", 500
                if isinstance(out, tuple):
                    out, status = out
                self.send_response(status)
                self.end_headers()
                try:
                    self.wfile.write(out.encode())
                except BrokenPipeError:
                    pass  # the caller gave up waiting

            def log_message(self, *_):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        running.append(server)
        return f"http://127.0.0.1:{server.server_port}/ussd"

    yield start
    for server in running:
        server.shutdown()
        server.server_close()
