import os
import socket
import struct
import tempfile
import threading
import time
import unittest
from http.client import IncompleteRead
from urllib.request import Request, urlopen

from kodeck import heads, localserver, steady
from kodeck.api import Client

from .stub_server import StubServer, refused


def box(kind, size):
    return struct.pack(">I4s", size, kind) + bytes(size - 8)


INDEX = 3 << 20
MP4 = box(b"ftyp", 32) + box(b"moov", INDEX) + struct.pack(">I4sQ", 1, b"mdat", 5 << 20) + os.urandom((5 << 20) - 16)
SIZE = 32 + INDEX + heads.MORE


def wait_for(condition, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.01)
    return False


class IndexEnd(unittest.TestCase):
    def test_where_the_index_ends(self):
        self.assertEqual(heads.index_end(MP4[:100]), 32 + INDEX)
        self.assertIsNone(heads.index_end(MP4[:20]))  # too little to tell
        self.assertEqual(heads.index_end(box(b"ftyp", 32) + box(b"mdat", 64)), 0)  # the data first
        self.assertEqual(heads.index_end(box(b"ftyp", 32) + struct.pack(">I4sQ", 1, b"moov", 1 << 33)), 32 + (1 << 33))
        self.assertEqual(heads.index_end(b"<html>" * 10), 0)


