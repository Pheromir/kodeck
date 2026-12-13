import struct
import unittest
import zlib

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

    def test_nothing_without_a_length(self):
        width, height, rows = read_png(timeline.timeline_png(10, 4, 2, 2, 0, {}, None, []))
        self.assertEqual((width, height), (10, 8))
        self.assertTrue(all(not any(row) for row in rows))


class ChatTest(unittest.TestCase):
    def test_lines_with_colour(self):
        lines = timeline.chat_lines({"at": 3725, "user": "vexa", "color": "#FF4500", "text": "hello [b]there [x]"}, 24)
        self.assertEqual(lines, ["[COLOR FF6E7079]1:02:05[/COLOR]  [COLOR FFFF4500][B]vexa[/B][/COLOR]  hello there [x]"])

    def test_long_messages_wrap_at_words(self):
        text = "the quick brown fox jumps over the lazy dog " * 3
        lines = timeline.chat_lines({"user": "a", "text": text}, 12)
        self.assertGreater(len(lines), 2)
        self.assertEqual(" ".join(lines).split("[/COLOR]  ")[-1].split(), text.split())
        for line in lines[1:]:
            self.assertLessEqual(timeline.text_width(line), 12)

    def test_a_word_longer_than_a_line_is_cut(self):
        lines = timeline.chat_lines({"user": "a", "text": "x" * 80}, 10)
        self.assertEqual("".join(lines).split("[/COLOR]  ")[-1], "x" * 80)

    def test_at_most_six_lines(self):
        lines = timeline.chat_lines({"user": "a", "text": "word " * 200}, 10)
        self.assertEqual(len(lines), 6)
        self.assertTrue(lines[-1].endswith("…"))

    def test_long_name_starts_the_text_below(self):
        lines = timeline.chat_lines({"user": "W" * 14, "text": "hi"}, 14)
        self.assertEqual(lines[1], "hi")

    def test_paid_message(self):
        lines = timeline.chat_lines({"user": "a", "text": "hi", "amount": "$5.00", "kind": "superchat"}, 16)
        self.assertIn("[B]$5.00[/B]", lines[0])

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
