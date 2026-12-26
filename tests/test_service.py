import json
import os
import threading
import unittest
from unittest import mock

from . import kodi_stubs

kodi_stubs.install()

from kodeck import files, kodi, pictures, progress  # noqa: E402


class Housekeeping(unittest.TestCase):
    """What the service does once as Kodi starts."""

    def setUp(self):
        self.kodi = kodi_stubs.reset()

    def test_addresses_with_the_token_leave_kodis_cache(self):
        wrapped = "image://https%3a%2f%2fdeck%2fapi%2fhistory%2f1%2fthumbnail%3fv%3d1%7cAuthorization%3dBearer%2520t%26"
        self.kodi.rpc_results["Textures.GetTextures"] = {"textures": [
            {"textureid": 3, "url": wrapped + "User-Agent%3dKodeck%252f0.3.23/"},
            {"textureid": 4, "url": wrapped + "User-Agent%3dAnother/"},  # another add-on's: not Kodeck's to remove
        ]}
        kodi.forget_addresses()
        self.assertEqual([r["params"] for r in self.kodi.rpc if r["method"] == "Textures.RemoveTexture"], [{"textureid": 3}])
        self.assertEqual(self.kodi.rpc[0]["params"]["filter"],
                         {"field": "url", "operator": "contains", "value": "Authorization=Bearer"})
        self.assertFalse(any("Bearer" in line for _, line in self.kodi.log))

    def test_what_was_left_behind_goes(self):
        folder = kodi.temp_dir()
        kept = os.path.join(folder, "pictures", "a.jpg")
        gone = []
        for path, age in ((os.path.join(folder, "7.vtt"), 2), (os.path.join(folder, "timeline-7-1.png"), 2),
                          (os.path.join(folder, "8.vtt"), 0), (kept, 2), (os.path.join(folder, "pictures", "b.jpg"), 40),
                          (os.path.join(folder, "pictures", "live", "c.jpg"), 2), (os.path.join(folder, "emotes", "d.gif"), 40),
                          (os.path.join(folder, "emotes", "e.gif"), 20), (os.path.join(folder, "emotes", "lists", "f.json"), 40)):
            files.write(path, b"x")
            then = os.path.getmtime(path) - age * files.DAY
            os.utime(path, (then, then))
        progress.tidy(type("Heads", (), {"forget_old": staticmethod(gone.append)}))
        left = sorted(os.path.relpath(os.path.join(at, name), folder).replace(os.sep, "/")
                      for at, _, names in os.walk(folder) for name in names)
        self.assertEqual((left, gone), (["8.vtt", "emotes/e.gif", "pictures/a.jpg"], [pictures.KEEP_FOR]))


class Service(unittest.TestCase):
    """The service's one thread: Kodi's messages come to it, and without it nothing plays through Kodeck."""

    def setUp(self):
        self.kodi = kodi_stubs.reset()
        self.kodi.settings.update(server_url="http://127.0.0.1:9", token="tok")
        self.tidied = []
        for name, value in (("housekeeping", lambda heads, first=True: self.tidied.append(first)), ("TIDY_EVERY", progress.TIDY_EVERY)):
            self.addCleanup(setattr, progress, name, getattr(progress, name))
            setattr(progress, name, value)
        self.looks = []

    def run_with(self, look):
        def sample(tracker):
            self.looks.append(1)
            self.kodi.abort = len(self.looks) >= 4
            look()
        self.addCleanup(setattr, progress.Tracker, "sample", progress.Tracker.sample)
        progress.Tracker.sample = sample
        progress.run()

    def test_goes_on_after_an_error(self):
        def broken():
            raise ValueError("something unforeseen")
        self.run_with(broken)
        self.assertEqual(len(self.looks), 4)
        self.assertEqual(len([m for _, m in self.kodi.log if "something unforeseen" in m]), 1)  # not with every look
        self.assertNotIn(kodi.PROXY, self.kodi.window)  # it ended as Kodi did

    def test_tidies_up_once_a_day_too(self):
        # a device that sleeps rather than goes off runs Kodi for weeks
        self.run_with(lambda: None)
        self.assertEqual(self.tidied, [True])
        self.looks.clear()
        self.tidied.clear()
        self.kodi.abort = False
        self.kodi.player["playing"] = False
        progress.TIDY_EVERY = 0
        self.run_with(lambda: None)
        self.assertEqual(self.tidied[:2], [True, False])
        self.kodi.player["playing"] = True  # not while something plays: its subtitles are among the files
        self.looks.clear()
        self.tidied.clear()
        self.kodi.abort = False
        self.run_with(lambda: None)
        self.assertEqual(self.tidied, [True])

    def test_its_secret_is_for_kodeck_alone(self):
        proxy, _ = progress.start_proxy()
        self.addCleanup(proxy.close)
        self.assertEqual(kodi.service_address("media", 7), proxy.address("media", 7))
        self.assertNotIn(proxy.secret, proxy.address("media", 7))
        self.assertNotIn(proxy.secret, json.dumps(self.kodi.window))  # Kodi's remote interface tells what is there
        self.assertNotIn(proxy.secret, json.dumps(self.kodi.log))
        # the port of a Kodi that ended without a word, and that of the next
        self.kodi.window[kodi.PROXY] = "1"
        self.assertEqual(kodi.service_address("media", 7), "")
        kodi.forget_service()
        self.assertEqual((kodi.service_address("media", 7), kodi.PROXY in self.kodi.window), ("", False))

    def test_what_plays_goes_on_where_an_answer_breaks_off(self):
        proxy, source = progress.start_proxy()
        self.addCleanup(proxy.close)
        self.assertEqual((proxy.open, proxy.heads.open), (source.open, source.open))
        source.note("Tapedeck's /history/7/media broke off")
        self.assertIn("broke off", self.kodi.log[-1][1])


