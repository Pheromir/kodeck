import os
import tempfile
import threading
import time
import unittest
from unittest import mock

from . import kodi_stubs

kodi_stubs.install()

from kodeck import files, pictures  # noqa: E402
from kodeck.api import Client  # noqa: E402

from .stub_server import StubServer  # noqa: E402

JPEG = b"\xff\xd8\xff\xe0 a picture"
PNG = b"\x89PNG\r\n\x1a\n a picture"


def wait_for(condition, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.01)
    return False


class PicturesTest(unittest.TestCase):
    def setUp(self):
        self.stub = StubServer({
            ("GET", "/api/history/1/thumbnail"): (200, JPEG),
            ("GET", "/api/channels/vexa/avatar"): (200, PNG),
            ("GET", "/api/history/2/thumbnail"): (200, b"<html>log in</html>"),
        })
        self.addCleanup(self.stub.close)
        self.client = Client(self.stub.base, "tok", user_agent=None)
        self.folder = os.path.join(tempfile.mkdtemp(prefix="kodeck-pictures-"), "pictures")
        self.pictures = pictures.Pictures(self.folder)
        self.addCleanup(self.pictures.stop)
        self.address = self.client.url("/history/1/thumbnail", v=5)

    def test_fetched_once_with_the_token_and_then_a_local_file(self):
        put = []
        self.pictures.show(self.client, self.address, put.append)
        self.assertTrue(wait_for(lambda: put))
        self.assertTrue(put[0].startswith(self.folder) and put[0].endswith(".jpg"))
        with open(put[0], "rb") as f:
            self.assertEqual(f.read(), JPEG)
        self.assertEqual(self.stub.requests[0][2]["Authorization"], "Bearer tok")
        self.pictures.show(self.client, self.address, put.append)  # here: at once
        self.assertEqual(put[1], put[0])
        self.assertEqual(len(self.stub.requests), 1)

    def test_a_picture_wanted_twice_is_fetched_and_written_once(self):
        """The home page has a recording in two of its rows. On Windows, Kodi can't read a file that is just being
        written a second time."""
        written, write = [], files.write

        def slow(handler):
            time.sleep(0.2)
            return 200, JPEG

        self.stub.routes[("GET", "/api/history/1/thumbnail")] = slow
        put = []
        with mock.patch.object(files, "write", lambda path, data: (written.append(path), write(path, data))):
            for _ in range(3):
                self.pictures.show(self.client, self.address, put.append)
            self.assertTrue(wait_for(lambda: len(put) == 3))
        self.assertEqual((len(set(put)), len(written), len(self.stub.requests)), (1, 1, 1))

    def test_one_that_cant_be_had_is_no_ones_and_asked_for_again(self):
        def slow(handler):
            time.sleep(0.2)
            return 500, "busy"

        self.stub.routes[("GET", "/api/history/1/thumbnail")] = slow
        found = []
        threads = [threading.Thread(target=lambda: found.append(self.pictures.fetch(self.client, self.address)))
                   for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(3)
        self.assertEqual((found, len(self.stub.requests)), ([None, None], 1))
        self.stub.routes[("GET", "/api/history/1/thumbnail")] = (200, JPEG)
        self.assertTrue(self.pictures.fetch(self.client, self.address))

    def test_a_platforms_picture_is_a_local_file_as_well(self):
        """Kodi's database would tell whose pictures were looked at."""
        put, asked = [], []
        with mock.patch.object(pictures.public, "fetch", lambda address, *rest: asked.append(address) or PNG):
            self.pictures.show(self.client, "https://cdn.example/p.png", put.append)
            self.assertTrue(wait_for(lambda: put))
        self.assertTrue(put[0].startswith(self.folder) and put[0].endswith(".png"))
        self.assertEqual(asked, ["https://cdn.example/p.png"])
        self.assertEqual(self.pictures.here(self.client, "https://cdn.example/p.png"), put[0])
        self.assertEqual(self.stub.requests, [])  # and Tapedeck has nothing to do with it

    def test_what_isnt_tapedecks_is_asked_over_https_only(self):
        self.assertIsNone(self.pictures.fetch(self.client, "http://192.168.0.1/p.png"))
        self.assertIsNone(self.pictures.fetch(self.client, self.client.base + "extra/p.png"))  # begins like Tapedeck's
        self.assertEqual(self.stub.requests, [])

    def test_a_sound_isnt_a_picture_though_it_begins_like_one(self):
        self.assertEqual(files.extension(b"RIFF\x24\x08\x00\x00WEBPVP8 "), ".webp")
        self.assertIsNone(files.extension(b"RIFF\x24\x08\x00\x00WAVEfmt "))

    def test_the_same_path_of_another_server_is_another_picture(self):
        self.pictures.fetch(self.client, self.address)
        self.assertIsNone(self.pictures.here(Client("http://other"), "http://other/api/history/1/thumbnail?v=5"))

    def test_what_is_no_picture_isnt_kept(self):
        address = self.client.url("/history/2/thumbnail")
        self.assertIsNone(self.pictures.fetch(self.client, address))
        self.assertIsNone(self.pictures.fetch(self.client, self.client.url("/history/3/thumbnail")))
        self.assertIsNone(self.pictures.here(self.client, address))

    def test_all_of_a_list_within_a_time(self):
        def slow(handler):
            time.sleep(1.5)
            return 200, JPEG
        self.stub.routes[("GET", "/api/history/9/thumbnail")] = slow
        late = self.client.url("/history/9/thumbnail")
        began = time.monotonic()
        found = self.pictures.fetch_all(self.client, [self.address, late, None], within=0.5)
        self.assertLess(time.monotonic() - began, 1.2)
        self.assertTrue(found[self.address].endswith(".jpg"))
        self.assertNotIn(late, found)

    def test_a_page_left_drops_what_it_still_wanted(self):
        def slow(handler):
            time.sleep(0.2)
            return 200, JPEG
        for n in range(20, 60):
            self.stub.routes[("GET", "/api/history/%d/thumbnail" % n)] = slow
        put, lasting = [], []
        for n in range(20, 59):
            self.pictures.show(self.client, self.client.url("/history/%d/thumbnail" % n), put.append)
        self.pictures.show(self.client, self.client.url("/history/59/thumbnail"), lasting.append, lasting=True)
        self.pictures.drop()
        self.assertTrue(wait_for(lambda: lasting))
        time.sleep(0.4)
        self.assertLess(len(self.stub.requests), 10)

    def test_after_the_end_no_thread_begins(self):
        # a page still being loaded as its window closed asked for one: its thread never ended, nor did Kodi
        before = threading.active_count()
        self.pictures.stop()
        self.pictures.show(self.client, self.address, lambda path: None)
        time.sleep(0.1)
        self.assertEqual((threading.active_count(), self.stub.requests), (before, []))

    def test_a_picture_that_cant_be_put_doesnt_end_the_others(self):
        def broken(path):
            raise RuntimeError("the window is gone")
        put = []
        for n in range(pictures.THREADS + 1):
            self.stub.routes[("GET", "/api/history/%d/thumbnail" % (50 + n))] = (200, JPEG)
            self.pictures.show(self.client, self.client.url("/history/%d/thumbnail" % (50 + n)), broken)
        self.pictures.show(self.client, self.client.url("/channels/vexa/avatar"), put.append)
        self.assertTrue(wait_for(lambda: put))


class FilesTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="kodeck-files-")

    def test_what_nobody_used_goes(self):
        old, new = os.path.join(self.folder, "7.vtt"), os.path.join(self.folder, "8.vtt")
        for path in (old, new):
            files.write(path, b"WEBVTT")
        os.utime(old, (time.time() - 2 * files.DAY,) * 2)
        os.mkdir(os.path.join(self.folder, "emotes"))
        files.tidy(self.folder, files.DAY)
        self.assertEqual(sorted(os.listdir(self.folder)), ["8.vtt", "emotes"])
        files.tidy(os.path.join(self.folder, "none"), files.DAY)  # nothing there: nothing to do

    def test_written_whole(self):
        path = os.path.join(self.folder, "new", "a.txt")
        files.write(path, b"one")
        files.write(path, b"two")
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"two")
        self.assertEqual(os.listdir(os.path.dirname(path)), ["a.txt"])


if __name__ == "__main__":
    unittest.main()