class HeadsTest(unittest.TestCase):
    def setUp(self):
        self.file, self.version, self.slow = MP4, '"one"', 0
        test = self

        def media(handler):
            asked = handler.headers.get("Range")
            start, end = 0, len(test.file) - 1
            if asked:
                first, last = asked[len("bytes="):].split("-")
                start, end = int(first), int(last or end)
            handler.own = {
                "Content-Type": "video/mp4", "ETag": test.version,
                **({"Content-Range": "bytes %d-%d/%d" % (start, end, len(test.file))} if asked else {})}
            time.sleep(test.slow)
            return 206 if asked else 200, test.file[start:end + 1]
        self.stub = StubServer({("GET", "/api/history/%d/media" % n): media for n in range(1, 9)})
        self.addCleanup(self.stub.close)
        self.folder = os.path.join(tempfile.mkdtemp(prefix="kodeck-heads-"), "heads")
        self.client = Client(self.stub.base, "tok", user_agent="Kodeck")
        self.open_service()

    def open_service(self):
        self.heads = heads.Heads(self.folder, self.client.open)
        self.proxy = localserver.Proxy(None, lambda n: self.client.url("/history/%d/" % n), self.client.open, heads=self.heads)
        self.addCleanup(self.proxy.close)

    def address(self, number=1):
        return self.client.url("/history/%d/media" % number)

    def ask(self, number=1, start=None):
        headers = {} if start is None else {"Range": "bytes=%d-" % start}
        with urlopen(Request("%s/media/%d.mp4" % (self.proxy.address, number), headers=headers), timeout=10) as answer:
            return answer.status, answer.headers, answer.read()

    def prepared(self, number=1):
        urlopen("%s/ahead/%d.mp4" % (self.proxy.address, number), timeout=5).close()
        self.assertTrue(wait_for(lambda: self.heads.get(self.address(number)).over))
        self.stub.requests.clear()

    def ranges(self):
        return [r[2].get("Range") for r in self.stub.requests]

    def test_prepared_kodi_gets_the_beginning_from_the_disk(self):
        self.prepared()
        self.assertEqual(os.path.getsize(self.heads.get(self.address()).path), SIZE)
        status, headers, data = self.ask(start=0)
        self.assertEqual((status, headers["Content-Range"], headers["Content-Length"], headers["Content-Type"]),
                         (206, "bytes 0-%d/%d" % (len(MP4) - 1, len(MP4)), str(len(MP4)), "video/mp4"))
        self.assertEqual(data, MP4)
        self.assertEqual(self.ranges(), ["bytes=%d-" % SIZE])  # only the rest is asked for
        self.assertEqual(self.ask()[0::2], (200, MP4))
        self.assertEqual(self.ask(start=1000)[2], MP4[1000:])
        self.assertEqual(self.ask(start=SIZE + 5)[2], MP4[SIZE + 5:])

    def test_played_without_its_page_it_comes_as_it_is_fetched_and_is_kept(self):
        self.assertEqual(self.ask(start=0)[2], MP4)
        self.stub.requests.clear()
        self.assertEqual(self.ask(start=0)[2], MP4)
        self.assertEqual(self.ranges(), ["bytes=%d-" % SIZE])

    def test_another_kodi_finds_it(self):
        self.prepared()
        self.proxy.close()
        self.open_service()
        self.assertEqual(self.ask(start=0)[2], MP4)
        self.assertEqual(self.ranges(), ["bytes=%d-" % SIZE])

    def test_a_file_made_anew_isnt_mixed_with_the_old_one(self):
        self.prepared()
        self.file, self.version = box(b"ftyp", 32) + box(b"moov", INDEX) + box(b"mdat", 3 << 20), '"two"'
        self.assertEqual(self.ask(start=0)[2], self.file)
        self.assertEqual(self.ask(start=0)[2], self.file)
        self.assertEqual(self.ranges()[-1], "bytes=%d-" % SIZE)  # and the new one's beginning is kept now

    def test_one_that_went_from_the_disk_comes_from_tapedeck(self):
        # tidied away, or Kodi's temp folder emptied: the video was promised, and nothing of it came until Kodi started anew
        self.prepared()
        for name in os.listdir(self.folder):
            os.remove(os.path.join(self.folder, name))
        self.assertEqual(self.ask(start=0)[2], MP4)
        self.assertEqual(self.ask(start=1000)[2], MP4[1000:])
        self.assertTrue(wait_for(lambda: len(os.listdir(self.folder)) == 2))  # and it is kept again

    def test_what_nobody_used_for_long_goes_from_disk_and_mind(self):
        self.prepared(1)
        self.prepared(2)
        old = self.heads.get(self.address(1))
        then = time.time() - 40 * 86400
        os.utime(old.path + ".json", (then, then))
        self.heads.forget_old(30 * 86400)
        self.assertEqual((self.heads.get(self.address(1)), os.path.exists(old.path)), (None, False))
        self.assertIsNotNone(self.heads.get(self.address(2)))

    def test_one_in_use_isnt_old(self):
        self.prepared()
        head = self.heads.get(self.address())
        then = time.time() - 40 * 86400
        os.utime(head.path + ".json", (then, then))
        self.ask(start=0)
        self.heads.forget_old(30 * 86400)
        self.assertIsNotNone(self.heads.get(self.address()))

    def test_the_one_used_last_stays_longest_after_a_start_too(self):
        for number in (1, 2, 3, 4):
            self.prepared(number)
            path = self.heads.get(self.address(number)).path + ".json"
            then = time.time() - (10 - number) * 86400
            os.utime(path, (then, then))
        self.ask(1, start=0)  # the oldest is watched again
        self.proxy.close()
        self.open_service()
        self.prepared(5)
        self.assertTrue(wait_for(lambda: self.heads.get(self.address(2)) is None))
        self.assertIsNotNone(self.heads.get(self.address(1)))

    def test_what_a_kodi_that_ended_left_unfinished_goes(self):
        self.prepared()
        self.proxy.close()
        with open(os.path.join(self.folder, "half-fetched"), "wb") as f:
            f.write(b"x")
        self.open_service()
        self.assertEqual(len(os.listdir(self.folder)), 2)
        self.assertIsNotNone(self.heads.get(self.address()))

    def test_a_beginning_that_breaks_off_is_no_reason_to_stop(self):
        whole = self.stub.routes[("GET", "/api/history/1/media")]

        def broken(handler):
            status, data = whole(handler)
            handler.send_response(status)
            for name, value in handler.own.items():
                handler.send_header(name, value)
            handler.send_header("Content-Length", str(len(data)))
            handler.end_headers()
            handler.wfile.write(data[:700000])
            handler.wfile.flush()
            handler.connection.shutdown(socket.SHUT_RDWR)
            return 200, b""
        self.stub.routes[("GET", "/api/history/1/media")] = broken
        notes = []
        source = steady.Source(self.client.open, notes.append)
        self.addCleanup(source.stop)
        self.proxy.close()
        self.heads = heads.Heads(self.folder, source.open)
        self.proxy = localserver.Proxy(None, lambda n: self.client.url("/history/%d/" % n), source.open, heads=self.heads)
        self.addCleanup(self.proxy.close)
        self.assertEqual(self.ask(start=0)[2], MP4)
        self.assertTrue(notes)
        # nor where only the beginning's own fetching ends early
        self.heads.open = self.client.open
        self.heads.drop(self.address(), self.heads.get(self.address()))
        self.assertEqual(self.ask(start=0)[2], MP4)

    def test_a_rest_from_elsewhere_isnt_put_after_the_beginning(self):
        """A proxy before Tapedeck may give the whole file where a part of it was asked for."""
        part = self.stub.routes[("GET", "/api/history/1/media")]
        whole_for = [SIZE]

        def careless(handler):
            status, data = part(handler)
            if handler.headers.get("Range") in ["bytes=%d-" % at for at in whole_for]:
                del handler.own["Content-Range"]
                return 200, self.file
            return status, data
        self.stub.routes[("GET", "/api/history/1/media")] = careless
        self.prepared()
        self.assertEqual(self.ask(start=0)[2], MP4)
        # nor after a beginning whose fetching ended early: Kodi asks again from where the answer ends
        self.prepared()
        head = self.heads.get(self.address())
        head.note(here=700000)
        whole_for[:] = [700000]
        with self.assertRaises(IncompleteRead) as cut:
            self.ask(start=1)
        self.assertEqual(cut.exception.partial, MP4[1:700000])

    def test_why_one_couldnt_be_fetched_is_told(self):
        told = []
        self.heads.note = told.append
        self.stub.close()
        head = self.heads.prepare(self.address())
        self.assertTrue(wait_for(lambda: head.over))
        self.assertEqual(len(told), 1)
        self.assertIn("Unreachable", told[0])

    def test_one_with_its_data_first_is_passed_on(self):
        self.file = box(b"ftyp", 32) + box(b"mdat", 1 << 20) + box(b"moov", 4096)
        self.assertEqual(self.ask(start=0)[2], self.file)
        self.assertEqual(os.listdir(self.folder), [])

    def test_a_small_file_is_whole_in_it(self):
        self.file = box(b"ftyp", 32) + box(b"moov", 4096) + box(b"mdat", 5000)
        self.prepared()
        self.assertEqual(self.ask(start=0)[2], self.file)

    def test_tapedeck_going_away_ends_the_answer(self):
        self.prepared()
        self.stub.close()
        self.assertEqual(refused(urlopen, "%s/media/1.mp4" % self.proxy.address, timeout=10), 502)

    def test_only_the_last_few_are_kept(self):
        for number in range(1, 8):
            self.prepared(number)
        self.assertTrue(wait_for(lambda: len([n for n in os.listdir(self.folder) if n.endswith(".json")]) == heads.KEEP))
        self.assertIsNone(self.heads.get(self.address(1)))
        self.assertIsNotNone(self.heads.get(self.address(7)))

    def test_a_page_left_gives_way_to_the_next(self):
        head = self.heads.prepare(self.address(1))
        head.note(size=SIZE, total=len(MP4))
        self.heads.prepare(self.address(2))
        self.assertTrue(head.over)

    def test_after_the_end_nothing_is_begun(self):
        self.heads.close()
        self.assertIsNone(self.heads.prepare(self.address()))
        self.assertFalse([t for t in threading.enumerate() if "fetch" in t.name])


if __name__ == "__main__":
    unittest.main()
