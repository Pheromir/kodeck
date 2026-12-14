import os
import tempfile
import threading
import unittest

from . import kodi_stubs

kodi_stubs.install()

from kodeck import gui, items  # noqa: E402
from kodeck import layout as L  # noqa: E402
from kodeck.api import Client  # noqa: E402

from .stub_server import StubServer  # noqa: E402

NOW_ROW = L.ROW_LISTS[0]


def recording(history_id, **state):
    base = {"history_id": history_id, "login": "c%d" % history_id, "display_name": "C%d" % history_id,
            "title": "Stream %d" % history_id, "started_at": 1000, "missing": 0, "capturing": True, "held": None,
            "saved_at": None, "limited": False, "disk_full": False, "pause_word": None, "pause_at": None}
    base.update(state)
    return base


class RunningTiles(unittest.TestCase):
    def setUp(self):
        kodi_stubs.reset()
        self.stub = StubServer({("GET", "/api/history/%d/thumbnail" % n): (200, b"picture %d" % n) for n in (1, 2, 3)})
        self.addCleanup(self.stub.close)
        self.window = gui.Window("script-kodeck-main.xml", "", "default", "1080i")
        self.window.client = Client(self.stub.base, token="tok", user_agent=None)
        self.window.loading = threading.RLock()
        self.window.live_pictures = {}
        self.window.entries = {}
        self.window.page, self.window.rows = "home", [NOW_ROW]
        self.window.fill(NOW_ROW, [items.from_recording(recording(1)), items.from_recording(recording(2))])
        self.row = self.window.getControl(NOW_ROW)

    def focus(self, control_id, position):
        self.window.setFocusId(control_id)
        self.window.getControl(control_id).selectItem(position)

    def test_recordings_that_start_or_end_come_and_go_without_the_row_built_anew(self):
        kept = self.row.getListItem(1)
        self.focus(NOW_ROW, 1)
        self.assertFalse(self.window.sync_running([recording(2), recording(3)]))
        self.assertEqual([e["id"] for e in self.window.entries[NOW_ROW]], [2, 3])
        self.assertIs(self.row.getListItem(0), kept)
        self.assertEqual(self.row.getSelectedPosition(), 0)  # still on recording 2
        self.assertEqual(self.window.getFocusId(), NOW_ROW)

    def test_home_is_laid_out_anew_when_its_first_row_comes_or_goes(self):
        self.assertTrue(self.window.sync_running([]))
        self.window.fill(NOW_ROW, [])
        self.assertTrue(self.window.sync_running([recording(3)]))

    def test_the_focused_tile_is_left_alone_and_drawn_over(self):
        self.focus(NOW_ROW, 0)
        self.window.follow_focus(1000)
        focused, other = self.row.getListItem(0), self.row.getListItem(1)
        self.assertEqual((focused.getProperty("live"), focused.getProperty("statesize")), ("", ""))
        before = dict(focused.art)
        self.window.live_pictures.update({1: "/tmp/1-a.jpg", 2: "/tmp/2-a.jpg"})
        self.window.update_states([recording(1), recording(2, capturing=False, saved_at=1060)],
                                  {1: "/tmp/1-a.jpg", 2: "/tmp/2-a.jpg"})
        self.assertEqual(focused.art, before)
        self.assertEqual(other.art["thumb"], "/tmp/2-a.jpg")
        self.assertEqual(other.getProperty("state"), "Reconnecting")  # its stream away, saved_at passed
        self.assertEqual(self.window.getControl(L.PREVIEW_IMAGE[L.PREVIEW_ROW]).image, "/tmp/1-a.jpg")
        self.assertEqual(self.window.getProperty("kodeck.preview"), str(L.PREVIEW_ROW))
        self.assertEqual(self.window.getProperty("kodeck.focuslive"), "true")

    def test_the_tile_the_focus_left_gets_its_picture_and_badge_back(self):
        self.focus(NOW_ROW, 0)
        self.window.follow_focus(1000)
        self.window.live_pictures[1] = "/tmp/1-b.jpg"
        self.focus(NOW_ROW, 1)
        self.window.follow_focus(1000)
        left = self.row.getListItem(0)
        self.assertEqual((left.art["thumb"], left.getProperty("live")), ("/tmp/1-b.jpg", "true"))

    def test_the_latest_pictures_are_fetched_to_local_files(self):
        states = gui.States(self.window)
        states.folder = tempfile.mkdtemp(prefix="kodeck-live-")
        first = states.pictures()
        self.assertEqual(sorted(first), [1, 2])
        with open(first[1], "rb") as f:
            self.assertEqual(f.read(), b"picture 1")
        second = states.pictures()
        self.assertNotEqual(second[1], first[1])
        self.assertEqual(sorted(states.replaced), sorted(first.values()))
        states.forget_replaced()
        self.assertFalse(os.path.exists(first[1]))
        self.assertTrue(os.path.exists(second[1]))


if __name__ == "__main__":
    unittest.main()
