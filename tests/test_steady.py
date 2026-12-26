import os
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from kodeck import steady
from kodeck.api import ApiError, Client

FILE = os.urandom(300000)


class Server:
    """Gives a file in ranges, but ends every answer after `breaks` bytes, as a proxy in trouble does."""

    def __init__(self):
        self.breaks, self.version, self.ranges, self.status = None, '"one"', [], 206
        self.header_delay = self.body_delay = 0
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                asked = self.headers.get("Range")
                server.ranges.append(asked)
                if len(server.ranges) > 1:
                    time.sleep(server.header_delay)
                if server.status >= 400:
                    self.send_error(server.status)
                    return
                first, _, last = (asked or "bytes=0-")[len("bytes="):].partition("-")
                start, end = int(first), int(last or len(FILE) - 1)
                if server.status == 200:
                    start, end = 0, len(FILE) - 1
                self.send_response(206 if asked and server.status == 206 else 200)
                if asked and server.status == 206:
                    self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, len(FILE)))
                self.send_header("Content-Length", str(end - start + 1))
                self.send_header("ETag", server.version)
                self.end_headers()
                data = FILE[start:end + 1]
                if len(server.ranges) > 1:
                    time.sleep(server.body_delay)
                self.wfile.write(data if server.breaks is None else data[:server.breaks])

            def log_message(self, *args):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class SteadyTest(unittest.TestCase):
    def setUp(self):
        self.server = Server()
        self.addCleanup(self.server.close)
        self.client, self.notes = Client(self.server.base, "tok"), []
        self.source = steady.Source(self.client.open, self.notes.append)
        self.address = self.client.url("/history/7/media")

    def read(self, asked_range=None, each=lambda: None):
        got = b""
        with self.source.open(self.address, asked_range) as reading:
            while True:
                data = reading.read1(1 << 16)
                if not data:
                    return got
                got += data
                each()

    def test_a_whole_answer_is_read_as_it_is(self):
        self.assertEqual(self.read("bytes=1000-"), FILE[1000:])
        self.assertEqual(self.read(), FILE)
        self.assertEqual((self.server.ranges, self.notes), (["bytes=1000-", None], []))

    def test_one_that_breaks_off_goes_on_from_there(self):
        self.server.breaks = 70000
        self.assertEqual(self.read("bytes=1000-"), FILE[1000:])
        self.assertEqual(self.server.ranges[:3], ["bytes=1000-", "bytes=71000-299999", "bytes=141000-299999"])
        self.assertIn("/history/7/media broke off after 0.1 of 0.3 MB", self.notes[0])
        self.assertNotIn(self.server.base, self.notes[0])  # the log is for others too
        self.server.ranges.clear()
        self.assertEqual(self.read("bytes=5-200004"), FILE[5:200005])  # a part ends where it was to end
        self.assertEqual(self.server.ranges[-1], "bytes=140005-200004")

    def test_one_that_always_breaks_off_is_noted_now_and_then_only(self):
        self.server.breaks = 3000
        self.assertEqual(self.read("bytes=0-"), FILE)
        self.assertEqual(len(self.server.ranges), 100)
        self.assertLess(len(self.notes), 9)

    def test_without_a_byte_more_it_is_given_up(self):
        self.addCleanup(setattr, steady, "PATIENCE", steady.PATIENCE)
        steady.PATIENCE = 0.8
        self.server.breaks = 0
        began = time.monotonic()
        self.assertEqual(self.read("bytes=0-"), b"")
        self.assertLess(time.monotonic() - began, 3)
        self.assertLessEqual(len(self.server.ranges), 3)  # initial request, retries at 0 and 0.5 but not 1.5
        self.assertIn("given up", self.notes[-1])

    def test_a_server_away_for_a_moment_is_waited_for(self):
        self.server.breaks = 100000

        def away():
            if self.server.status == 206:
                self.server.status = 503
                threading.Timer(0.7, setattr, (self.server, "status", 206)).start()
        self.assertEqual(self.read("bytes=0-", away), FILE)

    def test_retry_deadline_includes_waiting_for_headers_and_first_byte(self):
        self.addCleanup(setattr, steady, "PATIENCE", steady.PATIENCE)
        steady.PATIENCE = 0.5
        self.server.breaks = 0
        self.server.header_delay = self.server.body_delay = 0.4
        began = time.monotonic()
        self.assertEqual(self.read(), b"")
        self.assertLess(time.monotonic() - began, 0.75)
        self.assertEqual(len(self.server.ranges), 2)

    def test_a_break_after_a_long_pause_goes_on_too(self):
        # Kodi paused, and the proxy ended the answer nobody read meanwhile
        self.addCleanup(setattr, steady, "PATIENCE", steady.PATIENCE)
        steady.PATIENCE = 0.4
        self.server.breaks = 100000
        self.assertEqual(self.read("bytes=0-", lambda: time.sleep(0.5)), FILE)

    def test_another_file_by_then_isnt_mixed_in(self):
        self.server.breaks = 100000
        got = self.read("bytes=0-", lambda: setattr(self.server, "version", '"two"'))
        self.assertEqual(got, FILE[:100000])
        self.server.version = '"one"'
        self.assertEqual(self.read("bytes=0-", lambda: setattr(self.server, "status", 200)), FILE[:100000])  # nor a whole one

    def test_a_refusal_is_no_break(self):
        self.server.status = 404
        with self.assertRaises(ApiError):
            self.read("bytes=0-")
        self.assertEqual(len(self.server.ranges), 1)

    def test_at_the_services_end_nothing_is_waited_for(self):
        self.server.breaks = 0
        self.source.stop()
        began = time.monotonic()
        self.assertEqual(self.read("bytes=0-"), b"")
        self.assertLess(time.monotonic() - began, 0.5)


if __name__ == "__main__":
    unittest.main()
