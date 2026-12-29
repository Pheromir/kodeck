import os
import unittest

from . import kodi_stubs

kodi_stubs.install()

from kodeck import kodi, marks, services  # noqa: E402
from kodeck.api import Client  # noqa: E402
from kodeck.services import Services  # noqa: E402

from .stub_server import StubServer  # noqa: E402

DEMO = {"path": "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20z", "color": "#f97316"}
# as Tapedeck answers `/services`, shortened to what counts here
LISTED = [
    {"id": "twitch", "name": "Twitch", "prefix": "", "built_in": True},
    {"id": "youtube", "name": "YouTube", "prefix": "yt:", "built_in": True},
    {"id": "kick", "name": "Kick", "prefix": "kick:", "built_in": True},
    {"id": "demo", "name": "Demo", "prefix": "dm:", "built_in": False, "icon": DEMO,
     "held": {"break": {"en": "On a break", "de": "In der Pause"}, "club": "Club [B]show[/B]", "fr": {"fr": "Fermé"},
              "odd": {"en": ""}, "": {"en": "Closed"}}},
    {"id": "bare", "name": "Bare", "prefix": "bare:", "built_in": False, "held": {}},
    {"id": "other", "name": "Other", "prefix": "web:", "built_in": True},
    {"id": "missing", "name": "Not installed", "prefix": "", "built_in": False},
]


class Known(unittest.TestCase):
    def setUp(self):
        self.known = Services(LISTED)

    def test_whose_a_channel_is(self):
        logins = ("vexa", "yt:UCx", "kick:sam", "web:example.tv-anna", "dm:anna", "kickstarter", "", None)
        self.assertEqual([services.built_in(login) for login in logins],
                         ["twitch", "youtube", "kick", "other", None, "twitch", "twitch", "twitch"])

    def test_names(self):
        self.assertEqual([self.known.name(login) for login in ("vexa", "yt:UCx", "kick:sam", "dm:anna", "bare:bea")],
                         ["Twitch", "YouTube", "Kick", "Demo", "Bare"])
        # its extension was removed: nobody knows
        self.assertEqual(self.known.name("gone:cleo"), "")

    def test_why_a_stream_is_held_in_the_services_own_words(self):
        self.assertEqual([self.known.held("dm:anna", "break", language) for language in ("en", "de", "nl")],
                         ["On a break", "In der Pause", "On a break"])
        self.assertEqual(self.known.held("dm:anna", "club", "de"), "Club show")  # one text for all, without Kodi's tags
        self.assertEqual(self.known.held("dm:anna", "fr", "de"), "Fermé")  # neither the viewer's language nor English
        self.assertEqual(self.known.held("dm:anna", "", "en"), "Closed")
        for login, reason in (("dm:anna", "odd"), ("dm:anna", "new"), ("bare:bea", "break"), ("gone:cleo", "break"), ("vexa", "x")):
            self.assertEqual(self.known.held(login, reason, "en"), "", (login, reason))

    def test_marks(self):
        self.assertEqual(self.known.mark("dm:anna"), (DEMO["path"], "#f97316"))
        self.assertEqual([self.known.mark(login) for login in ("vexa", "yt:UCx", "kick:sam", "web:example.tv-anna")],
                         [marks.BUILT_IN[name] for name in ("twitch", "youtube", "kick", "other")])
        # an extension without one of its own, and a service that isn't installed: Tapedeck's plug
        self.assertEqual([self.known.mark(login) for login in ("bare:bea", "gone:cleo")], [marks.PLUG] * 2)

    def test_answers_that_arent_tapedecks(self):
        for listed in (None, {}, "x", [None, "x", {}, {"prefix": 5}, {"prefix": "dm:"}, {"prefix": "dm:", "name": 5, "icon": 5, "held": 5}],
                       [{"prefix": "dm:", "icon": {"path": 5}, "held": {"break": 5}}], [{"prefix": "yt:", "name": "Mine"}]):
            known = Services(listed)
            self.assertEqual((known.name("yt:UCx"), known.name("dm:anna")), ("YouTube", ""), listed)
            self.assertEqual((known.held("dm:anna", "break", "en"), known.mark("dm:anna")), ("", marks.PLUG), listed)


