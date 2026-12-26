import socket
import unittest
from http.client import IncompleteRead
from urllib.parse import urljoin
from urllib.request import Request, urlopen

from kodeck import localserver
from kodeck.api import Client

from .stub_server import refused, served, StubServer

PLAYLIST = """#EXTM3U
#EXT-X-VERSION:9
#EXT-X-PLAYLIST-TYPE:EVENT
#EXT-X-TARGETDURATION:6
#EXT-X-SERVER-CONTROL:CAN-BLOCK-RELOAD=YES,PART-HOLD-BACK=2
#EXT-X-PART-INF:PART-TARGET=0.3
#EXTINF:6.000,
segments/p1/seg00000.ts
#EXTINF:4.000,
segments/p1/seg00001.ts
#EXT-X-DISCONTINUITY
#EXTINF:6.000,
segments/p2/seg00000.ts
#EXT-X-PART:DURATION=0.300,URI="segments/p2/seg00001.ts",BYTERANGE="100@0",INDEPENDENT=YES
"""
BASE = "https://tapedeck.example/api/history/7/"
LOCAL = "http://127.0.0.1:1/s/segment/7/"


class RewriteTest(unittest.TestCase):
    def test_live(self):
        text, last_part = localserver.rewrite(PLAYLIST, BASE, LOCAL, "live")
        self.assertEqual(last_part, 10.0)
        for gone in ("PLAYLIST-TYPE", "SERVER-CONTROL", "PART-INF", "EXT-X-PART:", "DISCONTINUITY", "ENDLIST"):
            self.assertNotIn(gone, text)
        self.assertIn(LOCAL + "segments/p1/seg00000.ts\n", text)
        self.assertIn(LOCAL + "segments/p2/seg00000.ts\n", text)
        self.assertEqual(text.count("#EXTINF"), 3)

    def test_snapshot(self):
        text, last_part = localserver.rewrite(PLAYLIST, BASE, LOCAL, "snapshot")
        self.assertEqual(last_part, 10.0)
        self.assertIn("#EXT-X-DISCONTINUITY\n", text)
        self.assertTrue(text.endswith("#EXT-X-ENDLIST\n"))
        self.assertNotIn("PLAYLIST-TYPE", text)

    def test_addresses_inside_a_line(self):
        # an fMP4 recording's first bytes, and an address that is whole already
        text = '#EXT-X-MAP:URI="init.mp4",BYTERANGE="9@0"\n#EXT-X-KEY:METHOD=NONE\n#EXTINF:2,\nhttps://deck/api/history/7/1.ts\n'
        self.assertEqual(localserver.rewrite(text, "https://deck/api/history/7/", LOCAL, "live")[0].splitlines(), [
            '#EXT-X-MAP:URI="http://127.0.0.1:1/s/segment/7/init.mp4",BYTERANGE="9@0"', "#EXT-X-KEY:METHOD=NONE", "#EXTINF:2,",
            LOCAL + "1.ts"])

    def test_nothing_leads_kodi_elsewhere(self):
        for address in ("https://cdn.example/1.ts", "//cdn.example/1.ts", "http://192.168.0.1/1.ts", "/api/history/8/1.ts"):
            with self.assertRaises(ValueError, msg=address):
                localserver.rewrite("#EXTINF:2,\n%s\n" % address, BASE, LOCAL, "live")
            with self.assertRaises(ValueError, msg=address):
                localserver.rewrite('#EXT-X-MAP:URI="%s"\n' % address, BASE, LOCAL, "live")

    def test_as_tapedeck_has_it_for_kodis_own_reader(self):
        text, _ = localserver.rewrite(PLAYLIST, BASE, LOCAL, "stream")
        self.assertIn("#EXT-X-PLAYLIST-TYPE:EVENT\n", text)
        self.assertIn("#EXT-X-DISCONTINUITY\n", text)
        self.assertIn(LOCAL + "segments/p2/seg00000.ts\n", text)
        self.assertNotIn("ENDLIST", text)

    def test_addresses_of_every_kind(self):
        # most are a name below the playlist, which is quick to put; the others too, where they lead there
        for address in ("a.ts", "segments/p1/seg1.ts?v=2", "./a.ts", "../7/a.ts", "../8/a.ts", "/api/history/7/a.ts", "/other.ts",
                        "//cdn.example/a.ts", "?part=1", "a/../b.ts", "a/./b.ts", "a//b.ts", "a/", "ä.ts", "https://cdn.example/a.ts", BASE + "a.ts", "a:b.ts"):
            whole = urljoin(BASE, address)
            playlist = "#EXTINF:2,\n%s\n" % address
            if whole.startswith(BASE):
                self.assertEqual(localserver.rewrite(playlist, BASE, LOCAL, "live")[0].splitlines()[1], LOCAL + whole[len(BASE):])
            else:
                with self.assertRaises(ValueError, msg=address):
                    localserver.rewrite(playlist, BASE, LOCAL, "live")

    def test_an_ended_one_keeps_its_end_once(self):
        text, last_part = localserver.rewrite(PLAYLIST.replace("#EXT-X-DISCONTINUITY\n", "") + "#EXT-X-ENDLIST\n", BASE, LOCAL, "snapshot")
        self.assertEqual(text.count("#EXT-X-ENDLIST"), 1)
        self.assertEqual(last_part, 0.0)


