import os
import struct
import threading
import time
import unittest
from random import Random

from . import kodi_stubs

kodi_stubs.install()

from kodeck import chatlines, chatview, fonts, items  # noqa: E402
from kodeck import layout as L  # noqa: E402
from kodeck.chatlines import Line  # noqa: E402
from kodeck.emotes import Emote  # noqa: E402

from .test_fonts import make_font  # noqa: E402


def measure(text, bold=False):
    """Every character 10 pixels, 11 in bold."""
    return len(text) * (11 if bold else 10)


KAPPA = Emote("k")
WIDE = Emote("w")
PICTURES = {KAPPA: ("/k.png", 56, 56), WIDE: ("/w.gif", 112, 56)}
MESSAGE = {"at": 61, "user": "ann", "color": "#FFFFFF", "text": "hi"}
HEAD = "[COLOR FFFFFFFF][B]ann[/B][/COLOR][COLOR FFA1A1AA]:[/COLOR] "  # 3 bold and ": ": 33 + 20 = 53


class Lines(unittest.TestCase):
    def lines(self, pieces, width=300, badges=(), **message):
        return chatlines.lines(dict(MESSAGE, **message), pieces, PICTURES.get, measure, width, 28, badges)

    def test_blanks_where_an_emote_goes(self):
        found = self.lines([("hi", None), (" ", None), ("Kappa", KAPPA), (" ", None), ("yo", None)])
        # "hi" ends at 73; a blank, then 28 + 2 + 2 pixels of emote: 4 blanks, the emote in their middle
        self.assertEqual(found, [Line(HEAD + "hi " + " " * 4 + " yo", [(83 + 6, 28, "/k.png")])])

    def test_a_wide_emote_takes_its_width(self):
        found = self.lines([("w", WIDE)])
        self.assertEqual(found[0].emotes, [(53 + 2, 56, "/w.gif")])  # 6 blanks for 60 pixels, in their middle
        self.assertEqual(found[0].label, HEAD + " " * 6)

    def test_an_emote_whose_picture_isnt_here_stays_its_name(self):
        found = self.lines([("hi", None), (" ", None), ("Kappa", Emote("later"))])
        self.assertEqual(found, [Line(HEAD + "hi Kappa")])

    def test_lines_break_before_an_emote_that_doesnt_fit(self):
        found = self.lines([("abcdefghijklmnop", None), (" ", None), ("Kappa", KAPPA)], width=230)
        self.assertEqual(found[0].label, HEAD + "abcdefghijklmnop")
        self.assertEqual(found[1], Line(" " * 4, [(6, 28, "/k.png")]))

    def test_a_long_name_puts_the_text_on_the_next_line(self):
        found = self.lines([("hi", None)], user="a" * 20)
        self.assertEqual([line.label.endswith(":[/COLOR] ") for line in found], [True, False])
        self.assertEqual(found[1].label, "hi")

    def test_long_words_are_cut_and_long_messages_end(self):
        found = self.lines([("x" * 60, None)], width=200)
        self.assertEqual([len(line.label.replace(HEAD, "")) for line in found], [14, 20, 20, 6])
        many = self.lines([(" ".join(["word"] * 200), None)])
        self.assertEqual(len(many), 6)
        self.assertTrue(many[-1].label.endswith("…"))

    def test_a_long_word_stays_inside_the_panel(self):
        # an address longer than a line, after words that leave no room for a character of it
        for filler in range(1, 60):
            found = self.lines([("x" * filler, None), (" ", None), ("y" * 45, None)])
            texts = [line.label.replace(HEAD, "ann: ") for line in found]
            self.assertLessEqual(max(measure(text) for text in texts), 300, filler)
            self.assertEqual("".join(texts).replace(" ", ""), "ann:" + "x" * filler + "y" * 45)

    def test_kodis_tags_in_a_message_are_words(self):
        found = self.lines([("[B]loud[/B]", None)], text="[B]loud[/B]")
        self.assertEqual(found[0].label, HEAD + "loud")

    def test_a_tag_written_with_blanks_is_words_too(self):
        # a message comes in pieces, split at its blanks: "[COLOR" and "red]" would be a tag again side by side
        for text in ("[COLOR red]all red", "[color  red]x", "[TABS 9]x"):
            pieces = chatview.emotes.pieces({"text": text}, {}, False)
            label = self.lines(pieces, text=text)[0].label.replace(HEAD, "")
            self.assertIsNone(items.KODI_TAGS.search(label), label)

    def test_a_whole_tag_with_a_blank_goes(self):
        text = "so [COLOR red]loud[/COLOR] here"
        pieces = chatview.emotes.pieces({"text": text}, {}, False)
        self.assertEqual(self.lines(pieces, text=text)[0].label, HEAD + "so loud here")

    def test_badges_before_the_name(self):
        # room for three, 26 pixels each: 8 blanks. One whose picture is on its way (None) has its room already
        found = self.lines([("hi", None)], badges=["/m.png", None, "/s.png"])
        self.assertEqual(found, [Line(" " * 8 + HEAD + "hi", badges=["/m.png", None, "/s.png"])])
        self.assertEqual(self.lines([("Kappa", KAPPA)], badges=["/m.png"])[0].emotes, [(30 + 53 + 6, 28, "/k.png")])

    def test_badges_are_on_a_messages_first_line(self):
        found = self.lines([("x" * 60, None)], width=200, badges=["/m.png"])
        self.assertEqual([line.badges for line in found], [["/m.png"], [], [], []])
        alone = self.lines([("hi", None)], user="a" * 20, badges=["/m.png"])
        self.assertEqual([line.badges for line in alone], [["/m.png"], []])

    def test_no_colon_without_text(self):
        self.assertEqual(self.lines([], text="", amount="$5")[0].label,
                         "[COLOR FFFFFFFF][B]ann[/B][/COLOR] [COLOR FF2BB673][B]$5[/B][/COLOR]")


