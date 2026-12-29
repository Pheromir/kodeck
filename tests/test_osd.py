import json
import os
import time
import unittest
from unittest.mock import patch

from . import kodi_stubs

kodi_stubs.install()

from kodeck import layout as L  # noqa: E402
from kodeck import chatview, live, osd, progress, session, timeline  # noqa: E402
from kodeck.api import Client  # noqa: E402

from .stub_server import StubServer  # noqa: E402

NOW = 1_765_000_000
ENTRY = {
    "id": 7, "login": "vexa", "display_name": "VexaPlays", "title": "Speedruns", "status": "done",
    "started_at": NOW - 7200, "ended_at": NOW - 3600, "missing": 0, "resolution": "1080p60", "previews": 0,
    "chapters": [{"start": 0, "end": 600, "title": "Intro"}, {"start": 600, "end": 3600, "title": "Any%"}],
    "titles": [{"start": 0, "end": 3600, "title": "Speedruns all day"}],
    "viewers": [[0, 100], [60, 120], [120, 140]], "gaps": [],
}
HEAT = {"bucket": 30, "counts": [10] * 120, "paid": [],
        "highlights": [{"at": 1500, "from": 1490, "to": 1530, "strength": 3.5}]}


def chat_lines(dialog):
    """The chat's lines as shown, top to bottom."""
    labels, _ = kodi_stubs.chat_drawn(dialog.theater, dict(dialog.properties))
    return [text for _, _, text in sorted(labels, key=lambda label: label[1])]


def wait_for(condition, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.02)
    return False


class Action:
    def __init__(self, action_id):
        self.action_id = action_id

    def getId(self):
        return self.action_id


