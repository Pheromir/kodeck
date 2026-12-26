import struct
import unittest
import zlib
from unittest import mock

from kodeck import timeline

GAPS = [
    {"from": 100, "to": 160, "filled": False, "at": 100},
    {"from": 300, "to": 330, "filled": True, "at": 240},
    {"from": 500, "to": 520, "filled": False, "at": 440},
]


class TimesTest(unittest.TestCase):
    def test_video_leaves_out_unfilled_gaps(self):
        self.assertEqual(timeline.to_video(50, GAPS), 50)
        self.assertEqual(timeline.to_video(130, GAPS), 100)
        self.assertEqual(timeline.to_video(400, GAPS), 340)
        self.assertEqual(timeline.to_video(600, GAPS), 520)

    def test_recording_from_video(self):
        for secs in (50, 99, 200, 340, 439, 500):
            self.assertEqual(timeline.to_video(timeline.to_recording(secs, GAPS), GAPS), secs)
        self.assertEqual(timeline.to_recording(100, GAPS), 160)

    def test_span_at(self):
        chapters = [{"start": 0, "end": 60, "title": "A"}, {"start": 60, "end": 200, "title": "B"}]
        self.assertEqual(timeline.span_at(chapters, 30)["title"], "A")
        self.assertEqual(timeline.span_at(chapters, 60)["title"], "B")
        self.assertEqual(timeline.span_at(chapters, 900)["title"], "B")
        self.assertIsNone(timeline.span_at([], 10))

    def test_step_to(self):
        points = [0, 60, 200]
        self.assertEqual(timeline.step_to(points, 30, 1), 60)
        self.assertEqual(timeline.step_to(points, 59.5, 1), 200)  # right before one: the one after
        self.assertIsNone(timeline.step_to(points, 250, 1))
        self.assertEqual(timeline.step_to(points, 100, -1), 60)
        self.assertEqual(timeline.step_to(points, 61, -1), 0)  # just after one: the one before
        self.assertIsNone(timeline.step_to(points, 2, -1))
        self.assertEqual(timeline.step_to([300], 100, -1), 0.0)

    def test_viewers_at(self):
        viewers = [[0, 10], [60, 20], [120, 30], [180, 40], [600, 50]]
        self.assertEqual(timeline.viewers_at(viewers, [], 70), 20)
        # 100 s into the video is 160 s into the recording, after the first gap
        self.assertEqual(timeline.viewers_at(viewers, GAPS, 100), 30)
        self.assertIsNone(timeline.viewers_at(viewers, [], 500))  # long after the last count
        self.assertIsNone(timeline.viewers_at([], [], 10))

    def test_chat_rate(self):
        heat = {"bucket": 30, "counts": [3, 15]}
        self.assertEqual(timeline.chat_rate(heat, 10), 6)
        self.assertEqual(timeline.chat_rate(heat, 45), 30)
        self.assertIsNone(timeline.chat_rate(heat, 100))
        self.assertIsNone(timeline.chat_rate(None, 10))

    def test_seek_steps_grow(self):
        self.assertEqual(timeline.seek_step(0), 10)
        self.assertEqual(timeline.seek_step(5), 30)
        self.assertEqual(timeline.seek_step(20), 60)
        self.assertEqual(timeline.seek_step(80), 300)

    def test_moments_by_time(self):
        entry = {"chapters": [{"start": 0, "title": "Intro"}, {"start": 500, "title": "Game"}]}
        heat = {"highlights": [{"at": 300, "from": 290, "to": 320, "strength": 4.2}]}
        found = timeline.moments(entry, heat, [{"at": 100, "note": "funny"}])
        self.assertEqual([(m[0], m[1]) for m in found],
                         [(0, "chapter"), (100, "bookmark"), (300, "highlight"), (500, "chapter")])


