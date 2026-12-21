import socket
import unittest
from urllib.request import urlopen

from kodeck import liveproxy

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


class RewriteTest(unittest.TestCase):
    def test_live(self):
        text, last_part = liveproxy.rewrite(PLAYLIST, BASE, False)
        self.assertEqual(last_part, 10.0)
        for gone in ("PLAYLIST-TYPE", "SERVER-CONTROL", "PART-INF", "EXT-X-PART:", "DISCONTINUITY", "ENDLIST"):
            self.assertNotIn(gone, text)
        self.assertIn(BASE + "segments/p1/seg00000.ts\n", text)
        self.assertIn(BASE + "segments/p2/seg00000.ts\n", text)
        self.assertEqual(text.count("#EXTINF"), 3)

    def test_snapshot(self):
        text, last_part = liveproxy.rewrite(PLAYLIST, BASE, True)
        self.assertEqual(last_part, 10.0)
        self.assertIn("#EXT-X-DISCONTINUITY\n", text)
        self.assertTrue(text.endswith("#EXT-X-ENDLIST\n"))
        self.assertNotIn("PLAYLIST-TYPE", text)

    def test_addresses_inside_a_line(self):
        # an fMP4 recording's first bytes, and an address that is whole already
        text = '#EXT-X-MAP:URI="init.mp4",BYTERANGE="9@0"\n#EXT-X-KEY:METHOD=NONE\n#EXTINF:2,\nhttps://cdn/1.ts\n'
        self.assertEqual(liveproxy.rewrite(text, "https://deck/api/history/7/", False)[0].splitlines(), [
            '#EXT-X-MAP:URI="https://deck/api/history/7/init.mp4",BYTERANGE="9@0"', "#EXT-X-KEY:METHOD=NONE", "#EXTINF:2,",
            "https://cdn/1.ts"])

    def test_an_ended_one_keeps_its_end_once(self):
        text, last_part = liveproxy.rewrite(PLAYLIST.replace("#EXT-X-DISCONTINUITY\n", "") + "#EXT-X-ENDLIST\n", BASE, True)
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

        self.proxy = liveproxy.Proxy(fetch, lambda history_id: BASE)
        self.addCleanup(self.proxy.close)

    def test_serves_both_forms(self):
        with urlopen(self.proxy.url(7)) as answer:
            live = answer.read().decode()
        with urlopen(self.proxy.url(7, snapshot=True)) as answer:
            snapshot = answer.read().decode()
        self.assertNotIn("DISCONTINUITY", live)
        self.assertIn("ENDLIST", snapshot)
        self.assertEqual(self.proxy.last_part[7], 10.0)
        self.assertEqual(self.fetched, [7, 7])

    def test_head_answers_at_once(self):
        # Kodi asks when it saves what it knows of a played item
        from urllib.request import Request
        with urlopen(Request(self.proxy.url(7), method="HEAD")) as answer:
            self.assertEqual(answer.status, 200)
        self.assertEqual(self.fetched, [])

    def test_length_and_stall(self):
        now = [100.0]
        self.proxy.clock = lambda: now[0]
        urlopen(self.proxy.url(7)).read()
        self.assertEqual(self.proxy.length[7], 16.0)
        self.assertFalse(self.proxy.stalled(7, 20))
        now[0] = 130.0
        urlopen(self.proxy.url(7)).read()  # the same: not grown
        self.assertTrue(self.proxy.stalled(7, 20))
        self.assertFalse(self.proxy.stalled(8, 20))  # one it never served
        self.proxy.ended.add(7)
        self.assertFalse(self.proxy.stalled(7, 20))  # it ended: Kodi ends playback itself

    def test_errors(self):
        for path, status in (("/live/9.m3u8", 502), ("/other/7.m3u8", 404), ("/live/x.m3u8", 404)):
            with self.assertRaises(Exception) as caught:
                urlopen(self.proxy.address + path)
            self.assertEqual(caught.exception.code, status)

    def test_only_with_the_secret(self):
        from urllib.request import Request
        for address in ("http://127.0.0.1:%d/live/7.m3u8" % self.proxy.port,
                        "http://127.0.0.1:%d/wrong/live/7.m3u8" % self.proxy.port):
            with self.assertRaises(Exception) as caught:
                urlopen(address)
            self.assertEqual(caught.exception.code, 404)
        with self.assertRaises(Exception) as caught:
            urlopen(Request("http://127.0.0.1:%d/wrong/live/7.m3u8" % self.proxy.port, method="HEAD"))
        self.assertEqual(caught.exception.code, 404)
        self.assertEqual(self.fetched, [])

    def test_a_path_with_other_characters_is_not_found(self):
        with socket.create_connection(("127.0.0.1", self.proxy.port), timeout=5) as connection:
            connection.sendall(b"GET /\xe9\xe9/live/7.m3u8 HTTP/1.0\r\nHost: 127.0.0.1:%d\r\n\r\n" % self.proxy.port)
            self.assertIn(b" 404 ", connection.recv(200))

    def test_only_for_this_host(self):
        # a page elsewhere reaching 127.0.0.1 through a name of its own (DNS rebinding) names that host
        from urllib.request import Request
        with self.assertRaises(Exception) as caught:
            urlopen(Request(self.proxy.url(7), headers={"Host": "evil.example:%d" % self.proxy.port}))
        self.assertEqual(caught.exception.code, 404)
        self.assertEqual(self.fetched, [])