class ProxyTest(unittest.TestCase):
    def setUp(self):
        self.fetched = []

        def fetch(history_id):
            self.fetched.append(history_id)
            if history_id == 9:
                raise OSError("Tapedeck is away")
            return PLAYLIST

        self.proxy = localserver.Proxy(fetch, lambda history_id: BASE, None)
        self.addCleanup(self.proxy.close)

    def test_serves_both_forms(self):
        with urlopen(served(self.proxy, "/live/7.m3u8")) as answer:
            live = answer.read().decode()
        with urlopen(served(self.proxy, "/snapshot/7.m3u8")) as answer:
            snapshot = answer.read().decode()
        self.assertNotIn("DISCONTINUITY", live)
        self.assertIn("ENDLIST", snapshot)
        self.assertEqual(self.proxy.last_part[7], 10.0)
        self.assertEqual(self.fetched, [7, 7])

    def test_head_answers_at_once(self):
        # Kodi asks when it saves what it knows of a played item
        with urlopen(Request(served(self.proxy, "/live/7.m3u8"), method="HEAD")) as answer:
            self.assertEqual(answer.status, 200)
        self.assertEqual(self.fetched, [])

    def test_length_and_stall(self):
        now = [100.0]
        self.proxy.clock = lambda: now[0]
        urlopen(served(self.proxy, "/live/7.m3u8")).read()
        self.assertEqual(self.proxy.length[7], 16.0)
        self.assertFalse(self.proxy.stalled(7, 20))
        now[0] = 130.0
        urlopen(served(self.proxy, "/live/7.m3u8")).read()  # the same: not grown
        self.assertTrue(self.proxy.stalled(7, 20))
        self.assertFalse(self.proxy.stalled(8, 20))  # one it never served
        self.proxy.ended.add(7)
        self.assertFalse(self.proxy.stalled(7, 20))  # it ended: Kodi ends playback itself

    def test_only_the_last_few_are_kept_in_mind(self):
        for history_id in range(20, 60):
            self.proxy.playlist("live", history_id)
        for known in (self.proxy.length, self.proxy.last_part, self.proxy.grown_at):
            self.assertEqual(list(known), list(range(60 - localserver.KEPT, 60)))
        self.proxy.fetch = lambda history_id: PLAYLIST + "#EXT-X-ENDLIST\n"
        for history_id in range(60, 100):
            self.proxy.playlist("live", history_id)
        self.assertEqual(self.proxy.ended, set(range(100 - localserver.KEPT, 100)))

    def test_errors(self):
        for path, status in (("/live/9.m3u8", 502), ("/other/7.m3u8", 404), ("/live/x.m3u8", 404)):
            self.assertEqual(refused(urlopen, served(self.proxy, path)), status)

    def test_only_with_the_secret(self):
        for address in ("http://127.0.0.1:%d/live/7.m3u8" % self.proxy.port,
                        "http://127.0.0.1:%d/wrong/live/7.m3u8" % self.proxy.port):
            for method in ("GET", "HEAD"):
                self.assertEqual(refused(urlopen, Request(address, method=method)), 404)
        self.assertEqual(self.fetched, [])

    def test_a_path_with_other_characters_is_not_found(self):
        with socket.create_connection(("127.0.0.1", self.proxy.port), timeout=5) as connection:
            connection.sendall(b"GET /\xe9\xe9/live/7.m3u8 HTTP/1.0\r\nHost: 127.0.0.1:%d\r\n\r\n" % self.proxy.port)
            self.assertIn(b" 404 ", connection.recv(200))

    def test_only_for_this_host(self):
        # a page elsewhere reaching 127.0.0.1 through a name of its own (DNS rebinding) names that host
        request = Request(served(self.proxy, "/live/7.m3u8"), headers={"Host": "evil.example:%d" % self.proxy.port})
        self.assertEqual(refused(urlopen, request), 404)
        self.assertEqual(self.fetched, [])


VIDEO = bytes(range(256)) * 4096  # a megabyte