class OsdTest(unittest.TestCase):
    look = osd.Osd

    def setUp(self):
        self.kodi = kodi_stubs.reset()
        kodi_stubs.answer_boxes(self)
        self.bookmarks = []

        def add_bookmark(handler):
            body = json.loads(self.stub.requests[-1][3])
            self.bookmarks.append({"id": len(self.bookmarks) + 1, "at": body["at"], "note": body["note"]})
            return 200, {"id": len(self.bookmarks)}

        self.stub = StubServer({
            ("GET", "/api/history/7"): (200, ENTRY),
            ("GET", "/api/history/7/heatmap"): (200, HEAT),
            ("GET", "/api/history/7/bookmarks"): lambda handler: (200, self.bookmarks),
            ("POST", "/api/history/7/bookmarks"): add_bookmark,
            ("GET", "/api/history/7/chat"): (200, [{"at": 95, "user": "a", "text": "hi", "color": ""},
                                                  {"at": 100, "user": "b", "text": "yo", "color": "#1E90FF"}]),
        })
        self.addCleanup(self.stub.close)
        # no emotes: they would ask other services (see test_chatlines for them)
        self.kodi.settings.update(server_url=self.stub.base, token="tok", own_player="true", seek_accelerate="true",
                                  chat_emotes="off")
        self.kodi.player.update(time=100.0, total=3600.0)
        self.dialog = self.look(self.look.XML, "", "default", "1080i")
        self.dialog.client, self.dialog.entry = Client(self.stub.base, "tok"), dict(ENTRY)
        self.dialog.onInit()
        self.addCleanup(self.dialog.finish)
        self.assertTrue(wait_for(lambda: self.dialog.length == 3600.0 and self.dialog.heat))

    def prop(self, key):
        return self.dialog.getProperty(key)

    def images(self):
        """The pictures the window shows, by where they are."""
        return {image[:4]: image[4] for image in kodi_stubs.Drawn(self.look.XML, dict(self.dialog.properties)).images}

    def test_whose_channel_it_is(self):
        self.assertTrue(wait_for(lambda: self.prop("kodeck.channel") == "VexaPlays[COLOR FF9A9CA3] · Twitch[/COLOR]"))
        self.assertTrue(os.path.isfile(self.prop("kodeck.mark")))
        self.assertIn(self.prop("kodeck.mark"), self.images().values())

    def test_the_end_is_told_as_kodis_clock_tells_the_time(self):
        """With 12 hours or 24, as the viewer set Kodi: the clock stands right above."""
        for finish in ("11:30 PM", "23:30"):
            self.kodi.player["finish"] = finish
            self.assertTrue(wait_for(lambda finish=finish: self.prop("kodeck.ends") == "Ends at " + finish), finish)
        self.kodi.player["finish"] = ""  # Kodi doesn't know it yet
        self.assertTrue(wait_for(lambda: self.prop("kodeck.ends") == ""))

    def test_shows_the_recording_and_where_it_plays(self):
        # the heatmap comes from the worker: the tick after it has the chat's rate too
        self.assertTrue(wait_for(lambda: "messages" in self.prop("kodeck.stats")))
        self.assertTrue(self.prop("kodeck.channel").startswith("VexaPlays"))
        self.assertEqual(self.prop("kodeck.title"), "Speedruns all day")
        self.assertEqual(self.prop("kodeck.chapter"), "Intro")
        self.assertEqual(self.prop("kodeck.position"), "1:40")
        self.assertEqual(self.prop("kodeck.remaining"), "-58:20")
        self.assertEqual(self.prop("kodeck.stats"), "120 viewers · 20 messages/min")
        self.assertAlmostEqual(self.dialog.getControl(L.OSD_PROGRESS).percent, 100 / 36)
        # the timeline's picture over the track, and the knob on it
        frame, images = self.look.frame, self.images()
        self.assertTrue(images[(frame.x, frame.timeline_y, frame.width, L.OSD_TIMELINE_HEIGHT)].endswith(".png"))
        self.assertIn((frame.at(1 / 36) - L.OSD_KNOB_SIZE // 2, frame.track_y - 7, L.OSD_KNOB_SIZE, L.OSD_KNOB_SIZE), images)
        self.assertEqual(len(self.dialog.getControl(L.OSD_BUTTONS).items), len(L.osd_buttons(self.look.theater, False)))

    def test_player_keys_are_kodis(self):
        # Kodi pauses and stops itself, also with these windows in front: they only show the controls
        self.dialog.onAction(Action(12))
        self.assertFalse(self.kodi.player["paused"])
        self.assertEqual(self.prop("kodeck.osd"), "1")

    def test_buttons_have_the_chat(self):
        self.assertIn("chat", [i.getProperty("action") for i in self.dialog.getControl(L.OSD_BUTTONS).items])

    def test_left_and_right_jump_while_the_controls_are_hidden(self):
        self.dialog.onAction(Action(osd.RIGHT))
        self.assertEqual(self.kodi.player["seeks"], [110.0])
        self.assertEqual(self.prop("kodeck.osd"), "1")  # shown for a moment
        self.dialog.show_osd(False)
        self.dialog.onAction(Action(osd.LEFT))
        self.assertEqual(self.kodi.player["seeks"][-1], 100.0)

    def test_a_key_or_click_as_playback_ends_is_no_error(self):
        """Kodi then has no place in the video to tell or to go to, and raises; its log would show an error of Kodeck's."""
        self.dialog.show_osd()
        self.kodi.player["playing"] = False
        for key in (osd.RIGHT, osd.LEFT, osd.CHAPTER_FORWARD, osd.CHAPTER_BACK):
            self.dialog.onAction(Action(key))
        for name in ("back", "forward", "previous", "next", "highlight", "bookmark"):
            self.dialog.getControl(L.OSD_BUTTONS).selectItem(list(self.dialog.buttons).index(name))
            self.dialog.onClick(L.OSD_BUTTONS)
        self.assertEqual((self.kodi.player["seeks"], self.bookmarks), ([], []))

    def test_an_error_while_it_plays_isnt_hidden(self):
        with patch.object(self.dialog, "jump", side_effect=RuntimeError("something else")):
            with self.assertRaises(RuntimeError):
                self.dialog.onAction(Action(osd.RIGHT))

    def test_pressed_in_a_row_each_one_jumps(self):
        # the controls that a jump shows for a moment weren't asked for: the next press moved their cursor, which waits for OK
        for _ in range(3):
            self.dialog.onAction(Action(osd.RIGHT))
        self.assertEqual((self.kodi.player["seeks"], self.prop("kodeck.seeking")), ([110.0, 120.0, 130.0], ""))
        self.dialog.onAction(Action(osd.LEFT))
        self.assertEqual(self.kodi.player["seeks"][-1], 120.0)
        self.dialog.onAction(Action(osd.UP))  # now they are asked for
        self.dialog.onAction(Action(osd.RIGHT))
        self.assertEqual((self.kodi.player["seeks"][-1], self.prop("kodeck.seeking")), (120.0, "1"))

    def test_a_jump_counts_from_where_the_last_one_went(self):
        # Kodi says for a moment yet where it was before
        self.addCleanup(setattr, osd.xbmc.Player, "getTime", osd.xbmc.Player.getTime)
        osd.xbmc.Player.getTime = lambda player: 100.0
        for _ in range(3):
            self.dialog.onAction(Action(osd.RIGHT))
        self.assertEqual(self.kodi.player["seeks"], [110.0, 120.0, 130.0])
        self.dialog.jumped_at -= 5
        self.dialog.onAction(Action(osd.RIGHT))
        self.assertEqual(self.kodi.player["seeks"][-1], 110.0)

    def test_a_cursor_left_alone_goes(self):
        self.addCleanup(setattr, osd, "FORGET_SEEK", osd.FORGET_SEEK)
        osd.FORGET_SEEK = 0.4
        self.dialog.onClick(L.OSD_SEEKBAR)
        self.kodi.conditions["Player.Paused"] = True  # one who paused looks at the frames, and takes their time
        self.assertTrue(wait_for(lambda: self.dialog.paused))
        self.dialog.onAction(Action(osd.RIGHT))
        time.sleep(0.8)
        self.assertEqual(self.prop("kodeck.seeking"), "1")
        self.kodi.conditions["Player.Paused"] = False
        self.assertTrue(wait_for(lambda: self.prop("kodeck.seeking") == ""))
        self.assertEqual(self.kodi.player["seeks"], [])

    def test_seeking_on_the_track(self):
        self.dialog.onClick(L.OSD_SEEKBAR)  # OK shows the controls
        self.assertEqual(self.prop("kodeck.osd"), "1")
        for _ in range(3):
            self.dialog.onAction(Action(osd.RIGHT))
        self.assertEqual(self.prop("kodeck.seektime"), "2:10")
        self.assertEqual(self.kodi.player["seeks"], [])
        frame = self.look.frame
        self.assertIn((frame.at(130 / 3600) - 2, frame.timeline_y - 8, 4, L.OSD_TIMELINE_HEIGHT + 8), self.images())
        self.dialog.onClick(L.OSD_SEEKBAR)  # OK seeks there
        self.assertEqual(self.kodi.player["seeks"], [130.0])
        self.assertEqual(self.prop("kodeck.seeking"), "")

    def test_held_keys_seek_further(self):
        self.dialog.onClick(L.OSD_SEEKBAR)
        for _ in range(8):
            self.dialog.move_seek(1)
        self.assertEqual(self.dialog.seeking, 100 + 4 * 10 + 4 * 30)

    def test_every_step_the_same_when_turned_off(self):
        self.dialog.accelerate = False
        self.dialog.onClick(L.OSD_SEEKBAR)
        for _ in range(8):
            self.dialog.move_seek(1)
        self.assertEqual(self.dialog.seeking, 100 + 8 * 10)

    def test_back_cancels_a_seek_then_hides_then_stops(self):
        self.dialog.onClick(L.OSD_SEEKBAR)
        self.dialog.onAction(Action(osd.RIGHT))
        self.dialog.onAction(Action(osd.CLOSE[1]))
        self.assertEqual(self.prop("kodeck.seeking"), "")
        self.assertEqual(self.prop("kodeck.osd"), "1")
        self.dialog.onAction(Action(osd.CLOSE[1]))
        self.assertEqual(self.prop("kodeck.osd"), "")
        self.assertEqual(self.kodi.player["stops"], 0)
        self.dialog.onAction(Action(osd.CLOSE[1]))
        self.assertEqual(self.kodi.player["stops"], 1)
        self.assertEqual(self.kodi.player["seeks"], [])

    def test_chapter_keys_and_buttons(self):
        self.dialog.onAction(Action(osd.CHAPTER_FORWARD))
        self.assertEqual(self.kodi.player["seeks"], [600])
        self.dialog.press("highlight")
        self.assertEqual(self.kodi.player["seeks"][-1], 1500)
        self.dialog.press("previous")
        self.assertEqual(self.kodi.player["seeks"][-1], 600)

    def test_moments_list(self):
        self.kodi.choices.append(2)
        self.dialog.press("moments")
        labels, preselect = self.kodi.selects[0]
        self.assertEqual(labels, [("Chapter: Intro", "0:00"), ("Chapter: Any%", "10:00"), ("Highlight: 3.5× the chat", "25:00")])
        self.assertEqual(preselect, 0)
        self.assertEqual(self.kodi.player["seeks"], [1500.0])

    def test_kodis_settings_dialogs(self):
        self.kodi.choices.append(0)
        self.dialog.press("settings")
        labels, _ = self.kodi.selects[0]
        self.assertEqual(labels, [("Video", ""), ("Audio", ""), ("Subtitles", "")])
        self.assertIn("ActivateWindow(osdvideosettings)", self.kodi.builtins)
        self.dialog.press("settings")  # cancelled: nothing opens
        self.assertEqual(len([b for b in self.kodi.builtins if b.startswith("ActivateWindow")]), 1)

    def test_bookmark(self):
        self.dialog.press("bookmark")  # saved on the worker, not while the key's thread waits
        self.assertTrue(wait_for(lambda: self.kodi.notifications == ["Bookmark set at 1:40"]))
        self.assertEqual(self.bookmarks, [{"id": 1, "at": 100.0, "note": ""}])
        self.assertEqual(self.dialog.bookmarks, self.bookmarks)

    def test_chat(self):
        self.assertEqual(self.prop("kodeck.chat"), "")
        self.dialog.press("chat")
        self.assertEqual(self.kodi.settings["osd_chat"], "true")
        self.assertTrue(wait_for(lambda: len(chat_lines(self.dialog)) == 2))
        self.assertIn("[B]b[/B]", chat_lines(self.dialog)[1])  # the newest at the bottom
        requests = [r[1] for r in self.stub.requests if r[1].startswith("/api/history/7/chat")]
        self.assertIn("from=100.0", requests[0])
        self.assertIn("earlier=40", requests[0])

    def test_home_stops_playback(self):
        # Kodi goes to its home window without asking the player's window
        self.kodi.window_id = 10000
        self.assertTrue(self.dialog.closed.wait(5))
        self.assertEqual(self.kodi.player["stops"], 1)
        self.assertFalse(self.dialog.reopen)

    def test_kodi_isnt_waited_for_as_it_stops_or_pauses(self):
        # Kodi's Player.stop holds Python up until playback ended: nothing in the service runs, and Kodi may wait for a
        # part of the video that the service is to pass on
        self.dialog.press("playpause")
        self.dialog.press("stop")
        self.assertEqual(self.kodi.builtins, ["PlayerControl(Play)", "PlayerControl(Stop)"])
        folder = os.path.dirname(osd.__file__)
        for name in os.listdir(folder):
            if name.endswith(".py"):
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    self.assertNotRegex(f.read(), r"[Pp]layer(\(\))?\.(stop|pause)\(\)", name)

    def test_kodis_fullscreen_video_brings_the_controls_back(self):
        self.kodi.window_id = 12005
        self.assertTrue(self.dialog.closed.wait(5))
        self.assertEqual(self.kodi.player["stops"], 0)
        self.assertTrue(self.dialog.reopen)

    def test_the_ticker_survives_what_goes_wrong(self):
        calls = []

        def broken(position):
            calls.append(position)
            raise TypeError("something unforeseen")

        self.dialog.show_position = broken
        self.assertTrue(wait_for(lambda: len(calls) >= 3))  # tick after tick, though each fails
        errors = [m for level, m in self.kodi.log if "something unforeseen" in m]
        self.assertEqual(len(errors), 1)  # and the same error is logged once, not four times a second

    def test_the_chat_is_asked_for_again_after_an_error(self):
        chatview.RETRY = 0.3
        self.addCleanup(setattr, chatview, "RETRY", 30)
        chat = self.stub.routes[("GET", "/api/history/7/chat")]
        self.stub.routes[("GET", "/api/history/7/chat")] = (502, "Bad gateway")
        self.dialog.chat.feed = timeline.ChatFeed(self.dialog.chat.fetch)  # theater mode has fetched it already
        if not self.look.theater:
            self.dialog.press("chat")
        self.assertTrue(wait_for(lambda: self.prop("kodeck.chatnote") == "The chat can't be reached right now"))
        self.stub.routes[("GET", "/api/history/7/chat")] = chat
        self.assertTrue(wait_for(lambda: len(chat_lines(self.dialog)) == 2))
        self.assertEqual(self.prop("kodeck.chatnote"), "")

    def test_titles_lose_kodis_formatting(self):
        self.dialog.entry["titles"] = [{"start": 0, "end": 3600, "title": "[COLOR red]LOUD[/COLOR] [EN] run"}]
        self.assertTrue(wait_for(lambda: self.prop("kodeck.title") == "LOUD [EN] run"))

    def test_closed_before_it_opened(self):
        dialog = self.look(self.look.XML, "", "default", "1080i")
        dialog.finish()  # playback stopped just then: nothing to end

    def test_a_channels_picture_comes_without_the_token(self):
        self.stub.routes[("GET", "/api/channels/vexa/avatar")] = (200, b"\x89PNG picture")
        self.dialog.entry["profile_image_url"] = "/api/channels/vexa/avatar?v=1"
        self.dialog.show_entry()
        self.assertTrue(wait_for(lambda: self.prop("kodeck.avatar").endswith(".png")))
        self.assertNotIn("tok", os.path.basename(self.prop("kodeck.avatar")))
        self.assertFalse(self.prop("kodeck.avatar").startswith("http"))

    def test_closes_once_playback_stops(self):
        closed = self.dialog.closed
        self.kodi.player["playing"] = False
        self.assertTrue(closed.wait(5))


class TheaterTest(OsdTest):
    """Theater mode: the same controls, over the video at the left, with the chat always in its column."""

    look = osd.Theater

    # the chat is always on: no button for it
    test_chat = None
    test_buttons_have_the_chat = None

    def test_shows_the_recording_and_where_it_plays(self):
        super().test_shows_the_recording_and_where_it_plays()
        actions = [i.getProperty("action") for i in self.dialog.getControl(L.OSD_BUTTONS).items]
        self.assertNotIn("chat", actions)
        self.assertIn("theater", actions)

    def test_the_chat_is_always_there(self):
        self.assertEqual(self.prop("kodeck.chat"), "1")
        self.assertEqual(self.prop("kodeck.osd"), "")  # the controls only when wanted
        self.assertTrue(wait_for(lambda: len(chat_lines(self.dialog)) == 2))

    def test_theater_button_switches_back(self):
        self.dialog.press("theater")
        self.assertTrue(self.dialog.switch)
        self.assertTrue(self.dialog.closed.is_set())


class LiveTest(unittest.TestCase):
    """A running recording: its live playlist reaches its last part only, a snapshot the rest."""

    def setUp(self):
        self.kodi = kodi_stubs.reset()
        self.stub = StubServer({
            ("GET", "/api/history/7/heatmap"): (200, HEAT),
            ("GET", "/api/history/7/bookmarks"): (200, []),
            ("GET", "/api/history/7"): lambda handler: (200, self.entry),
        })
        self.addCleanup(self.stub.close)
        self.kodi.settings.update(server_url=self.stub.base, token="tok")
        self.kodi.player.update(time=3500.0, total=3590.0)
        osd.kodi.note_service(18999, "s3cret")
        self.kodi.conditions["System.AddonIsEnabled(inputstream.adaptive)"] = True
        osd.xbmc.Player.playing_file = "http://127.0.0.1:18999/s3cret/live/7.m3u8"
        self.addCleanup(setattr, osd.xbmc.Player, "playing_file", "")
        self.entry = dict(ENTRY, status="recording", ended_at=None, started_at=int(time.time()) - 3600)
        self.stall = False
        test = self
        osd.PROXY = type("Proxy", (), {"last_part": {7: 1800.0}, "length": {7: 3590.0}, "ended": set(),
                                       "stalled": lambda proxy, history_id, after: test.stall})()
        self.addCleanup(setattr, osd, "PROXY", None)
        self.played = []
        osd.xbmc.Player.play = lambda player, path, item=None: self.played.append((path, item))
        self.addCleanup(delattr, osd.xbmc.Player, "play")

    def open(self, **extra):
        if extra.get("snapshot"):
            osd.xbmc.Player.playing_file = "http://127.0.0.1:18999/s3cret/snapshot/7.m3u8"
        dialog = osd.Osd(osd.Osd.XML, "", "default", "1080i")
        dialog.client, dialog.entry = Client(self.stub.base, "tok"), dict(self.entry)
        for key, value in extra.items():
            setattr(dialog, key, value)
        dialog.onInit()
        self.addCleanup(dialog.finish)
        return dialog

    def started(self):
        return json.loads(self.kodi.window[osd.kodi.PLAYING])

    def test_go_live_button(self):
        dialog = self.open()
        self.assertIn("live", [i.getProperty("action") for i in dialog.getControl(L.OSD_BUTTONS).items])
        dialog.press("live")
        self.assertEqual(self.kodi.player["seeks"], [3582.0])

    def test_seeking_into_an_earlier_part_plays_a_snapshot(self):
        dialog = self.open()
        dialog.seek(600)
        # through the plugin's address, which resolves to the service's snapshot (see test_router)
        self.assertEqual(self.played[0][0], "plugin://plugin.video.kodeck/play?id=7&from=600.0&snapshot=1")
        self.assertEqual(self.kodi.player["seeks"], [])
        dialog.seek(2000)  # nothing more while it starts anew
        self.assertEqual(len(self.played), 1)

    def test_a_start_anew_that_fails_leaves_the_player_as_it_was(self):
        # Tapedeck didn't answer just then: what played goes on, and its player showed nothing and took no seek any more
        self.addCleanup(setattr, live, "RESTART_FOR", live.RESTART_FOR)
        for told in (True, False):
            live.RESTART_FOR = 60 if told else 0.5
            dialog = self.open()
            dialog.seek(600)
            self.kodi.player["time"] = 2000.0
            time.sleep(0.4)
            self.assertNotEqual(dialog.getProperty("kodeck.position"), "33:20")
            if told:
                self.kodi.window[osd.kodi.PLAY_FAILED] = "1"  # as the plugin says that didn't get what plays
            self.assertTrue(wait_for(lambda at=dialog: at.getProperty("kodeck.position") == "33:20"), told)
            dialog.seek(2500)
            self.assertEqual(self.kodi.player["seeks"][-1], 2500)
            self.kodi.player.update(time=3500.0, seeks=[])
            dialog.finish()

    def test_seeking_in_the_last_part_stays_live(self):
        self.open().seek(2500)
        self.assertEqual(self.kodi.player["seeks"], [2500])
        self.assertEqual(self.played, [])

    def test_a_snapshot_goes_live_before_it_ends(self):
        self.kodi.player.update(time=3575.0, total=3590.0)
        self.open(snapshot=True)
        self.assertTrue(wait_for(lambda: self.played))
        self.assertEqual(self.played[0][0], "plugin://plugin.video.kodeck/play?id=7&from=3575.0")

    def test_live_from_the_snapshot(self):
        self.kodi.player.update(time=600.0, total=3000.0)
        dialog = self.open(snapshot=True)
        dialog.press("live")
        self.assertEqual(self.played[0][0], "plugin://plugin.video.kodeck/play?id=7")

    def test_its_length_is_the_playlists(self):
        # Tapedeck's own counts on while the stream is away
        dialog = self.open()
        self.assertTrue(wait_for(lambda: dialog.length == 3590.0))

    def test_pauses_before_the_end_while_it_doesnt_grow(self):
        self.kodi.player.update(time=3586.0)
        self.kodi.frame = (bytes([10, 200, 40, 255]), 16 / 9.0)
        self.stall = True
        dialog = self.open()
        self.assertTrue(wait_for(lambda: self.kodi.player["paused"]))
        self.assertEqual(dialog.getProperty("kodeck.held"), "1")
        # why, over the picture rather than in a notification one may miss: Tapedeck's state, here none of its own
        self.assertEqual(self.kodi.notifications, [])
        self.assertEqual((dialog.getProperty("kodeck.heldstate"), dialog.getProperty("kodeck.heldwarn")),
                         ("The stream is away: Tapedeck waits for it to come back", ""))
        # and the frame it stopped at, in grey
        self.assertTrue(wait_for(lambda: dialog.getProperty("kodeck.heldstill")))
        still = dialog.getProperty("kodeck.heldstill")
        self.assertTrue(os.path.exists(still))
        self.assertEqual(self.kodi.captures, [(640, 360)])
        # it grows again: on it goes, the frame gone
        self.kodi.conditions["Player.Paused"] = True
        osd.PROXY.length[7] = 3650.0
        self.assertTrue(wait_for(lambda: not self.kodi.player["paused"]))
        self.assertEqual((dialog.getProperty("kodeck.held"), dialog.getProperty("kodeck.heldstill")), ("", ""))
        self.assertFalse(os.path.exists(still))

    def test_while_it_waits_it_shows_tapedecks_state(self):
        self.kodi.player.update(time=3586.0)
        self.entry["live"] = {"capturing": False, "saved_at": int(time.time()) + 250}
        self.stall = True
        dialog = self.open()
        self.assertTrue(wait_for(lambda: dialog.getProperty("kodeck.heldwarn") == "1"))
        self.assertTrue(dialog.getProperty("kodeck.heldstate").startswith("Reconnecting · 4:"))
        # no frame from Kodi: the message over the paused video
        self.assertEqual(dialog.getProperty("kodeck.heldstill"), "")

    def test_waits_at_once_where_tapedeck_says_the_stream_is_away(self):
        # opened during a private show: the end came before the playlist could show that it doesn't grow
        self.kodi.player.update(time=3586.0)
        self.entry["live"] = {"capturing": False, "held": "private", "saved_at": None}
        dialog = self.open()
        self.assertTrue(wait_for(lambda: self.kodi.player["paused"]))
        self.assertEqual(dialog.getProperty("kodeck.heldstate"), "Private show")
        # captured again, and grown: on it goes
        self.kodi.conditions["Player.Paused"] = True
        self.entry["live"] = {"capturing": True, "held": None}
        osd.PROXY.length[7] = 3650.0
        self.assertTrue(wait_for(lambda: not self.kodi.player["paused"]))

    def test_a_manual_pause_survives_a_stall(self):
        self.kodi.player.update(time=3586, paused=True)
        self.kodi.conditions["Player.Paused"] = self.stall = True
        dialog = self.open()
        self.assertTrue(wait_for(lambda: dialog.running.held))
        osd.PROXY.length[7] = 3650
        self.assertTrue(wait_for(lambda: not dialog.running.held))
        self.assertTrue(self.kodi.player["paused"])
        self.assertNotIn("PlayerControl(Play)", self.kodi.builtins)

    def test_manual_controls_take_over_from_an_automatic_pause(self):
        self.kodi.player.update(time=3586)
        self.stall = True
        dialog = self.open()
        self.assertTrue(wait_for(lambda: self.kodi.player["paused"]))
        dialog.press("playpause")
        dialog.press("playpause")
        self.kodi.conditions["Player.Paused"] = True
        osd.PROXY.length[7] = 3650
        self.assertTrue(wait_for(lambda: not dialog.running.held))
        self.assertTrue(self.kodi.player["paused"])

    def test_jumping_on_near_the_live_point_never_goes_back(self):
        dialog = self.open()
        self.assertTrue(wait_for(lambda: dialog.length == 3590.0))
        osd.PROXY.length[7] = 3612.0  # it grew by less than what has the timeline drawn anew
        self.kodi.player.update(time=3600.0)
        self.assertTrue(wait_for(lambda: dialog.length == 3612.0))
        dialog.onAction(Action(osd.RIGHT))
        self.assertEqual(self.kodi.player["seeks"], [3604.0])
        dialog.jump(osd.JUMP)  # as far as it goes: nothing to jump to
        self.assertEqual(self.kodi.player["seeks"], [3604.0])
        dialog.jump(-osd.JUMP)
        self.assertEqual(self.kodi.player["seeks"][-1], 3594.0)

    def test_the_chat_knows_how_far_it_is_recorded(self):
        dialog = self.open()
        self.assertEqual(dialog.chat.until(), 3590.0)
        dialog.live = False  # it ended while it plays
        self.assertIsNone(dialog.chat.until())

    def test_no_pause_while_it_grows(self):
        self.kodi.player.update(time=3586.0)
        self.open()
        time.sleep(0.8)
        self.assertFalse(self.kodi.player["paused"])

    def test_goes_to_the_chosen_place_once_it_plays(self):
        live.START_AFTER = 0.2
        self.addCleanup(setattr, live, "START_AFTER", 3.0)
        self.open(start_at=2400.0)
        self.assertTrue(wait_for(lambda: self.kodi.player["seeks"] == [2400.0]))

    def test_starts_where_the_recording_is_also_while_its_stream_is_away(self):
        """inputstream.adaptive goes back by as many segments as the last one fits into its delay: that one is short where
        the stream broke off, and playback began minutes before the end."""
        live.START_AFTER = 0.2
        self.addCleanup(setattr, live, "START_AFTER", 3.0)
        self.kodi.player["time"] = 3200.0
        self.open()
        self.assertTrue(wait_for(lambda: self.kodi.player["seeks"] == [3574.0]))
        self.kodi.player["time"] = 3200.0  # the viewer went back from there: only the start is put right
        time.sleep(0.6)
        self.assertEqual((self.kodi.player["seeks"], self.played), ([3574.0], []))

    def test_no_seek_where_it_starts_right_or_the_viewer_went_elsewhere(self):
        live.START_AFTER = 0.2
        self.addCleanup(setattr, live, "START_AFTER", 3.0)
        for at, extra, press, seeks in ((3570.0, {}, None, []), (3200.0, {}, 2500.0, [2500.0]), (600.0, {"snapshot": True}, None, []),
                                        (3200.0, {"start_at": 2400.0}, 2500.0, [2500.0]),
                                        # Kodi starts a snapshot at the chosen place itself: it went back there once more
                                        (606.0, {"snapshot": True, "start_at": 600.0}, None, []),
                                        (1.0, {"snapshot": True, "start_at": 600.0}, None, [600.0])):
            self.kodi.player.update(time=at, seeks=[])
            dialog = self.open(**extra)
            if press:
                dialog.seek(press)
            time.sleep(0.55)
            self.assertEqual(self.kodi.player["seeks"], seeks, (at, extra))
            dialog.finish()


class NoChatTest(unittest.TestCase):
    """A recording without a chat (Chaturbate's, among others): no chat and no theater mode, a note instead."""

    def setUp(self):
        self.kodi = kodi_stubs.reset()
        self.stub = StubServer({
            ("GET", "/api/history/7/heatmap"): (200, dict(HEAT, counts=[0] * 120, highlights=[])),
            ("GET", "/api/history/7/bookmarks"): (200, []),
        })
        self.addCleanup(self.stub.close)
        self.kodi.settings.update(server_url=self.stub.base, token="tok", osd_chat="true")
        self.kodi.player.update(time=100.0, total=3600.0)
        self.dialog = osd.Osd(osd.Osd.XML, "", "default", "1080i")
        self.dialog.client, self.dialog.entry = Client(self.stub.base, "tok"), dict(ENTRY)
        self.dialog.has_chat = False
        self.dialog.onInit()
        self.addCleanup(self.dialog.finish)

    def test_chat_and_theater_mode_are_off_with_a_note(self):
        self.assertEqual(self.dialog.getProperty("kodeck.chat"), "")
        items = {i.getProperty("action"): i for i in self.dialog.getControl(L.OSD_BUTTONS).items}
        self.assertEqual(items["chat"].getProperty("off"), "true")
        self.assertEqual(items["theater"].getProperty("off"), "true")
        self.dialog.press("chat")
        self.dialog.press("theater")
        self.assertEqual(self.dialog.getProperty("kodeck.chat"), "")
        self.assertFalse(self.dialog.switch)
        self.assertEqual(self.kodi.notifications, ["No chat was recorded for this recording"] * 2)
        self.assertEqual(self.kodi.settings["osd_chat"], "true")  # the setting stays for the next recording

    def test_a_running_recordings_chat_turns_them_on(self):
        self.dialog.heat = None
        self.stub.routes[("GET", "/api/history/7/heatmap")] = (200, HEAT)
        self.dialog.load_extras()
        self.assertTrue(self.dialog.has_chat)
        items = {i.getProperty("action"): i for i in self.dialog.getControl(L.OSD_BUTTONS).items}
        self.assertEqual(items["chat"].getProperty("off"), "")


class ServiceTest(unittest.TestCase):
    def setUp(self):
        self.kodi = kodi_stubs.reset()
        self.stub = StubServer({("GET", "/api/history/7"): (200, ENTRY), ("GET", "/api/history/7/heatmap"): (200, HEAT)})
        self.addCleanup(self.stub.close)
        self.kodi.settings.update(server_url=self.stub.base, token="tok", own_player="true")

    def start(self, live=False):
        tracker = progress.Tracker()
        tracker.playing_file = "http://127.0.0.1:18999/s3cret/media/7.mp4"
        self.kodi.window[progress.kodi.PLAYING] = json.dumps({"id": 7, "live": live})
        tracker.onAVStarted()
        self.addCleanup(tracker.close_controls)
        return tracker

    def test_opens_the_controls_over_the_video(self):
        self.kodi.conditions["Window.IsActive(fullscreenvideo)"] = True
        self.kodi.dialog_timeout = 0.5
        tracker = self.start()
        self.assertIsNotNone(tracker.session)
        self.assertTrue(wait_for(lambda: isinstance(self.kodi.dialog, osd.Osd)))
        self.assertEqual(self.kodi.dialog.entry["id"], 7)
        self.assertEqual(tracker.history_id, 7)

    def test_what_was_fetched_just_now_isnt_asked_for_again(self):
        self.kodi.conditions["Window.IsActive(fullscreenvideo)"] = True
        self.kodi.dialog_timeout = 1.0
        osd.kodi.hand_over(ENTRY)  # as the plugin's play leaves it
        self.start()
        self.assertTrue(wait_for(lambda: any(r[1].endswith("/bookmarks") for r in self.stub.requests)))
        time.sleep(0.2)
        asked = [r[1].rsplit("/", 1)[-1] for r in self.stub.requests]
        self.assertEqual((asked.count("7"), asked.count("heatmap")), (0, 1))
        self.assertEqual(self.kodi.dialog.heat, HEAT)

    def test_asks_for_the_fullscreen_video_when_kodi_doesnt_show_it(self):
        session.Session.ASK_FOR_VIDEO = 0.2
        self.addCleanup(setattr, session.Session, "ASK_FOR_VIDEO", 2)
        self.start()
        self.assertTrue(wait_for(lambda: "ActivateWindow(fullscreenvideo)" in self.kodi.builtins))

    def test_running_recordings_get_the_controls_too(self):
        tracker = self.start(live=True)
        self.assertIsNotNone(tracker.session)
        self.assertIsNone(tracker.history_id)  # but no position is saved

    def test_switches_between_the_looks(self):
        self.kodi.conditions["Window.IsActive(fullscreenvideo)"] = True
        self.kodi.dialog_timeout = 5
        self.kodi.settings["theater"] = "true"
        tracker = self.start()
        self.assertTrue(wait_for(lambda: isinstance(self.kodi.dialog, osd.Theater) and self.kodi.dialog.ready))
        self.kodi.dialog.press("theater")
        self.assertTrue(wait_for(lambda: isinstance(self.kodi.dialog, osd.Osd) and self.kodi.dialog.ready))
        self.assertEqual(self.kodi.settings["theater"], "false")
        self.kodi.dialog.press("theater")
        self.assertTrue(wait_for(lambda: isinstance(self.kodi.dialog, osd.Theater) and self.kodi.dialog.ready))
        self.assertEqual(self.kodi.settings["theater"], "true")
        tracker.close_controls()

    def test_no_theater_mode_without_a_chat(self):
        self.stub.routes[("GET", "/api/history/7/heatmap")] = (200, {"bucket": 30, "counts": [0, 0]})
        self.kodi.conditions["Window.IsActive(fullscreenvideo)"] = True
        self.kodi.dialog_timeout = 0.5
        self.kodi.settings["theater"] = "true"
        self.start()
        self.assertTrue(wait_for(lambda: isinstance(self.kodi.dialog, osd.Osd) and self.kodi.dialog.ready))
        self.assertNotIsInstance(self.kodi.dialog, osd.Theater)
        self.assertFalse(self.kodi.dialog.has_chat)
        self.assertEqual(self.kodi.settings["theater"], "true")

    def test_a_running_recordings_length_is_tapedecks(self):
        # inputstream.adaptive misjudges it for one of several parts
        self.kodi.conditions["Window.IsActive(fullscreenvideo)"] = True
        self.kodi.dialog_timeout = 3
        self.kodi.player.update(time=1500.0, total=10000.0)
        self.stub.routes[("GET", "/api/history/7")] = (200, dict(ENTRY, status="recording", ended_at=None,
                                                                started_at=int(time.time()) - 3600))
        self.start(live=True)
        self.assertTrue(wait_for(lambda: isinstance(self.kodi.dialog, osd.Controls) and 3590 < self.kodi.dialog.length < 3610))
        self.assertEqual(self.kodi.player["seeks"], [])

    def test_off_in_the_settings(self):
        self.kodi.settings["own_player"] = "false"
        self.assertIsNone(self.start().session)

    def test_stopping_closes_them(self):
        tracker = self.start()
        session = tracker.session
        tracker.onPlayBackStopped()
        self.assertIsNone(tracker.session)
        self.assertTrue(session.cancelled.is_set())
