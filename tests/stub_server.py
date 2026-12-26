import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError

from kodeck import addresses


class Quiet(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        """The other side hangs up in several tests: that is no error to look for in their output."""
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def served(proxy, path):
    """The address of `path` ("/live/7.m3u8") at Kodeck's service, with the key of the recording it names (or else 7's)."""
    named = re.match(r"/\w+/(\d+)", path)
    return "http://127.0.0.1:%d/%s%s" % (proxy.port, addresses.key(proxy.secret, int(named.group(1)) if named else 7), path)


def refused(ask, *args, **kwargs):
    """The status with which what `ask` asks for is refused."""
    try:
        ask(*args, **kwargs).close()
    except HTTPError as e:
        with e:
            return e.code
    raise AssertionError("it was answered")


class StubServer:
    """A Tapedeck stand-in: answers `(method, path)` with what `routes` says and keeps every request."""

    def __init__(self, routes):
        self.routes = routes
        self.headers = {}  # extra answer headers per `(method, path)`; a route sets those of one answer as `handler.own`
        self.requests = []
        stub = self

        class Handler(BaseHTTPRequestHandler):
            own = None  # not kept by path: another request for the same one may be answered at the same time

            def handle_one(self):
                self.own = None
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                stub.requests.append((self.command, self.path, dict(self.headers), body))
                answer = stub.routes.get((self.command, self.path.split("?")[0]))
                status, payload = answer(self) if callable(answer) else (answer or (404, "Not found"))
                data = payload if isinstance(payload, bytes) else (
                    json.dumps(payload).encode() if not isinstance(payload, str) else payload.encode())
                self.send_response(status)
                for name, value in (self.own or stub.headers.get((self.command, self.path.split("?")[0])) or {}).items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_PUT = do_DELETE = handle_one

            def log_message(self, *args):
                pass

        self.server = Quiet(("127.0.0.1", 0), Handler)
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
