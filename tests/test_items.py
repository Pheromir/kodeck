import os
import unittest

from kodeck import items, po
from kodeck import layout as L
from kodeck.api import Client

LANGUAGES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin.video.kodeck", "resources",
                         "language", "resource.language.%s")

STRINGS = {30401: "Channel: %s", 30402: "Started: %s", 30403: "Resolution: %s", 30404: "Missing: %s", 30405: "Game: %s"}
NOW = 2_000_000_000


def entry(**fields):
    base = {
        "id": 7, "login": "vexa", "display_name": "VexaPlays", "title": "Boss rush", "status": "done",
        "started_at": NOW - 7200, "ended_at": NOW - 3600, "missing": 0, "resolution": "1080p60",
        "position": None, "watched_at": None, "transcript": False,
    }
    base.update(fields)
    return base


class Describe(unittest.TestCase):
    def test_a_saved_recording(self):
        shown = items.describe(entry(missing=120), STRINGS.get, NOW)
        self.assertEqual(shown["label"], "VexaPlays – Boss rush")
        self.assertEqual(shown["duration"], 3480)
        self.assertFalse(shown["live"])
        self.assertEqual(
            shown["plot"].splitlines(),
            ["Boss rush", "Channel: VexaPlays", "Started: " + items.date_text(NOW - 7200), "Resolution: 1080p60",
             "Missing: 2:00"],
        )

    def test_without_a_title_the_date_names_it(self):
        shown = items.describe(entry(title="  ", display_name=None), STRINGS.get, NOW)
        self.assertEqual(shown["label"], "vexa – " + items.date_text(NOW - 7200))

    def test_resume_where_the_viewer_stopped(self):
        self.assertEqual(items.describe(entry(position=600), STRINGS.get, NOW)["resume"], (600.0, 3600.0))
        self.assertIsNone(items.describe(entry(position=3500, watched_at=NOW), STRINGS.get, NOW)["resume"])
        self.assertIsNone(items.describe(entry(position=600, status="recording"), STRINGS.get, NOW)["resume"])

    def test_a_running_recording(self):
        running = items.from_recording({
            "history_id": 9, "login": "vexa", "display_name": "VexaPlays", "title": "Live!", "started_at": NOW - 60,
            "missing": 0, "game_name": "Elden Ring",
        })
        shown = items.describe(running, STRINGS.get, NOW)
        self.assertEqual((shown["id"], shown["live"], shown["duration"]), (9, True, 60))
        self.assertIn("Game: Elden Ring", shown["plot"])