class Told(unittest.TestCase):
    """What the windows get of them (kodi.py)."""

    def setUp(self):
        self.kodi = kodi_stubs.reset()
        self.stub = StubServer({("GET", "/api/services"): (200, LISTED)})
        self.addCleanup(self.stub.close)
        self.client = Client(self.stub.base, "tok")

    def held(self, reason, login="dm:anna"):
        live = {"capturing": False, "held": reason}
        return kodi.state_text({"login": login, "status": "recording", "started_at": 1000, "live": live}, 2000)

    def test_they_are_asked_for_once(self):
        for _ in range(3):
            kodi.learn_services(self.client)
        self.assertEqual(len(self.stub.requests), 1)
        self.assertEqual([kodi.service_name(login) for login in ("vexa", "dm:anna", "web:example.tv-anna", "gone:cleo")],
                         ["Twitch", "Demo", "Other site", ""])
        self.assertEqual((self.held("break"), self.held("private"), self.held("new")), ("On a break", "Private show", "Not public"))
        self.kodi.settings["language"] = "de"
        kodi.texts(force=True)
        self.assertEqual((self.held("break"), self.held("private")), ("In der Pause", "Privatshow"))
        self.assertEqual(kodi.service_name("web:example.tv-anna"), "Andere Seite")

    def test_and_again_after_a_while(self):
        self.addCleanup(setattr, kodi, "SERVICES_FOR", kodi.SERVICES_FOR)
        kodi.SERVICES_FOR = 0
        kodi.learn_services(self.client)
        self.stub.routes[("GET", "/api/services")] = (200, LISTED[:3])  # its extension was removed
        kodi.learn_services(self.client)
        self.assertEqual((len(self.stub.requests), kodi.service_name("dm:anna")), (2, ""))

    def test_an_older_tapedeck_has_no_list(self):
        for answer in ((404, "Not found"), (200, "<!doctype html><title>Tapedeck</title>")):
            kodi_stubs.reset()
            del self.stub.requests[:]
            self.stub.routes[("GET", "/api/services")] = answer
            for _ in range(3):
                kodi.learn_services(self.client)
            self.assertEqual(len(self.stub.requests), 1)
            self.assertEqual((kodi.service_name("kick:sam"), self.held("private", "cb:anna")), ("Kick", "Private show"))

    def test_one_that_doesnt_answer_is_asked_again(self):
        kodi.learn_services(self.client)
        self.addCleanup(setattr, kodi, "SERVICES_FOR", kodi.SERVICES_FOR)
        kodi._services["until"] = 0.0
        self.stub.routes[("GET", "/api/services")] = (401, "Log in to continue")
        for _ in range(2):
            kodi.learn_services(self.client)
        self.assertEqual((len(self.stub.requests), kodi.service_name("dm:anna")), (3, "Demo"))  # what was known stays
        # another server's are its own
        other = Client("http://127.0.0.1:9", "tok")
        kodi.learn_services(other)
        self.assertEqual(kodi.service_name("dm:anna"), "")

    def test_marks_are_local_files(self):
        kodi.learn_services(self.client)
        files = [kodi.service_mark(login) for login in ("vexa", "dm:anna", "dm:bea", "gone:cleo", "bare:dora")]
        self.assertTrue(all(os.path.isfile(path) for path in files))
        self.assertEqual((files[1] == files[2], files[3] == files[4], len(set(files))), (True, True, 3))

    def test_no_room_for_a_mark(self):
        self.addCleanup(setattr, marks, "picture", marks.picture)

        def full(folder, mark):
            raise OSError("no space left on device")
        marks.picture = full
        self.assertEqual(kodi.service_mark("vexa"), "")


if __name__ == "__main__":
    unittest.main()
