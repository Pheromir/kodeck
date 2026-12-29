import time
import unittest

from . import kodi_stubs

kodi_stubs.install()

from kodeck import api, detail, items, kodi  # noqa: E402

NOW = int(time.time())


def entry(**fields):
    base = {"id": 7, "login": "vexa", "title": "Boss rush", "status": "done", "started_at": NOW - 7200,
            "ended_at": NOW - 3600, "missing": 0, "position": None, "watched_at": None}
    base.update(fields)
    return base


class Client:
    def __init__(self, fail=None):
        self.puts, self.fail = [], fail

    def put(self, path, body):
        if self.fail:
            raise self.fail
        self.puts.append((path, body))

    base = "http://nas"

    def url(self, path, **params):
        return "http://nas/api" + path


class Pictures:
    """Each picture is here already; `live` are those of a running recording, good for a moment only."""

    def __init__(self):
        self.live = []

    def show(self, client, address, put, lasting=False, live=False):
        self.live += [address] if live else []
        put("/pictures/" + address.rsplit("/", 1)[-1])


class Marking(unittest.TestCase):
    def test_started_or_watched(self):
        self.assertFalse(items.started(entry()))
        self.assertTrue(items.started(entry(position=12.5)))
        self.assertTrue(items.started(entry(position=3600.0, watched_at=NOW)))

    def test_marked_watched_ends_where_the_video_ends(self):
        marked, position = items.marked(entry(position=200.0), True, NOW)
        self.assertEqual(position, 3600.0)
        self.assertEqual((marked["position"], marked["watched_at"]), (3600.0, NOW))
        self.assertIsNone(items.resume(marked, NOW))
        marked, position = items.marked(marked, False, NOW)
        self.assertEqual((position, marked["position"], marked["watched_at"]), (0.0, 0.0, None))
        self.assertFalse(items.started(marked))


class Page(unittest.TestCase):
    def open_page(self, shown, client=None):
        self.kodi = kodi_stubs.reset()
        page = detail.Detail("script-kodeck-detail.xml", "", "default", "1080i")
        page.client, page.entry, page.pictures = client or Client(), shown, Pictures()
        page.onInit()
        return page

    def open(self, shown, client=None):
        page = self.open_page(shown, client)
        # the buttons Kodi shows: those with a text
        for button in (detail.MARK_WATCHED, detail.MARK_UNWATCHED):
            self.kodi.conditions["Control.IsVisible(%d)" % button] = True
        return page

    def marks(self, page):
        return page.getProperty("kodeck.button62"), page.getProperty("kodeck.button63")

    def test_its_picture_is_a_local_file(self):
        self.assertEqual(self.open(entry()).getProperty("kodeck.picture"), "/pictures/thumbnail")

    def test_a_running_ones_picture_is_kept_for_a_day_only(self):
        # it is another one every minute
        self.assertEqual(self.open_page(entry()).pictures.live, [])
        page = self.open_page(entry(status="recording", ended_at=None, profile_image_url="/api/channels/c/avatar"))
        self.assertEqual([address.rsplit("/", 1)[-1].partition("?")[0] for address in page.pictures.live], ["thumbnail"])

    def test_whose_channel_it_is(self):
        def marks(**fields):
            page = self.open_page(entry(login="kick:sam", display_name="sam", **fields))
            self.assertEqual(page.getProperty("kodeck.channel"), "sam[COLOR FF9A9CA3] · Kick[/COLOR]")
            drawn = kodi_stubs.Drawn("script-kodeck-detail.xml", page.properties).images
            return [image[2] for image in drawn if image[4] == page.getProperty("kodeck.mark")], \
                [image[2] for image in drawn if image[4] == page.getProperty("kodeck.avatar")]
        (small,), avatar = marks(profile_image_url="/api/channels/kick:sam/avatar")
        (large,), none = marks()  # in the picture's place where there is none
        self.assertEqual((avatar, none), ([64.0], []))
        self.assertLess(small, 28)
        self.assertGreater(large, 40)

    def test_a_started_one_has_both(self):
        page = self.open(entry(position=1200.0))
        self.assertEqual(self.marks(page), (kodi.t(30035), kodi.t(30036)))
        self.assertEqual(page.getProperty("kodeck.button61"), kodi.t(30032))
        page.onClick(detail.MARK_UNWATCHED)
        self.assertEqual(page.client.puts, [("/history/7/progress", {"position": 0.0})])
        self.assertTrue(page.changed)
        # nothing to resume any more: play, and marking it watched, which has the focus
        self.assertEqual(page.getProperty("kodeck.button60"), kodi.t(30030))
        self.assertEqual((page.getProperty("kodeck.button61"), page.getProperty("kodeck.percent")), ("", ""))
        self.assertEqual(self.marks(page), (kodi.t(30035), ""))
        self.assertEqual(page.getFocusId(), detail.MARK_WATCHED)

    def test_marking_a_started_one_watched(self):
        page = self.open(entry(position=1200.0))
        page.onClick(detail.MARK_WATCHED)
        self.assertEqual(page.client.puts, [("/history/7/progress", {"position": 3600.0})])
        self.assertEqual(self.marks(page), ("", kodi.t(30036)))
        self.assertEqual(page.getFocusId(), detail.MARK_UNWATCHED)

    def test_an_unstarted_one_can_be_marked_watched_only(self):
        page = self.open(entry())
        self.assertEqual(self.marks(page), (kodi.t(30035), ""))
        page.onClick(detail.MARK_WATCHED)
        self.assertEqual(page.client.puts, [("/history/7/progress", {"position": 3600.0})])
        self.assertEqual(self.marks(page), ("", kodi.t(30036)))

    def test_a_watched_one_can_be_marked_unwatched_only(self):
        page = self.open(entry(position=3600.0, watched_at=NOW))
        self.assertEqual(self.marks(page), ("", kodi.t(30036)))

    def test_a_running_one_has_no_marking(self):
        page = self.open(entry(status="recording", ended_at=None))
        self.assertEqual(self.marks(page), ("", ""))

    def test_a_refusal_leaves_it_as_it_was(self):
        page = self.open(entry(), Client(fail=api.ApiError(403, "Forbidden")))
        page.onClick(detail.MARK_WATCHED)
        self.assertFalse(page.changed)
        self.assertEqual(self.marks(page), (kodi.t(30035), ""))
        self.assertEqual(len(self.kodi.notifications), 1)


if __name__ == "__main__":
    unittest.main()