class Pictures(unittest.TestCase):
    def test_thumbnail_version_follows_the_picture(self):
        self.assertEqual(items.thumbnail_path(entry(), NOW), ("/history/7/thumbnail", NOW - 3600))
        self.assertEqual(items.thumbnail_path(entry(status="recording"), NOW)[1], NOW // 60)

    def test_a_thumbnail_made_again_gets_a_new_address(self):
        self.assertEqual(items.thumbnail_path(entry(thumbnail_at=0), NOW), ("/history/7/thumbnail", NOW - 3600))
        self.assertEqual(items.thumbnail_path(entry(thumbnail_at=NOW - 5), NOW)[1], NOW - 5)

    def test_tapedecks_own_picture_needs_the_token(self):
        client = Client("http://nas:8080", token="abc", user_agent=None)
        # its address only: who fetches it sends the token (see pictures.py), Kodi doesn't get to see it
        self.assertEqual(items.picture(client, "/api/channels/vexa/avatar?v=5"), "http://nas:8080/api/channels/vexa/avatar?v=5")
        self.assertEqual(items.picture(client, "https://cdn.example/p.png"), "https://cdn.example/p.png")
        self.assertIsNone(items.picture(client, None))


class Lengths(unittest.TestCase):
    def test_hours_only_where_there_are(self):
        self.assertEqual([items.length_text(secs) for secs in (599, -3, 3661.9)], ["9:59", "0:00", "1:01:01"])


class Plain(unittest.TestCase):
    def test_nothing_kodi_would_fill_in(self):
        # a label's text is parsed for these: a chat message could have Kodi show the device's address, say
        for text, shown in (("$INFO[Network.IPAddress] hi", "INFO[Network.IPAddress] hi"), ("$$INFO[a]", "INFO[a]"),
                            ("$\u200bVAR[x]", "VAR[x]"), ("$[B]INFO[x]", "INFO[x]"), ("$LOCALIZE[222]", "LOCALIZE[222]"),
                            ("$5 and US$ [EN]", "$5 and US$ [EN]")):
            self.assertEqual(items.plain(text), shown)

    def test_a_tag_split_by_what_isnt_shown(self):
        self.assertEqual(items.plain("[\u200bB]loud"), "loud")


class Channels(unittest.TestCase):
    def test_each_channel_once_by_name(self):
        scheduled = [
            {"login": "vexa", "display_name": "VexaPlays", "recordings": 4, "profile_image_url": "a"},
            {"login": "vexa", "display_name": "VexaPlays", "recordings": 4, "profile_image_url": "a"},
            {"login": "yt:UC1", "display_name": "alpha", "recordings": 1, "profile_image_url": None},
        ]
        unscheduled = [{"login": "cb:moss", "display_name": "Moss", "recordings": 2, "profile_image_url": None}]
        self.assertEqual([c["login"] for c in items.channels(scheduled, unscheduled)], ["yt:UC1", "cb:moss", "vexa"])


class Paging(unittest.TestCase):
    def test_a_full_page_has_a_next_one(self):
        page = [{"id": 9}, {"id": 4}]
        self.assertEqual(items.next_before(page, 2), 4)
        self.assertIsNone(items.next_before(page, 3))
        self.assertIsNone(items.next_before([], 3))


class Previews(unittest.TestCase):
    def test_frames_spread_over_the_video_without_the_first(self):
        frames = items.preview_frames(entry(previews=2), NOW, steps=4)  # 3600 s: 361 frames, two sheets hold 200
        self.assertEqual(frames, [40, 80, 120, 160])

    def test_none_without_sheets_or_while_recording(self):
        self.assertEqual(items.preview_frames(entry(previews=0), NOW), [])
        self.assertEqual(items.preview_frames(entry(previews=3, status="recording"), NOW), [])

    def test_a_short_video_shows_every_frame(self):
        self.assertEqual(items.preview_frames(entry(previews=1, ended_at=NOW - 7200 + 45), NOW, steps=24), [1, 2, 3, 4])

    def test_sheets_in_the_order_the_frames_need_them(self):
        self.assertEqual(items.sheet_order([40, 80, 120, 160, 210]), [1, 2, 3])
        self.assertEqual(items.sheet_order([]), [])

    def test_frame_cells_count_sheets_from_one(self):
        self.assertEqual(items.frame_cell(0), (1, 0, 0))
        self.assertEqual(items.frame_cell(37), (1, 3, 7))
        self.assertEqual(items.frame_cell(199), (2, 9, 9))


class Lines(unittest.TestCase):
    def test_tile_and_detail_lines(self):
        self.assertEqual(items.tile_details(entry()), "VexaPlays · " + items.date_text(NOW - 7200))
        self.assertEqual(items.meta_line(entry(), NOW), items.date_text(NOW - 7200) + " · 1:00:00 · 1080p60")
        self.assertEqual(items.meta_line(entry(status="recording", resolution=None), NOW), items.date_text(NOW - 7200))


STATE_TEXTS = {
    30410: "Reconnecting", 30411: "Reconnecting · %s", 30412: "Pausing", 30413: "Pausing · %s", 30414: "Paused",
    30415: "Private show", 30418: "Away", 30420: "Not public", 30421: "Disk almost full",
    30422: "Recording limit reached",
}


def running(**state):
    base = {"capturing": True, "held": None, "saved_at": None, "limited": False, "disk_full": False,
            "pause_word": None, "pause_at": None}
    base.update(state)
    return base


class States(unittest.TestCase):
    def text(self, **state):
        return items.state_text(entry(status="recording", live=running(**state)), NOW, STATE_TEXTS.get)

    def test_a_recording_that_captures_shows_live(self):
        self.assertIsNone(self.text())
        self.assertIsNone(items.state_text(entry(), NOW, STATE_TEXTS.get))

    def test_in_tapedecks_order(self):
        self.assertEqual(self.text(pause_at=NOW + 75, pause_word="rerun"), "Pausing · 1:15")
        self.assertEqual(self.text(pause_at=NOW - 1), "Pausing")
        self.assertEqual(self.text(capturing=False, pause_word="rerun", held="private"), "Paused")
        self.assertEqual(self.text(capturing=False, held="private"), "Private show")
        self.assertEqual(self.text(held="away"), "Away")
        self.assertEqual(self.text(capturing=False, held="spaceship"), "Not public")
        self.assertEqual(self.text(capturing=False, held=""), "Not public")  # an extension needs to give no reason
        self.assertEqual(self.text(capturing=False, disk_full=True, limited=True), "Disk almost full")
        self.assertEqual(self.text(capturing=False, limited=True), "Recording limit reached")
        self.assertEqual(self.text(capturing=False, saved_at=NOW + 1474), "Reconnecting · 24:34")
        self.assertEqual(self.text(capturing=False, saved_at=NOW - 3), "Reconnecting")
        self.assertEqual(self.text(capturing=False), "Reconnecting")

    def test_why_a_stream_is_held_in_the_services_own_words(self):
        asked = []

        def held(login, reason):
            asked.append((login, reason))
            return {"private": "Closed", "club": "Club show"}.get(reason, "")
        shown = [items.state_text(entry(status="recording", login="dm:anna", live=running(capturing=False, held=reason)), NOW,
                                  STATE_TEXTS.get, held) for reason in ("private", "club", "away", "spaceship")]
        self.assertEqual(shown, ["Closed", "Club show", "Away", "Not public"])
        self.assertEqual(asked[0], ("dm:anna", "private"))

    def test_a_running_recording_from_recordings_carries_its_state_itself(self):
        recording = items.from_recording(dict(running(capturing=False, held="private"), history_id=9, login="x",
                                              display_name="X", title="t", started_at=NOW - 60, missing=0))
        self.assertEqual(items.state_text(recording, NOW, STATE_TEXTS.get), "Private show")

    def test_fresh_states_go_where_they_are_read(self):
        listed = entry(status="recording", live=running())
        items.update_live(listed, dict(running(capturing=False, saved_at=NOW + 60), idle_since=NOW - 5))
        self.assertTrue(items.counts_down(listed))
        self.assertEqual(items.idle_since(listed), NOW - 5)
        recording = items.from_recording(dict(running(), history_id=9, started_at=NOW, missing=0))
        items.update_live(recording, running(capturing=False, limited=True))
        self.assertEqual(items.state_text(recording, NOW, STATE_TEXTS.get), "Recording limit reached")
        self.assertFalse(items.counts_down(recording))

    def test_kodecks_own_states_fit_beside_the_mark(self):
        """On Home's tiles, the narrowest, with the longest times there are."""
        for language in ("en_gb", "de_de"):
            texts = po.read(os.path.join(LANGUAGES % language, "strings.po"))
            for string_id in range(30410, 30423):
                text = texts[string_id] % "23:59:59" if "%s" in texts[string_id] else texts[string_id]
                self.assertLessEqual(len(text) * items.STATE_CHAR + items.STATE_PADDING, L.badge_room(L.ROW_TILE[0]), text)

    def test_the_badge_takes_the_narrowest_width_that_holds_it(self):
        self.assertEqual(items.STATE_WIDTHS[items.state_width("Away")], 100)
        self.assertEqual(items.STATE_WIDTHS[items.state_width("Reconnecting · 24:34")], 220)
        self.assertEqual(items.state_width("x" * 200), len(items.STATE_WIDTHS) - 1)


class LengthText(unittest.TestCase):
    def test_hours_only_when_there_are_some(self):
        self.assertEqual(items.length_text(59), "0:59")
        self.assertEqual(items.length_text(3723), "1:02:03")


if __name__ == "__main__":
    unittest.main()


class IdleSinceTest(unittest.TestCase):
    def test_a_running_recording_between_parts_counts_to_its_last_part(self):
        entry = {"started_at": 1000, "ended_at": None, "missing": 100, "status": "recording"}
        self.assertEqual(items.video_seconds(entry, 20000), 18900)
        self.assertEqual(items.video_seconds(dict(entry, idle_since=13748), 20000), 12648)
        self.assertEqual(items.video_seconds(dict(entry, live={"idle_since": 13748}), 20000), 12648)