class Icons(unittest.TestCase):
    """What stands for a message's badges."""

    def icons(self, *badges):
        return chatlines.icons(badges, PICTURES.get)

    def test_a_badges_picture_else_kodecks_own_icon(self):
        self.assertEqual(self.icons(("moderator", KAPPA), ("subscriber", None), ("unknown", None), ("bits", Emote("later"))),
                         ["/k.png", "kodeck-badge-subscriber.png", None])

    def test_each_of_kodecks_own_once(self):
        named = [(name, None) for name in ("founder", "subscriber", "partner", "verified", "sub_gifter")]
        self.assertEqual(self.icons(*named), ["kodeck-badge-%s.png" % name for name in ("subscriber", "verified", "gift")])

    def test_no_more_than_a_line_has_places_for(self):
        self.assertEqual(self.icons(*[("b%d" % n, Emote("later")) for n in range(9)]), [None] * L.CHAT_BADGES)

    def test_every_icon_is_there(self):
        media = os.path.join(kodi_stubs.PLUGIN, "resources", "skins", "default", "media")
        self.assertEqual([i for i in set(chatlines.BADGES.values()) if not os.path.exists(os.path.join(media, chatlines.BADGE % i))], [])


class BoardTest(unittest.TestCase):
    """What the player's XML shows of the properties the board sets."""

    theater = False

    def setUp(self):
        self.properties, self.calls = {}, []
        self.lines = (L.THEATER if self.theater else L.OVERLAY).chat_lines
        self.board = chatview.Board(self.put, self.lines)

    def put(self, name, value):
        # as the player's `set`: only what changed goes to Kodi
        if self.properties.get(name, "") != value:
            self.properties[name] = value
            self.calls.append(name)

    def shown(self):
        labels, emotes = kodi_stubs.chat_drawn(self.theater, self.properties)
        return [text for _, _, text in sorted(labels, key=lambda label: label[1])], labels, emotes

    def full(self, first=0):
        """As many lines as the chat shows, from number `first`."""
        return [(n, Line("Line %d" % n)) for n in range(first, first + self.lines)]

    def test_new_lines_touch_only_themselves(self):
        b = Line("B", [(10, 28, "/k.png")])
        self.board.show([("a", Line("A")), ("b", b)])
        _, labels, emotes = self.shown()
        self.assertEqual(labels, [(0, 0, "A"), (0, 35, "B")])
        self.assertEqual(emotes, [(10, 35 + 3, 28, "/k.png")])
        self.calls.clear()
        self.board.show([("a", Line("A")), ("b", b), ("c", Line("C"))])
        self.assertEqual(self.calls, ["kodeck.chat.line2"])  # the new line only
        self.assertEqual(self.shown()[0], ["A", "B", "C"])

    def test_a_line_more_than_there_is_room_for_moves_the_group(self):
        self.board.show(self.full())
        self.calls.clear()
        self.board.show(self.full(1))
        texts, labels, _ = self.shown()
        self.assertEqual(texts, ["Line %d" % n for n in range(1, self.lines + 1)])
        self.assertEqual([top for _, top, _ in sorted(labels, key=lambda label: label[1])],
                         [i * L.CHAT_LINE for i in range(self.lines)])
        # the first line goes, the group moves, and the new one takes the free label, already where it stays
        self.assertEqual(self.calls, ["kodeck.chat.line0", "kodeck.chat.at", "kodeck.chat.line%d" % self.lines])

    def test_lines_and_emotes_stay_together_for_as_long_as_the_chat_goes_on(self):
        random = Random(5)
        rows, number = [], 0
        for step in range(130):
            for _ in range(random.choice((1, 1, 1, 2, 3, self.lines + 4 if step % 40 == 39 else 1))):
                emotes = [(x, 28 + x % 40, "/%d-%d.png" % (number, x))
                          for x in random.sample(range(0, 350), random.choice((0, 0, 1, 2)))]
                badges = ["/b%d-%d.png" % (number, n) for n in range(random.choice((0, 1, 2, L.CHAT_BADGES)))]
                rows.append((number, Line("Line %d" % number, emotes, badges)))
                number += 1
            rows = rows[-self.lines:]
            self.board.show(rows)
            if step < 90 and step % 3:
                continue
            _, labels, emotes = self.shown()
            self.assertEqual(sorted(labels, key=lambda label: label[1]),
                             [(0, i * 35, line.label) for i, (_, line) in enumerate(rows)])
            self.assertEqual(emotes, sorted(
                [(x, i * 35 + 3, 28, path) for i, (_, line) in enumerate(rows) for x, _, path in line.emotes]
                + [(n * 26, i * 35 + 6, 22, path) for i, (_, line) in enumerate(rows) for n, path in enumerate(line.badges)]))

    def test_a_line_that_changes_changes_where_it_is(self):
        self.board.show([("a", Line("A")), ("b", Line("Kappa hi")), ("c", Line("C"))])
        self.calls.clear()
        # Kappa's picture came: B is laid out anew, with an emote
        self.board.show([("a", Line("A")), ("b2", Line("      hi", [(0, 28, "/k.png")])), ("c", Line("C"))])
        self.assertEqual(self.shown()[0], ["A", "      hi", "C"])
        self.assertEqual(self.calls, ["kodeck.chat.line1", "kodeck.chat.emote0.at", "kodeck.chat.emote0"])

    def test_a_line_comes_with_its_badges_at_once(self):
        # the badges first: the line shows them with its text, not one after the other
        self.board.show([("a", Line("   A", badges=["/1", "/2"]))])
        self.assertEqual(self.calls, ["kodeck.chat.badge0.0", "kodeck.chat.badge0.1", "kodeck.chat.line0"])
        self.assertEqual(self.shown()[2], [(0, 6, 22, "/1"), (26, 6, 22, "/2")])

    def test_a_badge_that_comes_later_moves_nothing(self):
        self.board.show([("a", Line("   A", badges=[None, "/2"]))])
        self.calls.clear()
        self.board.show([("a2", Line("   A", badges=["/1", "/2"]))])
        self.assertEqual(self.calls, ["kodeck.chat.badge0.0"])
        self.assertEqual(self.shown()[2], [(0, 6, 22, "/1"), (26, 6, 22, "/2")])

    def test_a_line_that_went_took_its_badges_along(self):
        self.board.show([("a", Line("   A", badges=["/1", "/2"]))])
        self.board.show([])
        self.assertEqual(self.shown(), ([], [], []))
        self.board.show([("b", Line("B"))])
        self.assertEqual(self.shown()[2], [])

    def test_a_lively_chat_has_places_for_three_emotes_a_line(self):
        self.board.show([(n, Line("Line %d" % n, [(40 * i, 28, "/%d-%d" % (n, i)) for i in range(3)], ["/b%d" % n]))
                         for n in range(self.lines)])
        self.assertEqual(len(self.shown()[2]), 4 * self.lines)

    def test_a_jump_writes_over_the_lines_where_they_are(self):
        self.board.show([("a", Line("A", [(0, 28, "/a.png")])), ("b", Line("B"))])
        self.calls.clear()
        self.board.show([("x", Line("X", [(0, 28, "/x.png")])), ("y", Line("Y")), ("z", Line("Z"))])
        self.assertEqual(self.shown()[0], ["X", "Y", "Z"])
        # nothing hidden and shown again, nothing moved
        self.assertEqual(self.calls, ["kodeck.chat.line0", "kodeck.chat.emote0", "kodeck.chat.line1", "kodeck.chat.line2"])
        self.board.show([])
        self.assertEqual(self.shown(), ([], [], []))

    def test_more_emotes_than_pictures(self):
        board = chatview.Board(self.put, self.lines, emote_slots=1)
        board.show([("a", Line("A", [(0, 28, "/1"), (40, 28, "/2")]))])
        self.assertEqual([path for *_, path in self.shown()[2]], ["/1"])
        board.show([("b", Line("B", [(40, 28, "/2")]))])
        self.assertEqual([path for *_, path in self.shown()[2]], ["/2"])


