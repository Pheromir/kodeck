import gzip
import io
import json
import socket
import threading
import unittest
from http.server import BaseHTTPRequestHandler
from unittest import mock
from urllib.request import Request

from kodeck import api, connections
from kodeck.api import ApiError, Client, SameHostRedirect, Unreachable

from .stub_server import Quiet, StubServer


class NormalizeBase(unittest.TestCase):
    def test_adds_a_scheme_and_drops_the_slash(self):
        self.assertEqual(api.normalize_base(" nas:8080/ "), "http://nas:8080")

    def test_keeps_a_path_prefix_but_not_a_page(self):
        self.assertEqual(api.normalize_base("HTTPS://example.org/tapedeck/link"), "https://example.org/tapedeck")
        self.assertEqual(api.normalize_base("http://nas:8080/api/"), "http://nas:8080")

    def test_empty_stays_empty(self):
        self.assertEqual(api.normalize_base("  "), "")


class KeptConnections(unittest.TestCase):
    """A new connection takes several times as long as a request: they are kept."""

    def setUp(self):
        self.connections = []
        self.answers = {"/api/a": (200, b"[1]"), "/api/b": (404, b"none"), "/api/moved": (302, b""), "/api/big": (200, bytes(1 << 20))}
        test = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                if self.connection not in test.connections:
                    test.connections.append(self.connection)
                status, data = test.answers[self.path]
                self.send_response(status)
                if status == 302:
                    self.send_header("Location", "/api/a")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            do_POST = do_GET

            def log_message(self, *args):
                pass
        self.server = Quiet(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.client = Client("http://127.0.0.1:%d" % self.server.server_address[1], "tok")

    def test_one_serves_many_requests(self):
        for _ in range(3):
            self.assertEqual(self.client.get("/a"), [1])
            with self.assertRaises(ApiError):
                self.client.get("/b")
        self.assertEqual(len(self.connections), 1)

    def test_one_read_in_parts_serves_the_next_too(self):
        # Kodi's Python on Windows (3.8) doesn't note by itself that such an answer was read to its end
        def read1(response, n=-1):
            n = response.length if n < 0 or n > response.length else n
            data = response.fp.read1(n)
            response.length -= len(data)
            return data
        with mock.patch("http.client.HTTPResponse.read1", read1):
            for _ in range(3):
                with self.client.open(self.client.url("/big")) as answer:
                    while answer.read1(100000):
                        pass
        self.assertEqual(len(self.connections), 1)

    def test_a_server_out_of_reach_is_told_soon(self):
        # one that is off lets Kodi wait for as long as the answer may take
        asked = []

        def connect(address, timeout=None, *args, **more):
            asked.append(timeout)
            raise OSError("timed out")
        with mock.patch("socket.create_connection", connect), self.assertRaises(Unreachable):
            Client(self.client.base, "t").get("/a")
        self.assertEqual(asked[0], connections.CONNECT)
        self.assertLess(connections.CONNECT, 10)
        with self.client.open(self.client.url("/big")) as answer:  # but the answer itself may take its time
            self.assertEqual(answer.connection.sock.gettimeout(), 20)

    def test_one_the_server_closed_is_replaced(self):
        self.client.get("/a")
        self.connections[0].shutdown(socket.SHUT_RDWR)
        self.assertEqual(self.client.get("/a"), [1])
        kept = self.client._connections.idle[-1][1]
        kept.sock.close()  # gone without a word
        self.assertEqual(self.client.get("/a"), [1])

    def test_an_answer_left_unread_ends_its_connection(self):
        with self.client.open(self.client.url("/big")) as answer:
            answer.read(10)
        self.assertEqual(self.client.get("/a"), [1])
        self.assertEqual(len(self.connections), 2)

    def test_led_elsewhere_it_follows(self):
        self.assertEqual(self.client.get("/moved"), [1])

    def test_threads_each_have_their_own(self):
        found = []
        threads = [threading.Thread(target=lambda: found.append(self.client.get("/a"))) for _ in range(12)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5)
        self.assertEqual(found, [[1]] * 12)
        self.assertLessEqual(len(self.client._connections.idle), connections.IDLE)


class ClientAgainstServer(unittest.TestCase):
    def setUp(self):
        self.stub = StubServer({
            ("GET", "/api/history"): (200, [{"id": 3}]),
            ("PUT", "/api/history/3/progress"): (204, b""),
            ("GET", "/api/channels"): (401, "Log in first"),
            ("GET", "/api/logs"): (403, "Forbidden"),
            ("POST", "/api/auth/device/token"): (400, {"error": "authorization_pending"}),
            ("GET", "/api/history/3/subtitles.vtt"): (200, b"WEBVTT\n"),
        })
        self.addCleanup(self.stub.close)
        self.client = api.Client(self.stub.base + "/", token="tok en", user_agent="Kodeck/test")

    def test_sends_the_token_and_the_query(self):
        self.assertEqual(self.client.get("/history", limit=50, before=None, q=""), [{"id": 3}])
        method, path, headers, _ = self.stub.requests[-1]
        self.assertEqual((method, path), ("GET", "/api/history?limit=50"))
        self.assertEqual(headers["Authorization"], "Bearer tok en")
        self.assertEqual(headers["User-Agent"], "Kodeck/test")

    def test_sends_json_and_takes_an_empty_answer(self):
        self.assertIsNone(self.client.put("/history/3/progress", {"position": 12.5}))
        _, _, headers, body = self.stub.requests[-1]
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(json.loads(body), {"position": 12.5})

    def test_reads_raw_bytes(self):
        self.assertEqual(self.client.request("GET", "/history/3/subtitles.vtt", raw=True), b"WEBVTT\n")

    def test_tells_401_and_403_apart(self):
        with self.assertRaises(api.Unauthorized) as e:
            self.client.get("/channels")
        self.assertEqual(e.exception.message, "Log in first")
        with self.assertRaises(api.Forbidden):
            self.client.get("/logs")

    def test_keeps_a_json_error_body(self):
        with self.assertRaises(api.ApiError) as e:
            self.client.post("/auth/device/token", {"device_code": "x"})
        self.assertEqual((e.exception.status, e.exception.body), (400, {"error": "authorization_pending"}))

    def test_an_answer_that_isnt_json(self):
        # a proxy's login page, say
        self.stub.routes[("GET", "/api/history")] = (200, "<html>Sign in</html>")
        with self.assertRaises(api.ApiError) as e:
            self.client.get("/history")
        self.assertIn("no JSON", e.exception.message)

    def test_reads_gzip(self):
        import gzip
        self.stub.routes[("GET", "/api/history")] = (200, gzip.compress(b'[{"id": 4}]'))
        self.stub.headers[("GET", "/api/history")] = {"Content-Encoding": "gzip"}
        self.assertEqual(self.client.get("/history"), [{"id": 4}])
        self.assertEqual(self.stub.requests[-1][2]["Accept-Encoding"], "gzip")

    def test_no_answer_fills_the_memory(self):
        """What stands in for Tapedeck at a wrong address, or between, could send any amount, or a little that unpacks
        to gigabytes."""
        self.stub.routes[("GET", "/api/a")] = (200, b"x" * 5000)
        self.stub.routes[("GET", "/api/packed")] = (200, gzip.compress(b"x" * 5000))
        self.stub.headers[("GET", "/api/packed")] = {"Content-Encoding": "gzip"}
        for most, fits in ((5000, True), (4999, False)):
            with mock.patch.object(api, "LARGEST", most):
                for path in ("/a", "/packed"):
                    if fits:
                        self.assertEqual(self.client.request("GET", path, raw=True), b"x" * 5000)
                    else:
                        with self.assertRaises(Unreachable):
                            self.client.request("GET", path, raw=True)

    def test_an_answer_that_doesnt_tell_its_length_is_no_exception(self):
        class Endless(io.BytesIO):
            headers = {}
        with mock.patch.object(api, "LARGEST", 5000):
            self.assertEqual(api.whole(Endless(b"x" * 5000), api.LARGEST), b"x" * 5000)
            with self.assertRaises(Unreachable):
                api.whole(Endless(b"x" * 5001), api.LARGEST)

    def test_a_packed_answer_that_breaks_off_isnt_taken_for_whole(self):
        self.stub.routes[("GET", "/api/packed")] = (200, gzip.compress(bytes(range(256)) * 40)[:-20])
        self.stub.headers[("GET", "/api/packed")] = {"Content-Encoding": "gzip"}
        with self.assertRaises(Unreachable):
            self.client.request("GET", "/packed", raw=True)

    def test_the_token_stays_with_its_host(self):
        other = StubServer({("GET", "/elsewhere"): (200, {"ok": True})})
        self.addCleanup(other.close)
        self.stub.routes[("GET", "/api/history")] = (302, b"")
        self.stub.headers[("GET", "/api/history")] = {"Location": other.base + "/elsewhere"}
        self.stub.routes[("GET", "/api/continue")] = (302, b"")
        self.stub.headers[("GET", "/api/continue")] = {"Location": self.stub.base + "/api/channels2"}
        self.stub.routes[("GET", "/api/channels2")] = (200, [])
        self.assertEqual(self.client.get("/history"), {"ok": True})
        self.assertNotIn("Authorization", other.requests[-1][2])  # redirected to another host: without the token
        self.assertEqual(self.client.get("/continue"), [])
        self.assertEqual(self.stub.requests[-1][2]["Authorization"], "Bearer tok en")  # the same host: with it

    def test_the_token_isnt_sent_from_https_to_http(self):
        for start, end, kept in (
            ("https://deck/api/x", "http://deck/api/x", False), ("http://deck/api/x", "https://deck/api/x", True),
            ("https://deck/api/x", "https://deck:8443/api/x", False), ("https://deck/api/x", "https://deck:443/y", True),
            ("https://deck/api/x", "https://DECK/y", True), ("https://deck/api/x", "https://deck.evil/y", False),
        ):
            request = Request(start, headers={"Authorization": "Bearer tok"})
            new = SameHostRedirect().redirect_request(request, None, 302, "Found", {}, end)
            self.assertEqual(new.has_header("Authorization"), kept, (start, end))

    def test_a_broken_answer_is_unreachable(self):
        broken = bytearray(gzip.compress(b"x" * 5000))
        broken[12] ^= 0xFF
        broken[14] ^= 0xFF
        self.stub.routes[("GET", "/api/gz")] = (200, bytes(broken))
        self.stub.headers[("GET", "/api/gz")] = {"Content-Encoding": "gzip"}
        with self.assertRaises(Unreachable):
            self.client.get("/gz")

    def test_an_error_whose_text_breaks_off_is_still_that_error(self):
        server = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(server.close)

        def serve():
            connection, _ = server.accept()
            connection.recv(4096)
            connection.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 500\r\nConnection: close\r\n\r\nshort")
            connection.close()
        threading.Thread(target=serve, daemon=True).start()
        with self.assertRaises(ApiError) as caught:
            Client("http://127.0.0.1:%d" % server.getsockname()[1]).get("/x")
        self.assertEqual(caught.exception.status, 502)

    def test_no_server_is_unreachable(self):
        self.stub.close()
        with self.assertRaises(api.Unreachable):
            self.client.get("/history")


if __name__ == "__main__":
    unittest.main()
