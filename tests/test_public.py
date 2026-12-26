import unittest
from unittest import mock

from kodeck import public
from kodeck.api import Unreachable

from .stub_server import StubServer


class Addresses(unittest.TestCase):
    def test_where_emotes_may_come_from(self):
        for address in ("https://static-cdn.jtvnw.net/emoticons/v2/25/default/dark/2.0", "https://cdn.7tv.app/emote/1/2x.gif",
                        "https://yt3.ggpht.com/abc=w48-h48", "https://files.kick.com/emotes/1/fullsize",
                        "https://api.betterttv.net/3/cached/emotes/global", "https://CDN.frankerfacez.com/emote/1/2"):
            self.assertTrue(public.secure(address, public.EMOTES), address)
        for address in ("http://cdn.7tv.app/emote/1/2x.gif", "https://192.168.0.1/x.png", "https://127.0.0.1:8080/x.png",
                        "https://7tv.app.evil.example/x.png", "https://evil7tv.app/x.png", "https://evil.example/7tv.app",
                        "https://cdn.7tv.app@evil.example/x.png", "file:///etc/passwd", "https://", "https://[", ""):
            self.assertFalse(public.secure(address, public.EMOTES), address)

    def test_a_platforms_picture_may_be_anywhere_but_over_https(self):
        self.assertTrue(public.secure("https://img.example/a.png"))
        self.assertFalse(public.secure("http://img.example/a.png"))


class Fetching(unittest.TestCase):
    def setUp(self):
        self.stub = StubServer({("GET", "/a.png"): (200, b"x" * 5000), ("GET", "/moved"): (302, b"")})
        self.addCleanup(self.stub.close)
        patched = mock.patch.object(public, "SCHEME", "http")  # the stand-in speaks no TLS
        patched.start()
        self.addCleanup(patched.stop)

    def fetch(self, path, most=5000, hosts=("127.0.0.1",)):
        return public.fetch(self.stub.base + path, "image/*", most, hosts)

    def test_all_of_it_or_nothing(self):
        self.assertEqual(self.fetch("/a.png"), b"x" * 5000)
        with self.assertRaises(Unreachable):
            self.fetch("/a.png", most=4999)  # cut off, it would be kept as a broken picture

    def test_it_isnt_asked_elsewhere(self):
        with self.assertRaises(ValueError):
            self.fetch("/a.png", hosts=("7tv.app",))
        self.assertEqual(self.stub.requests, [])

    def test_nor_where_it_is_led_to(self):
        other = StubServer({("GET", "/a.png"): (200, b"x")})
        self.addCleanup(other.close)
        self.stub.headers[("GET", "/moved")] = {"Location": other.base.replace("127.0.0.1", "localhost") + "/a.png"}
        with self.assertRaises(Unreachable):
            self.fetch("/moved")
        self.assertEqual(other.requests, [])
        self.stub.headers[("GET", "/moved")] = {"Location": self.stub.base + "/a.png"}
        self.assertEqual(self.fetch("/moved"), b"x" * 5000)

    def test_without_the_token(self):
        self.fetch("/a.png")
        self.assertNotIn("Authorization", self.stub.requests[0][2])


if __name__ == "__main__":
    unittest.main()