class TheaterBoardTest(BoardTest):
    theater = True


class Widths(unittest.TestCase):
    def test_a_fonts_advances(self):
        groups = struct.pack(">III", 0x20, 0x20, 1) + struct.pack(">III", 0x41, 0x42, 2)
        cmap12 = struct.pack(">HHIII", 12, 0, 16 + len(groups), 0, 2) + groups
        font = fonts.Font(make_font([(3, 10, cmap12)], advances=[500, 250, 600, 700]))
        self.assertAlmostEqual(font.width("AB A"), (600 + 700 + 250 + 600) / 1000)
        self.assertAlmostEqual(font.width("Z"), 0.5)  # what it lacks: its box


if __name__ == "__main__":
    unittest.main()


class Window:
    """What chatview.Chat needs of the player."""

    def __init__(self, messages, badges=lambda: {}):
        self.entry = {"id": 7, "login": "teosgame", "user_id": "981"}
        self.frame = L.OVERLAY
        self.live = False
        self.values = {}
        answers = {"/history/7/chat": lambda: messages, "/history/7/chat/badges": badges}
        self.client = type("Client", (), {"get": lambda client, path, **params: answers[path]()})()
        self.worker = type("Now", (), {"submit": lambda worker, key, job: job() or True})()

    def set(self, key, value):
        self.values[key] = value


