import time
import unittest

from kodideck import items
from kodideck.api import Client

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


class LengthText(unittest.TestCase):
    def test_hours_only_when_there_are_some(self):
        self.assertEqual(items.length_text(59), "0:59")
        self.assertEqual(items.length_text(3723), "1:02:03")


if __name__ == "__main__":
    unittest.main()
