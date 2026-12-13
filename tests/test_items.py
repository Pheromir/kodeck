import time
import unittest

from kodeck import items
from kodeck.api import Client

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

    def test_tapedecks_own_picture_needs_the_token(self):
        client = Client("http://nas:8080", token="abc", user_agent=None)
        self.assertEqual(
            items.picture(client, "/api/channels/vexa/avatar?v=5"),
            "http://nas:8080/api/channels/vexa/avatar?v=5|Authorization=Bearer%20abc",
        )
        self.assertEqual(items.picture(client, "https://cdn.example/p.png"), "https://cdn.example/p.png")
        self.assertIsNone(items.picture(client, None))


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