def read_png(data):
    """`(width, height, rows of RGBA bytes)` of a PNG as Canvas writes it."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, chunks = 8, {}
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        assert struct.unpack(">I", data[pos + 8 + length:pos + 12 + length])[0] == zlib.crc32(kind + body) & 0xFFFFFFFF
        chunks[kind] = chunks.get(kind, b"") + body
        pos += 12 + length
    width, height = struct.unpack(">II", chunks[b"IHDR"][:8])
    raw = zlib.decompress(chunks[b"IDAT"])
    stride = width * 4 + 1
    return width, height, [raw[y * stride + 1:(y + 1) * stride] for y in range(height)]


class TimelinePictureTest(unittest.TestCase):
    def pixel(self, rows, x, y):
        return tuple(rows[y][x * 4:x * 4 + 4])

    def test_draws_activity_and_markers(self):
        entry = {"chapters": [{"start": 0, "title": "A"}, {"start": 500, "title": "B"}], "gaps": []}
        heat = {"bucket": 30, "counts": [0] * 10 + [50] + [5] * 22, "paid": [[100, "$5"]],
                "highlights": [{"at": 305, "from": 300, "to": 330, "strength": 5}]}
        data = timeline.timeline_png(100, 20, 4, 10, 1000, entry, heat, [{"at": 900, "note": ""}])
        width, height, rows = read_png(data)
        self.assertEqual((width, height), (100, 34))
        # the busiest stretch is a highlight: drawn in the accent up to near the top
        self.assertEqual(self.pixel(rows, 30, 17)[:3], timeline.ACCENT)
        # elsewhere the activity is white and low
        self.assertEqual(self.pixel(rows, 80, 17), (255, 255, 255, 110))
        self.assertEqual(self.pixel(rows, 80, 5)[3], 0)
        # the cut between the chapters, on the track
        self.assertEqual(self.pixel(rows, 50, 21)[:3], timeline.CUT)
        # the track is clear elsewhere, for Kodi's progress under it
        self.assertEqual(self.pixel(rows, 20, 21)[3], 0)
        # the bookmark under the track
        self.assertEqual(self.pixel(rows, 90, 28)[:3], timeline.BOOKMARK)

    def test_columns_that_look_the_same_are_drawn_as_one(self):
        """A running recording's is drawn every half a minute, also by a weak device."""
        drawn = []

        class Counting(timeline.Canvas):
            def rect(self, *args):
                drawn.append(args)
                super().rect(*args)
        with mock.patch.object(timeline, "Canvas", Counting):
            timeline.timeline_png(1680, 40, 8, 20, 3600, {}, {"bucket": 30, "counts": [n % 7 for n in range(120)]}, [])
        self.assertLess(len(drawn), 250)  # 120 stretches of half a minute, not 1680 columns

    def test_nothing_without_a_length(self):
        width, height, rows = read_png(timeline.timeline_png(10, 4, 2, 2, 0, {}, None, []))
        self.assertEqual((width, height), (10, 8))
        self.assertTrue(all(not any(row) for row in rows))


class ChatTest(unittest.TestCase):
    def test_widths(self):
        self.assertLess(timeline.text_width("iiii"), timeline.text_width("aaaa"))
        self.assertLess(timeline.text_width("aaaa"), timeline.text_width("MMMM"))

    def test_dark_colours_are_lightened(self):
        self.assertEqual(timeline.chat_color({"color": "#000000"}), "FF727272")
        self.assertEqual(timeline.chat_color({"color": "#FFFFFF"}), "FFFFFFFF")
        self.assertRegex(timeline.chat_color({"user": "someone"}), "^FF[0-9A-F]{6}$")


def message(at, user="u"):
    return {"at": at, "user": user, "text": "m%d" % at}


class ChatFeedTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.chat = [message(t) for t in range(0, 1000, 5)]

        def fetch(start, end, earlier):
            self.calls.append((start, end, earlier))
            found = [m for m in self.chat if start <= m["at"] <= end]
            before = [m for m in self.chat if m["at"] < start][-earlier:] if earlier else []
            return before + found

        self.feed = timeline.ChatFeed(fetch)

    def test_fetches_ahead_and_continues(self):
        self.assertTrue(self.feed.update(100))
        self.assertEqual(self.calls, [(100, 190, 40)])
        self.assertEqual(self.feed.shown(100, 3), [message(90), message(95), message(100)])
        self.assertFalse(self.feed.update(150))
        self.assertTrue(self.feed.update(175))
        self.assertEqual(self.calls[-1], (190, 265, 0))
        ats = [m["at"] for m in self.feed.messages]
        self.assertEqual(ats, sorted(set(ats)))  # the message at 190 once
        self.assertEqual(self.feed.shown(200, 1), [message(200)])

    def test_jump_fetches_anew(self):
        self.feed.update(100)
        self.feed.update(700)
        self.assertEqual(self.calls[-1], (700, 790, 40))
        self.assertEqual(self.feed.shown(700, 2), [message(695), message(700)])
        self.feed.update(50)
        self.assertEqual(self.calls[-1], (50, 140, 40))

    def test_more_than_one_fetch_gives(self):
        self.chat = [message(100 + i * 0.01) for i in range(1500)]
        self.feed.LIMIT = 1000
        original = self.feed.fetch
        self.feed.fetch = lambda start, end, earlier: original(start, end, earlier)[:1000]
        self.feed.update(100)
        self.assertLess(self.feed.end, 110)

    def play_live(self, behind, late=0):
        """Plays 300 s of a running recording `behind` its end; the chat reaches Tapedeck `late` seconds after it was
        written. The seconds of the messages shown at some time."""
        now = {"secs": 0}
        everything = [message(t) for t in range(0, 2000)]

        def fetch(start, end, earlier):
            self.calls.append((start, end, earlier))
            there = [m for m in everything if m["at"] + late <= now["secs"]]
            return [m for m in there if m["at"] < start][-earlier:] * bool(earlier) + \
                [m for m in there if start <= m["at"] <= end]

        feed, seen = timeline.ChatFeed(fetch), set()
        for tick in range(4 * 300):
            secs = 1000 + tick / 4.0
            now["secs"] = secs + behind
            until = 2 * int(now["secs"] // 2)  # its playlist grows a segment at a time
            if feed.needs(secs, until):
                feed.update(secs, until)
            shown = [m["at"] for m in feed.shown(secs, 40)]
            self.assertEqual(shown, sorted(set(shown)))
            seen.update(shown)
        return [t for t in range(1000, 1290) if t not in seen]

    def test_a_running_recordings_chat_has_no_holes(self):
        # what is written while it plays is fetched as it comes, not taken for fetched before it was there
        for behind in (8, 30, 100):
            self.calls.clear()
            self.assertEqual(self.play_live(behind), [], "%d s behind" % behind)
            self.assertLess(len(self.calls), 100)  # with every few seconds it grew, not with every tick

    def test_messages_that_reach_tapedeck_late_are_shown_too(self):
        self.assertEqual(self.play_live(8, late=5), [])

    def test_nothing_is_asked_while_a_running_recording_doesnt_grow(self):
        self.feed.update(500, 510)
        self.assertEqual(self.calls, [(500, 510, 40)])
        self.assertFalse(self.feed.needs(509, 510))
        self.assertTrue(self.feed.needs(509, 520))
        self.assertTrue(self.feed.needs(509))  # it ended: the rest as for a saved one

    def test_jumps_back_keep_the_chat_full(self):
        # they stay in what was fetched, but near its start: the player's chat was all but empty then
        self.chat = [message(t) for t in range(4000)]
        for back in range(0, 100, 10):
            self.feed.update(3000 - back)
            self.assertEqual(len(self.feed.shown(3000 - back, 28)), 28, "%d s back" % back)
        self.assertLess(len(self.calls), 8)  # and not one fetch for every jump

    def test_at_the_chats_beginning_nothing_more_is_asked_for(self):
        self.feed.update(50)
        self.feed.update(10)
        self.assertEqual((self.calls, len(self.feed.shown(10, 28))), ([(50, 140, 40)], 3))

    def test_a_full_page_inside_the_overlap_does_not_repeat(self):
        self.chat = [message(n / 120.0) for n in range(12000)]
        fetch = self.feed.fetch
        self.feed.fetch = lambda *args: fetch(*args)[:self.feed.LIMIT]
        for t in range(20):
            self.feed.update(t, 100)
            self.assertEqual(self.feed.shown(t, 40), self.chat[max(0, t * 120 - 39):t * 120 + 1])
        self.assertGreaterEqual(self.feed.end, 19)
        self.assertLess(len(self.calls), 10)

    def test_a_full_page_of_one_timestamp_does_not_loop_forever(self):
        self.chat = [message(2, str(n)) for n in range(1100)] + [message(3)]
        fetch = self.feed.fetch
        self.feed.fetch = lambda *args: fetch(*args)[:self.feed.LIMIT]
        for _ in range(5):
            self.feed.update(2, 60)
        self.assertEqual(self.feed.shown(3, 1), [message(3)])
        self.assertEqual([start for start, _, _ in self.calls], [2, 2.1])

    def test_a_busy_live_chat_has_no_holes(self):
        # the video is further than what one fetch gives: what is between isn't here yet
        self.chat = [message(n / 25.0) for n in range(25 * 2000)]
        fetch = self.feed.fetch
        self.feed.fetch = lambda start, end, earlier: fetch(start, end, earlier)[:self.feed.LIMIT]
        self.feed.update(1000, 1200)
        secs = self.feed.end + 85
        for _ in range(10):
            self.feed.update(secs, 1200)
        here = {m["at"] for m in self.feed.messages}
        self.assertEqual([m["at"] for m in self.chat if self.feed.start <= m["at"] <= secs and m["at"] not in here], [])
