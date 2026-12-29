import os
import tempfile
import threading
import time
import unittest
from xml.etree import ElementTree

from . import kodi_stubs

kodi_stubs.install()

from kodeck import gui, items, previews, running  # noqa: E402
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


# one an extension adds, as Tapedeck's `/services` has it
SERVICES = [{"id": "demo", "name": "Demo", "prefix": "dm:", "icon": {"path": "M4 4h16v16H4z", "color": "#f97316"},
             "held": {"break": {"en": "On a break"}}}]


def saved(history_id):
    return {"id": history_id, "login": "vexa", "title": "Stream %d" % history_id, "status": "done", "started_at": 1000,
            "ended_at": 2000, "missing": 0, "position": None, "watched_at": None}


class Action:
    def __init__(self, action_id):
        self.getId = lambda: action_id


class Pictures:
    """Notes what is wanted; `arrive` brings it."""

    def __init__(self):
        self.wanted = []

    def show(self, client, address, put, lasting=False, live=False):
        self.wanted.append((address, put))

    def drop(self):
        self.wanted = []


class RunningTiles(unittest.TestCase):
    def setUp(self):
        self.kodi = kodi_stubs.reset()
        self.stub = StubServer({("GET", "/api/history/%d/thumbnail" % n): (200, b"picture %d" % n) for n in (1, 2, 3)})
        self.addCleanup(self.stub.close)
        self.window = gui.Window("script-kodeck-main.xml", "", "default", "1080i")
        self.window.client = Client(self.stub.base, token="tok", user_agent=None)
        self.window.loading = threading.RLock()
        self.window.live_pictures = {}
        self.window.entries, self.window.selected = {}, {}
        self.window.query, self.window.more = {}, None
        self.window.pictures = Pictures()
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
        self.assertEqual(self.window.position(NOW_ROW), 0)  # still on recording 2
        self.assertEqual(self.window.getFocusId(), NOW_ROW)

    def test_home_is_laid_out_anew_when_its_first_row_comes_or_goes(self):
        self.assertTrue(self.window.sync_running([]))
        self.window.fill(NOW_ROW, [])
        self.assertTrue(self.window.sync_running([recording(3)]))

    def test_a_saved_recording_in_the_library_loses_its_live_badge_and_picture(self):
        self.window.page = "library"
        self.window.live_pictures[1] = "live.jpg"
        self.window.fill(L.GRID, [saved(9), items.from_recording(recording(1))])
        self.focus(L.GRID, 1)
        self.window.follow_focus(1000)
        self.stub.routes[("GET", "/api/history/1")] = (503, "not yet")
        self.assertFalse(self.window.sync_running([]))
        self.assertTrue(items.is_live(self.window.focused_entry()))
        self.stub.routes[("GET", "/api/history/1")] = (200, saved(1))
        self.assertFalse(self.window.sync_running([]))
        self.window.update_states([])
        self.assertEqual(self.window.focused_entry(), saved(1))
        self.assertEqual(self.window.getProperty("kodeck.focuslive"), "")
        self.window.pictures.wanted[-1][1]("saved.jpg")
        self.assertEqual(self.window.getControl(L.GRID).getListItem(1).art["thumb"], "saved.jpg")
        self.assertFalse(self.window.watches_running())

    def test_hidden_lists_do_not_poll_or_fetch_thumbnails(self):
        self.focus(NOW_ROW, 0)
        self.window.follow_focus(1000)
        self.assertEqual(self.window.getProperty("kodeck.focuslive"), "true")
        self.window.open_page("settings")
        self.assertEqual(self.window.getProperty("kodeck.focuslive"), "")
        self.window.fill(L.GRID, [items.from_recording(recording(3))])
        states = running.States(self.window)
        for self.window.page in ("channels", "settings"):
            self.assertFalse(self.window.watches_running())
            self.assertEqual(states.pictures(), {})
        self.assertFalse(self.stub.requests)
        self.window.page = "home"
        self.assertEqual(sorted(states.pictures()), [1, 2])
        self.window.page = "library"
        self.assertEqual(sorted(states.pictures()), [3])

    def test_a_library_reply_cannot_replace_the_next_pages_tiles(self):
        self.window.page = "library"
        self.window.fill(L.GRID, [items.from_recording(recording(1))])

        def meanwhile(handler):
            self.window.page = "starred"
            self.window.fill(L.GRID, [saved(9)])
            return 200, saved(1)

        self.stub.routes[("GET", "/api/history/1")] = meanwhile
        self.window.sync_running([])
        self.assertEqual(self.window.entries[L.GRID], [saved(9)])

    def test_home_takes_over_a_new_position_in_the_same_order(self):
        self.home_answers()
        self.window.refresh()
        self.focus(L.ROW_LISTS[1], 0)
        self.window.sync_home([dict(saved(5), position=345)], [saved(5), saved(6)])
        self.assertEqual(self.window.focused_entry()["position"], 345)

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
        self.assertEqual(self.window.getProperty("kodeck.frame"), "/tmp/1-a.jpg")
        self.assertEqual(self.window.getProperty("kodeck.preview"), str(L.PREVIEW_ROW))
        self.assertEqual(self.window.getProperty("kodeck.focuslive"), "true")

    def test_a_menu_in_front_leaves_the_focused_tile_where_it_is(self):
        # Kodi answers where a list's selected item is for what is in front only: the preview went to the first tile
        self.focus(NOW_ROW, 1)
        self.kodi.places[NOW_ROW, "Position"] = 1
        self.window.live_pictures[2] = "/tmp/2-a.jpg"
        tile = self.window.focused_tile()
        self.assertEqual((tile["entry"]["id"], tile["x"]), (2, L.CONTENT_X + L.ROW_ITEM_WIDTH - L.RING))
        self.window.follow_focus(1000)
        before = dict(self.window.properties)
        self.assertEqual(self.kodi.window["kodeck.focus"], str(NOW_ROW))  # for the ring, which stays behind the menu
        self.kodi.kodi_dialog = 10111
        self.assertEqual(self.window.focused_tile(), tile)
        self.window.follow_focus(1000)
        self.assertEqual(self.window.properties, before)
        self.kodi.kodi_dialog = 9999
        redrawn = []
        self.window.redraw = lambda: redrawn.append(1)  # the menu's last faint picture would stay
        for _ in range(3):
            self.assertEqual(self.window.focused_tile(), tile)
        self.assertEqual(redrawn, [1])

    def test_a_list_filled_behind_a_menu_has_no_tile_of_before(self):
        self.focus(NOW_ROW, 0)
        self.window.focused_tile()
        self.kodi.kodi_dialog = 10111
        self.window.fill(NOW_ROW, [items.from_recording(recording(3))])
        self.assertIsNone(self.window.focused_tile())

    def test_a_menu_that_opens_just_then(self):
        self.focus(NOW_ROW, 1)
        self.kodi.places[NOW_ROW, "Position"] = 1
        tile = self.window.focused_tile()
        # it is there between the look for one and the question where the tile is
        self.addCleanup(setattr, gui.xbmcgui, "getCurrentWindowDialogId", gui.xbmcgui.getCurrentWindowDialogId)
        gui.xbmcgui.getCurrentWindowDialogId = lambda: 9999
        self.kodi.kodi_dialog = 10111
        self.assertEqual(self.window.focused_tile(), tile)

    def test_the_tile_the_focus_left_gets_its_picture_and_badge_back(self):
        self.focus(NOW_ROW, 0)
        self.window.follow_focus(1000)
        self.window.live_pictures[1] = "/tmp/1-b.jpg"
        self.focus(NOW_ROW, 1)
        self.window.follow_focus(1000)
        left = self.row.getListItem(0)
        self.assertEqual((left.art["thumb"], left.getProperty("live")), ("/tmp/1-b.jpg", "true"))

    def test_a_tile_has_its_services_mark(self):
        self.home_answers()
        self.stub.routes[("GET", "/api/services")] = (200, SERVICES)
        self.stub.routes[("GET", "/api/recordings")] = (200, [recording(1, login="dm:anna", capturing=False, held="break"),
                                                             recording(2)])
        self.window.open_page("home")
        anna, other = self.row.getListItem(0), self.row.getListItem(1)
        mark = anna.getProperty("mark")
        self.assertTrue(os.path.isfile(mark) and os.path.isfile(other.getProperty("mark")))
        self.assertNotEqual(mark, other.getProperty("mark"))
        self.assertEqual(anna.getProperty("state"), "On a break")  # in the service's own words
        # the window draws the latest picture over the focused one: the mark stays where it was
        self.window.live_pictures[1] = "/tmp/1-a.jpg"
        self.focus(NOW_ROW, 0)
        self.window.follow_focus(1000)
        tile = self.window.focused_tile()
        drawn = [i for i in kodi_stubs.Drawn("script-kodeck-main.xml", self.window.properties).images if i[4] == mark]
        self.assertEqual(len(drawn), 1)
        left, top, width, height = drawn[0][:4]
        self.assertEqual((left + width / 2, top + height / 2), (tile["x"] + L.RING + L.ROW_TILE[0] - L.BADGE_INSET - L.MARK / 2,
                                                                tile["y"] + L.RING + L.BADGE_INSET + L.MARK / 2))
        # its state beside it, however long that is
        for size in range(len(items.STATE_WIDTHS)):
            shown = dict(self.window.properties, **{"kodeck.focusstate": "Held", "kodeck.focusstatesize": str(size)})
            badge, = [i for i in kodi_stubs.Drawn("script-kodeck-main.xml", shown).labels if i[4] == "Held"]
            self.assertLess(badge[0] + badge[2], left, size)
        # Tapedeck is asked for its services now and then, not with every look, and not for the settings
        self.window.refresh()
        self.window.open_page("settings")
        self.assertEqual(sum(request[1] == "/api/services" for request in self.stub.requests), 1)

    def test_channels_tell_their_service(self):
        self.stub.routes[("GET", "/api/services")] = (200, SERVICES)
        self.stub.routes[("GET", "/api/channels")] = (200, [{"login": "anna", "display_name": "anna", "recordings": 1},
                                                           {"login": "dm:anna", "display_name": "anna", "recordings": 3}])
        self.stub.routes[("GET", "/api/unscheduled")] = (200, [{"login": "gone:bea", "display_name": "bea", "recordings": 2}])
        self.window.open_page("channels")
        listed = self.window.getControl(L.CHANNELS).items
        self.assertEqual([(item.label, item.label2) for item in listed],
                         [("anna[COLOR FF9A9CA3] · Twitch[/COLOR]", "1 recording"),
                          ("anna[COLOR FF9A9CA3] · Demo[/COLOR]", "3 recordings"), ("bea", "2 recordings")])
        self.assertEqual(len({item.getProperty("mark") for item in listed}), 3)

    def test_a_tiles_picture_has_no_token_in_its_address(self):
        address, put = self.window.pictures.wanted[0]
        self.assertTrue(address.startswith(self.stub.base + "/api/history/1/thumbnail?v="))
        self.assertNotIn("thumb", self.row.getListItem(0).art)
        put("/pictures/1.jpg")
        self.assertEqual(self.row.getListItem(0).art["thumb"], "/pictures/1.jpg")
        self.window.live_pictures[2] = "/live/2.jpg"  # its latest came first: it stays
        self.window.pictures.wanted[1][1]("/pictures/2.jpg")
        self.assertNotIn("thumb", self.row.getListItem(1).art)

    def test_a_page_opened_just_then_isnt_mixed_up(self):
        def slow(handler):
            time.sleep(0.4)
            return 200, [recording(1), recording(2)]
        self.stub.routes[("GET", "/api/recordings")] = slow
        self.window.page = "library"
        self.window.fill(L.GRID, [saved(n) for n in range(50, 60)])
        opening = threading.Thread(target=self.window.open_page, args=("live",))
        opening.start()
        time.sleep(0.15)
        self.window.sync_running([recording(1), recording(2)])  # the look of every 30 s, answered while the page loads
        opening.join()
        self.assertEqual([e["id"] for e in self.window.entries[L.GRID]], [1, 2])
        self.assertEqual(self.window.getControl(L.GRID).size(), 2)

    def test_a_page_gets_the_focus_once_kodi_shows_it(self):
        # Kodi gives none to a list it doesn't show yet, and a page just opened takes a frame
        shown, focused = [], []
        self.addCleanup(setattr, gui.kodi.xbmc, "getCondVisibility", gui.kodi.xbmc.getCondVisibility)
        gui.kodi.xbmc.getCondVisibility = lambda condition: shown.append(condition) or len(shown) > 3
        self.window.setFocusId = lambda control_id: focused.append((control_id, len(shown)))
        self.window.page = "library"
        self.window.fill(L.GRID, [saved(50)])
        self.window.focus_content()
        self.assertEqual(focused, [(L.GRID, 4)])
        self.assertEqual(set(shown), {"Control.IsVisible(%d)" % L.GRID})

    def test_the_looks_go_on_after_an_error(self):
        self.addCleanup(setattr, running, "STATES_SECS", running.STATES_SECS)
        running.STATES_SECS = 0
        states, looks = running.States(self.window), []

        def ask():
            looks.append(1)
            raise OSError("the disk is full")
        states.ask = ask
        states.start()
        self.addCleanup(states.stopped.set)
        end = time.monotonic() + 6
        while len(looks) < 2 and time.monotonic() < end:
            time.sleep(0.05)
        self.assertEqual(len(looks), 2)
        self.assertTrue(any("the disk is full" in line for _, line in kodi_stubs.state.log))

    def test_what_cant_be_played_is_told_before_kodi_tries(self):
        # Kodi's own box says no more than that something failed
        kodi_stubs.answer_boxes(self)
        started = []
        self.addCleanup(setattr, gui.playback, "start", gui.playback.start)
        gui.playback.start = lambda entry, start: started.append((entry["id"], start))
        self.stub.routes[("GET", "/api/history/7/media")] = (404, "The file is gone")
        self.window.play(saved(7), 5.0)
        self.assertEqual((started, self.window.played_from), ([], None))
        self.assertIn("The file is gone", kodi_stubs.state.oks[0])
        self.stub.routes[("GET", "/api/history/7/media")] = (206, b"v")
        self.window.play(saved(7), 5.0)
        self.stub.routes[("GET", "/api/history/1/live.m3u8")] = (200, "#EXTM3U")
        self.window.play(items.from_recording(recording(1)), None)
        self.assertEqual(started, [(7, 5.0), (1, None)])
        self.assertEqual([r[2].get("Range") for r in self.stub.requests if r[1].endswith("/media")], ["bytes=0-0"] * 2)

    def test_the_place_in_a_long_list_stays(self):
        def history(handler):
            query = dict(part.split("=") for part in handler.path.split("?")[1].split("&"))
            top = int(query.get("before", 1000))
            return 200, [saved(n) for n in range(top - 1, max(top - 1 - int(query["limit"]), 869), -1)]
        self.stub.routes[("GET", "/api/history")] = history
        self.window.page, self.window.rows = "library", []
        self.window.load()
        grid = self.window.getControl(L.GRID)
        self.assertEqual(grid.size(), 50)
        self.window.load_more()
        self.window.load_more()
        self.assertEqual((grid.size(), self.window.more), (130, None))
        self.focus(L.GRID, 120)
        playing = self.window.focused_entry()["id"]
        self.window.played_from = L.GRID
        self.window.refresh()
        self.assertEqual((grid.size(), self.window.focused_entry()["id"]), (130, playing))
        self.window.open_page("starred")  # opened anew: its first page
        self.assertEqual(grid.size(), 50)

    def library(self, count=130):
        """The library, with recordings numbered down from 999."""
        def history(handler):
            query = dict(part.split("=") for part in handler.path.split("?")[1].split("&"))
            top = int(query.get("before", 1000))
            return 200, [saved(n) for n in range(top - 1, max(top - 1 - int(query["limit"]), 999 - count), -1)]
        self.stub.routes[("GET", "/api/history")] = history
        self.window.page, self.window.rows, self.window.closing = "library", [], threading.Event()

    def test_loading_more_leaves_the_selected_tile(self):
        self.library()
        self.window.load()
        self.focus(L.GRID, 44)
        self.window.onAction(Action(gui.xbmcgui.ACTION_MOVE_DOWN))
        self.assertEqual((self.window.getControl(L.GRID).size(), self.window.position(L.GRID)), (100, 44))

    def test_what_starts_or_ends_leaves_the_selected_tile(self):
        self.focus(NOW_ROW, 1)
        self.window.sync_running([recording(1), recording(2), recording(3)])
        self.assertEqual(self.window.position(NOW_ROW), 1)
        self.window.sync_running([recording(1), recording(3)])  # the selected one ended: the one in its place
        self.assertEqual((self.window.position(NOW_ROW), self.window.focused_entry()["id"]), (1, 3))
        self.window.sync_running([recording(1)])
        self.assertEqual(self.window.position(NOW_ROW), 0)

    def home_answers(self, running=(), continued=(5,), latest=(5, 6)):
        self.stub.routes[("GET", "/api/recordings")] = (200, [recording(n) for n in running])
        self.stub.routes[("GET", "/api/continue")] = (200, [saved(n) for n in continued])
        self.stub.routes[("GET", "/api/history")] = (200, [saved(n) for n in latest])
        self.window.closing = threading.Event()

    def test_the_focus_leaves_a_row_before_it_goes(self):
        # Kodi hides a row without tiles, and would open the sidebar with the focus it takes from it
        self.home_answers(running=(1,))
        self.window.refresh()
        self.focus(NOW_ROW, 0)
        self.home_answers()
        emptied, reset = [], self.row.reset
        self.row.reset = lambda: (emptied.append(self.window.getFocusId()), reset())
        self.window.refresh()
        self.assertEqual((emptied, self.window.getFocusId(), self.window.rows),
                         ([L.ROW_LISTS[1]], L.ROW_LISTS[1], list(L.ROW_LISTS[1:])))

    def test_moving_about_while_the_page_is_loaded_again_counts(self):
        self.library()
        self.window.load()
        self.focus(L.GRID, 2)
        history = self.stub.routes[("GET", "/api/history")]

        def meanwhile(handler):
            self.focus(L.GRID, 7)
            return history(handler)
        self.stub.routes[("GET", "/api/history")] = meanwhile
        self.window.refresh()
        self.assertEqual((self.window.position(L.GRID), self.window.getFocusId()), (7, L.GRID))

    def test_the_sidebar_keeps_the_focus_after_playback(self):
        self.library()
        self.window.load()
        self.window.ready, self.window.played_from = True, L.GRID
        self.window.refresh = lambda delay=0: None  # it comes after a moment
        self.window.onInit()
        self.assertEqual(self.window.getFocusId(), L.GRID)  # Kodi had focused the sidebar as the window came back
        self.window.setFocusId(L.SIDEBAR_LIST)
        del self.window.refresh
        self.window.refresh()
        self.assertEqual(self.window.getFocusId(), L.SIDEBAR_LIST)

    def test_the_selected_recording_is_followed_where_it_went(self):
        # what was watched just now comes first in Continue watching
        self.home_answers(continued=(5, 6, 7))
        self.window.refresh()
        self.focus(L.ROW_LISTS[1], 2)
        self.home_answers(continued=(7, 5, 6))
        self.window.refresh()
        self.assertEqual((self.window.position(L.ROW_LISTS[1]), self.window.focused_entry()["id"]), (0, 7))

    def test_the_latest_pictures_come_side_by_side(self):
        """One after another, the last of several would be there half a minute later on a slow network."""
        def slow(handler):
            time.sleep(0.25)
            return 200, b"picture"
        for n in range(1, 6):
            self.stub.routes[("GET", "/api/history/%d/thumbnail" % n)] = slow
        self.stub.routes[("GET", "/api/history/3/thumbnail")] = (404, "none yet")
        self.window.fill(NOW_ROW, [items.from_recording(recording(n)) for n in range(1, 6)])
        states = running.States(self.window)
        self.window.live_pictures[1] = "before.jpg"
        began = time.monotonic()
        fetched = states.pictures()
        self.assertLess(time.monotonic() - began, 0.7)
        self.assertEqual(sorted(fetched), [1, 2, 4, 5])
        self.assertEqual((self.window.live_pictures, states.replaced), (fetched, ["before.jpg"]))
        self.assertEqual(len(set(fetched.values())), 4)
        states.stopped.set()
        self.assertEqual(states.pictures(), {})

    def test_a_page_says_so_where_the_answer_isnt_tapedecks(self):
        """Another server at its address, or a Tapedeck of another time."""
        self.stub.routes[("GET", "/api/history")] = (200, {"hello": "world"})
        self.window.open_page("library")
        self.assertIn("Is the address right", self.window.getProperty("kodeck.empty"))
        self.assertTrue(self.window.failed)
        self.assertIn("Traceback", self.kodi.log[-1][1])
        self.window.refresh()  # behind what it shows: that stays
        self.assertIn("Is the address right", self.window.getProperty("kodeck.empty"))
        self.stub.routes[("GET", "/api/history")] = (200, [saved(4), saved(5)])
        self.window.refresh()
        self.assertEqual((self.window.getProperty("kodeck.empty"), self.window.getControl(L.GRID).size()), ("", 2))
        self.stub.routes[("GET", "/api/history")] = (200, [saved(6), {"hello": "world"}])
        self.window.refresh()
        self.assertEqual((self.window.getProperty("kodeck.empty"), self.window.getControl(L.GRID).size()), ("", 2))
        self.assertEqual([e["id"] for e in self.window.entries[L.GRID]], [4, 5])

    def test_a_message_has_the_page_to_itself(self):
        # Home couldn't be loaded: its rows of before stood behind the text
        self.window.setFocusId(L.SIDEBAR_LIST)
        self.window.open_page("home")
        self.assertTrue(self.window.getProperty("kodeck.empty"))
        self.assertEqual(self.window.getFocusId(), L.SIDEBAR_LIST)
        tree = ElementTree.parse(os.path.join(kodi_stubs.PLUGIN, "resources/skins/default/1080i/script-kodeck-main.xml"))
        controls = {int(c.get("id")): c for c in tree.iter("control") if c.get("id")}
        for control_id in L.ROW_GROUPS + (L.GRID, L.CHANNELS):
            self.assertIn("String.IsEmpty(Window.Property(kodeck.empty))",
                          " ".join(v.text for v in controls[control_id].findall("visible")), control_id)
        # it can be read beside the open sidebar too, whose shade is over the page: there it is drawn once more, over that
        drawn = [c for c in tree.getroot().find("controls") if (c.findtext("label") or "").count("kodeck.empty")]
        shade = next(c for c in tree.getroot().find("controls") if c.find("texture") is not None and
                     c.find("texture").get("colordiffuse") == "B0000000")
        order = list(tree.getroot().find("controls"))
        self.assertEqual([order.index(c) > order.index(shade) for c in drawn], [False, True])
        self.assertGreaterEqual(int(drawn[1].findtext("left")), L.SIDEBAR_OPEN)
        # and once the page is there again, so are they
        self.home_answers()
        self.window.refresh()
        self.assertEqual(self.window.getProperty("kodeck.empty"), "")

    def test_a_page_that_takes_a_while_says_so(self):
        self.addCleanup(setattr, gui, "HINT_AFTER", gui.HINT_AFTER)
        gui.HINT_AFTER = 0.1
        said = []

        def slow(handler):
            said.append(self.window.getProperty("kodeck.empty"))
            time.sleep(0.4)
            said.append(self.window.getProperty("kodeck.empty"))
            return 200, [saved(5)]
        self.stub.routes[("GET", "/api/continue")] = slow
        self.window.open_page("continue")
        self.assertEqual(said, ["", "Loading …"])
        self.assertEqual(self.window.getProperty("kodeck.empty"), "")
        self.stub.routes[("GET", "/api/continue")] = (200, [saved(5)])
        self.window.open_page("continue")
        time.sleep(0.2)
        self.assertEqual(self.window.getProperty("kodeck.empty"), "")  # a quick one doesn't, nor afterwards

    def test_homes_other_rows_follow_too(self):
        self.home_answers(running=(1, 2))
        self.window.refresh()
        self.focus(L.ROW_LISTS[2], 1)
        kept, untouched = self.window.focused_entry()["id"], self.window.getControl(L.ROW_LISTS[1]).getListItem(0)
        self.assertFalse(self.window.sync_home([saved(5)], [saved(9), saved(5), saved(6)]))  # one was saved just now
        self.assertEqual(([e["id"] for e in self.window.entries[L.ROW_LISTS[2]]], self.window.focused_entry()["id"]),
                         ([9, 5, 6], kept))
        self.assertIs(self.window.getControl(L.ROW_LISTS[1]).getListItem(0), untouched)
        self.assertTrue(self.window.sync_home([], [saved(9)]))  # a row goes: the page is laid out anew
        self.window.page = "library"
        self.assertFalse(self.window.sync_home([], []))  # another page by now

    def test_a_page_is_loaded_again_once_the_device_woke_up(self):
        states, refreshed = running.States(self.window), []
        self.window.refresh = refreshed.append
        states.look_after_sleep()
        self.assertEqual(refreshed, [])
        states.looked_at -= 3600  # the clock went on, this thread didn't
        states.look_after_sleep()
        states.look_after_sleep()
        self.assertEqual(refreshed, [running.NETWORK_BACK])

    def test_a_page_that_comes_after_the_window_closed_is_left_alone(self):
        self.window.closing = threading.Event()

        def closing(handler):
            self.window.closing.set()
            return 200, [saved(9)]
        self.stub.routes[("GET", "/api/history")] = closing
        self.window.page = "library"
        self.window.fill(L.GRID, [saved(50)])
        self.window.refresh()
        self.assertEqual([e["id"] for e in self.window.entries[L.GRID]], [50])
        self.stub.requests.clear()
        self.window.refresh(5)  # and one that waited isn't begun
        self.assertEqual(self.stub.requests, [])

    def test_a_page_that_cant_be_loaded_shows_no_other_pages_tiles(self):
        self.window.fill(L.GRID, [saved(50)])
        self.window.open_page("starred")  # the server has no such answer
        self.assertEqual(self.window.getControl(L.GRID).size(), 0)
        self.assertTrue(self.window.getProperty("kodeck.empty"))

    def test_kodis_home_key_ends_the_window(self):
        # Kodi forgets the way back to it: it would go on behind Kodi's home, and ask Tapedeck, one more with each time
        preview = previews.Preview(self.window)
        preview.start()
        self.addCleanup(preview.stopped.set)
        self.kodi.window_id = 10004  # Kodi's settings, say: Back leads from there to it
        self.assertFalse(self.window.closed.wait(1.0))
        self.kodi.conditions["Player.HasVideo"] = True  # Kodi's own player may go on behind its home
        self.kodi.window_id = 10000
        self.assertTrue(self.window.closed.wait(4))

    def test_a_window_that_ends_late_leaves_the_next_ones_pictures(self):
        first, second = running.States(self.window), running.States(self.window)
        for states in (first, second):
            states.start()
            self.addCleanup(states.stopped.set)
        end = time.monotonic() + 3
        while not os.path.isdir(second.folder) and time.monotonic() < end:
            time.sleep(0.02)
        path = os.path.join(second.folder, "1-1.jpg")
        with open(path, "wb") as f:
            f.write(b"picture")
        first.stopped.set()
        first.join(5)
        self.assertTrue(os.path.exists(path))

    def test_the_latest_pictures_are_fetched_to_local_files(self):
        states = running.States(self.window)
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