class ErrorsTest(unittest.TestCase):
    def setUp(self):
        self.kodi = kodi_stubs.reset()

    def test_the_same_one_now_and_then_and_old_ones_forgotten(self):
        clock, errors = [100.0], kodi.Errors("Player")
        with mock.patch.object(kodi.time, "monotonic", lambda: clock[0]):
            for _ in range(10):
                errors.note("one that comes with every look")
                clock[0] += 1
            self.assertEqual(len(self.kodi.log), 1)
            for number in range(500):  # each another: with a time or an address in it
                errors.note("at %d" % number)
                clock[0] += 1
        self.assertEqual(len(self.kodi.log), 501)
        self.assertLessEqual(len(errors.logged), errors.EVERY + 1)


class Settings(unittest.TestCase):
    """Kodi reads an add-on's settings from its files again for each object: once is enough for a request."""

    def setUp(self):
        self.kodi = kodi_stubs.reset()
        self.kodi.settings.update(server_url="https://deck.example", token="tok", token_server="https://deck.example")
        kodi._client.update(settings=None, client=None, looked=0.0)
        self.addCleanup(kodi._client.update, settings=None, client=None, looked=0.0)
        self.made = made = []

        class Addon(kodi_stubs.Addon):
            def __init__(self, addon_id=None):
                made.append(addon_id)
        self.addCleanup(setattr, kodi.xbmcaddon, "Addon", kodi.xbmcaddon.Addon)
        kodi.xbmcaddon.Addon = Addon

    def test_once_for_the_client(self):
        self.assertEqual((kodi.client().base, kodi.client().token), ("https://deck.example", "tok"))
        self.assertEqual(len(self.made), 2)

    def test_the_service_looks_at_them_now_and_then_only(self):
        """It has a request for each segment of a running recording: thousands an hour."""
        clock = [1000.0]
        with mock.patch.object(kodi.time, "monotonic", lambda: clock[0]):
            first = kodi.client()
            self.made.clear()
            for _ in range(50):
                self.assertIs(kodi.client(max_age=2.0), first)
            self.assertEqual(self.made, [])
            self.kodi.settings["token"] = "new"
            clock[0] += 2.5
            self.assertEqual(kodi.client(max_age=2.0).token, "new")
            self.kodi.settings["token"] = "newer"
            self.assertEqual(kodi.client().token, "newer")  # the windows take a setting as it is

    def test_several_threads_get_the_same_client(self):
        for n in range(20):
            self.kodi.settings["token"] = "tok%d" % n
            got, ready = [], threading.Barrier(8)

            def ask(ready=ready, got=got):
                ready.wait()
                got.append(kodi.client())
            threads = [threading.Thread(target=ask) for _ in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual((len(set(map(id, got))), got[0].token), (1, "tok%d" % n))

    def test_once_for_the_settings_page(self):
        self.assertEqual(kodi.settings(["token", "server_url"]), {"token": "tok", "server_url": "https://deck.example"})
        self.assertEqual(len(self.made), 1)


if __name__ == "__main__":
    unittest.main()