class ChatTest(unittest.TestCase):
    def setUp(self):
        from kodeck import emotes, kodi
        self.state = kodi_stubs.reset()
        self.state.settings.update(chat_emotes="platform", chat_emotes_animated="true")
        self.addCleanup(setattr, kodi.TEXT, "measure", kodi.TEXT.measure)
        kodi.TEXT.measure = lambda name: measure
        self.arrived = []
        self.addCleanup(setattr, chatview, "fetch_picture", chatview.fetch_picture)
        chatview.fetch_picture = lambda url: self.arrived.append(url) or PNG
        self.emotes = emotes
        for kept in (emotes.Emotes.LISTS, emotes.Emotes.PICTURES):
            kept.clear()  # what another test's player left for the next one

    def noted(self, messages):
        """A chat whose fetching waits for `run`, and what its note said at each change of its lines."""
        window, jobs, seen = Window(messages), [], []
        window.worker = type("Later", (), {"submit": lambda worker, key, job: jobs.append(job)})()

        def put(key, value):
            if key.startswith("kodeck.chat.") and window.values.get(key, "") != value:
                seen.append(window.values.get("kodeck.chatnote"))
            window.values[key] = value
        window.set = put
        chat = chatview.Chat(window)
        self.addCleanup(chat.stop)

        def run():
            while jobs:
                jobs.pop()()
        return window, chat, run, seen

    def test_the_note_and_the_lines_are_never_there_together(self):
        # each line takes Kodi a frame: a note that went after them stood in the middle of them for seconds
        window, chat, run, seen = self.noted([{"at": float(n), "user": "ann", "text": "hi %d" % n} for n in range(20, 40)])
        chat.down = True
        chat.show(30.0)
        self.assertEqual(window.values["kodeck.chatnote"], "The chat can't be reached right now")
        run()
        chat.show(30.0)
        self.assertEqual(len(lines_of(window)), 11)
        self.assertEqual(set(seen), {""})
        chat.show(5.0)  # back to before the first message: the lines go, then the note comes
        self.assertEqual((lines_of(window), set(seen)), ([], {""}))
        self.assertEqual(window.values["kodeck.chatnote"], "No chat up to here")

    def test_no_note_before_the_chat_was_asked_for(self):
        window, chat, run, _ = self.noted([])
        chat.show(30.0)
        self.assertEqual(window.values.get("kodeck.chatnote", ""), "")  # whether there is any isn't known yet
        run()
        chat.show(30.0)
        self.assertEqual(window.values["kodeck.chatnote"], "No chat up to here")

    def test_an_emote_shows_once_its_picture_is_here(self):
        window = Window([{"at": 5.0, "user": "ann", "text": "Kappa hi", "emotes": "25:0-4"}])
        chat = chatview.Chat(window)
        self.addCleanup(chat.stop)
        chat.show(10.0)
        # the picture comes on the emotes' thread: until it is here, the emote is its name
        self.assertTrue(lines_of(window)[0].endswith("Kappa hi"), lines_of(window))
        deadline = time.monotonic() + 3
        while not chat.emotes.generation and time.monotonic() < deadline:
            time.sleep(0.02)
        chat.show(10.0)
        shown = lines_of(window)
        self.assertEqual(len(shown), 1)
        self.assertNotIn("Kappa", shown[0])
        self.assertTrue(shown[0].endswith(" hi"))
        self.assertTrue(window.values["kodeck.chat.emote0"].endswith(".png"))
        self.assertEqual(self.arrived, [self.emotes.TWITCH % ("25", "default")])

    def test_badges_have_their_pictures_and_their_room_before(self):
        asked, address = threading.Event(), "https://static-cdn.jtvnw.net/badges/v1/%s/2"

        def badges():
            asked.wait(5)
            return {"moderator/1": {"url": address % "m"}, "bits/100": {"url": address % "b"}}
        window = Window([{"at": 5.0, "user": "ann", "text": "hi", "badges": "moderator/1,bits/100"}], badges)
        chat = chatview.Chat(window)
        self.addCleanup(chat.stop)
        self.addCleanup(asked.set)
        chat.show(10.0)
        before = lines_of(window)
        self.assertEqual((before[0][:6], pictures_of(window)), (" " * 6, []))
        asked.set()
        deadline = time.monotonic() + 3
        while len(pictures_of(window)) < 2 and time.monotonic() < deadline:
            chat.show(10.0)
            time.sleep(0.02)
        self.assertEqual([(left, height) for left, _, height, _ in pictures_of(window)], [(0, 22), (26, 22)])
        self.assertEqual(lines_of(window), before)  # the text stayed where it was
        self.assertEqual(sorted(self.arrived), [address % "b", address % "m"])

    def test_pictures_come_several_at_a_time(self):
        """A lively chat's first page has some forty badges: one after the other they took seconds."""
        together = threading.Barrier(3)
        chatview.fetch_picture = lambda url: together.wait(1.5) is None or PNG
        window = Window([{"at": float(n), "user": "ann", "text": "Kappa", "emotes": "%d:0-4" % n} for n in range(6)])
        chat = chatview.Chat(window)
        self.addCleanup(chat.stop)
        chat.show(10.0)
        deadline = time.monotonic() + 3
        while chat.emotes.generation < 6 and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual((len(chat.emotes.ready), chat.emotes.failed), (6, set()))

    def test_a_service_that_is_slow_holds_up_nobody_elses_pictures(self):
        """7TV and the others tell a channel's emotes first: until all had answered, not even Twitch's own came."""
        slow = threading.Event()
        self.addCleanup(slow.set)
        self.addCleanup(setattr, chatview, "fetch_json", chatview.fetch_json)
        chatview.fetch_json = lambda url: slow.wait(5) and {}
        self.state.settings["chat_emotes"] = "all"
        window = Window([{"at": 5.0, "user": "ann", "text": "Kappa", "emotes": "25:0-4"}])
        chat = chatview.Chat(window)
        self.addCleanup(chat.stop)
        chat.show(10.0)
        deadline = time.monotonic() + 2
        while not chat.emotes.generation and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.arrived, [self.emotes.TWITCH % ("25", "default")])

    def test_a_badge_without_its_picture_is_kodecks_own(self):
        address = "https://static-cdn.jtvnw.net/badges/v1/%s/2"

        def fetch(url):
            raise OSError("down")
        chatview.fetch_picture = fetch
        window = Window([{"at": 5.0, "user": "ann", "text": "hi", "badges": "moderator/1,bits/100"}],
                        lambda: {"moderator/1": {"url": address % "m"}, "bits/100": {"url": address % "b"}})
        chat = chatview.Chat(window)
        self.addCleanup(chat.stop)
        deadline = time.monotonic() + 3
        while chat.emotes.generation < 2 and time.monotonic() < deadline:
            chat.show(10.0)
            time.sleep(0.02)
        chat.show(10.0)
        self.assertEqual([path for *_, path in pictures_of(window)], ["kodeck-badge-moderator.png"])
        self.assertEqual(lines_of(window)[0][:4], "   [")  # and no room for the one that has none


def lines_of(window):
    """The chat's lines as shown, top to bottom."""
    labels, _ = kodi_stubs.chat_drawn(window.frame is L.THEATER, window.values)
    return [text for _, _, text in sorted(labels, key=lambda label: label[1])]


def pictures_of(window):
    """The pictures over the chat's lines, `(left, top, height, path)`."""
    return kodi_stubs.chat_drawn(window.frame is L.THEATER, window.values)[1]


PNG = b"\x89PNG\r\n\x1a\n" + b"\0\0\0\rIHDR" + struct.pack(">II", 56, 56) + b"\x08\x06\0\0\0"