class PassingOn(unittest.TestCase):
    """What Kodi plays comes through the service, which has the token: Kodi doesn't get to see it."""

    def setUp(self):
        self.breaks = 0

        def media(handler):
            asked = handler.headers.get("Range")
            start, end = 0, len(VIDEO) - 1
            if asked:
                first, last = asked[len("bytes="):].split("-")
                start, end = int(first), int(last or end)
                if start >= len(VIDEO):
                    return 416, "beyond its end"
            handler.own = {
                "Content-Type": "video/mp4", "Accept-Ranges": "bytes", "Set-Cookie": "session=1",
                **({"Content-Range": "bytes %d-%d/%d" % (start, end, len(VIDEO))} if asked else {})}
            return 206 if asked else 200, VIDEO[start:end + 1]

        self.stub = StubServer({
            ("GET", "/api/history/7/media"): media,
            ("GET", "/api/history/7/segments/p1/seg00000.ts"): (200, b"segment"),
            ("GET", "/api/history/8/media"): (401, "Log in first"),
            ("GET", "/api/auth/devices"): (200, "not for Kodi"),
        })
        self.addCleanup(self.stub.close)
        client = Client(self.stub.base, "tok", user_agent="Kodeck")
        self.proxy = localserver.Proxy(lambda history_id: PLAYLIST, lambda history_id: client.url("/history/%d/" % history_id),
                                       client.open)
        self.addCleanup(self.proxy.close)

    def ask(self, path, **headers):
        return urlopen(Request(served(self.proxy, path), headers=headers), timeout=5)

    def test_a_saved_recording_whole(self):
        with self.ask("/media/7.mp4") as answer:
            self.assertEqual(answer.read(), VIDEO)
            self.assertEqual((answer.status, answer.headers["Content-Length"], answer.headers["Content-Type"],
                              answer.headers["Accept-Ranges"]), (200, str(len(VIDEO)), "video/mp4", "bytes"))
            self.assertIsNone(answer.headers["Set-Cookie"])
        self.assertEqual(self.stub.requests[0][2]["Authorization"], "Bearer tok")

    def test_a_seek_asks_for_the_rest(self):
        with self.ask("/media/7.mp4", Range="bytes=1000000-") as answer:
            self.assertEqual((answer.status, answer.headers["Content-Range"]),
                             (206, "bytes 1000000-%d/%d" % (len(VIDEO) - 1, len(VIDEO))))
            self.assertEqual(answer.read(), VIDEO[1000000:])
        self.assertEqual(self.stub.requests[0][2]["Range"], "bytes=1000000-")

    def test_tapedecks_refusals_stay_what_they_are(self):
        for path, headers, status in (("/media/8.mp4", {}, 401), ("/media/9.mp4", {}, 404),
                                      ("/media/7.mp4", {"Range": "bytes=%d-" % len(VIDEO)}, 416)):
            self.assertEqual(refused(self.ask, path, **headers), status)

    def test_segments_come_the_same_way(self):
        with self.ask("/live/7.m3u8") as answer:
            address = next(line for line in answer.read().decode().splitlines() if not line.startswith("#"))
        self.assertTrue(address.startswith(served(self.proxy, "/segment/7/")))
        with urlopen(address, timeout=5) as answer:
            self.assertEqual(answer.read(), b"segment")
        self.assertEqual(self.stub.requests[-1][2]["Authorization"], "Bearer tok")

    def test_a_recordings_address_opens_no_other(self):
        """Kodi's remote interface tells where what plays comes from, until Kodi has played it once."""
        with self.ask("/live/7.m3u8") as answer:
            segment = next(line for line in answer.read().decode().splitlines() if not line.startswith("#"))
        for address in (served(self.proxy, "/media/7.mp4"), segment):
            self.assertNotIn(self.proxy.secret, address)
            for other in ("8", "70", "-7", "x"):
                self.assertEqual(refused(urlopen, address.replace("/7", "/" + other), timeout=5), 404)
        self.assertEqual(self.stub.requests, [])

    def test_nothing_but_the_recordings_own_files(self):
        for path in ("/segment/7/%252e%252e/%252e%252e/auth/devices", "/segment/7/a%2525/b.ts",  # a proxy may decode once more
                     "/segment/7/../../auth/devices", "/segment/7/..%2f..%2fauth/devices", "/segment/7/%2e%2e/%2e%2e/auth/devices",
                     "/segment/7/", "/segment/7/a//b", "/segment/7/..%5c..%5cauth", "/media/7.mp4/more", "/auth/devices"):
            self.assertEqual(refused(self.ask, path), 404, path)
        self.assertEqual(self.stub.requests, [])

    def test_kodi_leaving_in_the_middle(self):
        for _ in range(3):
            answer = self.ask("/media/7.mp4")
            answer.read(10)
            answer.close()  # a seek, or the end of playback
        with self.ask("/media/7.mp4", Range="bytes=5-9") as answer:
            self.assertEqual(answer.read(), VIDEO[5:10])

    def test_a_stream_that_breaks_off_isnt_taken_for_whole(self):
        # Kodi sees that something is missing and asks for the rest itself
        whole = self.stub.routes[("GET", "/api/history/7/media")]

        def broken(handler):
            handler.send_response(200)
            handler.send_header("Content-Length", str(len(VIDEO)))
            handler.end_headers()
            handler.wfile.write(VIDEO[:5000])
            handler.wfile.flush()
            handler.connection.shutdown(socket.SHUT_RDWR)
            return whole(handler)
        self.stub.routes[("GET", "/api/history/7/media")] = broken
        with self.assertRaises(IncompleteRead) as caught:
            self.ask("/media/7.mp4").read()
        self.assertEqual(caught.exception.partial, VIDEO[:5000])

    def test_head_answers_without_asking_tapedeck(self):
        with urlopen(Request(served(self.proxy, "/media/7.mp4"), method="HEAD"), timeout=5) as answer:
            self.assertEqual((answer.status, answer.headers["Content-Type"]), (200, "video/mp4"))
        self.assertEqual(self.stub.requests, [])

