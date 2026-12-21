import struct
import time
import unittest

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
    def lines(self, pieces, width=300, **message):
        return chatlines.lines(dict(MESSAGE, **message), pieces, PICTURES.get, measure, width, 28)

    def test_blanks_where_an_emote_goes(self):
        found = self.lines([("hi", None), (" ", None), ("Kappa", KAPPA), (" ", None), ("yo", None)])
        # "hi" ends at 73; a blank, then 28 + 2 + 2 pixels of emote: 4 blanks, the emote in their middle
        self.assertEqual(found, [Line(HEAD + "hi " + " " * 4 + " yo", [(83 + 6, 28, 28, "/k.png")])])

    def test_a_wide_emote_takes_its_width(self):
        found = self.lines([("w", WIDE)])
        self.assertEqual(found[0].emotes, [(53 + 2, 56, 28, "/w.gif")])  # 6 blanks for 60 pixels, in their middle
        self.assertEqual(found[0].label, HEAD + " " * 6)

    def test_an_emote_whose_picture_isnt_here_stays_its_name(self):
        found = self.lines([("hi", None), (" ", None), ("Kappa", Emote("later"))])
        self.assertEqual(found, [Line(HEAD + "hi Kappa")])

    def test_lines_break_before_an_emote_that_doesnt_fit(self):
        found = self.lines([("abcdefghijklmnop", None), (" ", None), ("Kappa", KAPPA)], width=230)
        self.assertEqual(found[0].label, HEAD + "abcdefghijklmnop")
        self.assertEqual(found[1], Line(" " * 4, [(6, 28, 28, "/k.png")]))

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
        found = self.lines([("hi", None)], badges="moderator/1,subscriber/12,unknown/1,partner/1,verified/1")
        # three icons of 22 pixels, 3 blanks each, the icon in their middle
        self.assertEqual(found[0].emotes, [(4, 22, 22, "kodeck-badge-moderator.png"),
                                           (34, 22, 22, "kodeck-badge-subscriber.png"),
                                           (64, 22, 22, "kodeck-badge-verified.png")])
        self.assertEqual(found[0].label, " " * 9 + HEAD + "hi")

    def test_no_colon_without_text(self):
        self.assertEqual(self.lines([], text="", amount="$5")[0].label,
                         "[COLOR FFFFFFFF][B]ann[/B][/COLOR] [COLOR FF2BB673][B]$5[/B][/COLOR]")


class FakeControl(kodi_stubs.Control):
    def __init__(self, calls):
        super().__init__()
        self.calls = calls

    def __getattribute__(self, name):
        if name.startswith("set"):
            object.__getattribute__(self, "calls").append(name)
        return object.__getattribute__(self, name)


class BoardTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.controls = {}
        self.board = chatview.Board(lambda i: self.controls.setdefault(i, kodi_stubs.placed(FakeControl(self.calls), i)), (20, 70), 3, 35)

    def shown(self):
        """The labels on show, by where they are inside the panel."""
        top = self.controls[L.OSD_CHAT].position[1] - 70 if L.OSD_CHAT in self.controls else 0
        return sorted((c.position[1] + top, c.label) for i, c in self.controls.items()
                      if L.OSD_CHAT_LINES <= i < L.OSD_CHAT_EMOTES and c.visible and c.label)

    def test_new_lines_touch_only_themselves(self):
        b = Line("B", [(10, 28, 28, "/k.png")])
        self.board.show([("a", Line("A")), ("b", b)])
        self.assertEqual(self.shown(), [(0, "A"), (35, "B")])
        emote = self.controls[L.OSD_CHAT_EMOTES]
        self.assertEqual((emote.position, emote.width, emote.image), ((10, 35 + 3), 28, "/k.png"))
        self.calls.clear()
        self.board.show([("a", Line("A")), ("b", b), ("c", Line("C"))])
        self.assertEqual(self.calls, ["setLabel"])  # the new line only: it is where the window has it
        self.assertEqual(self.shown(), [(0, "A"), (35, "B"), (70, "C")])
        # a line more than there is room for: the group moves up, the first line's label is hidden
        self.calls.clear()
        self.board.show([("b", b), ("c", Line("C")), ("d", Line("D"))])
        self.assertEqual(self.shown(), [(0, "B"), (35, "C"), (70, "D")])
        self.assertFalse(self.controls[L.OSD_CHAT_LINES].visible)  # A's label, hidden
        self.assertTrue(emote.visible)  # B's emote stays
        # hiding A, moving the group, and D's label (the spare one, never hidden, at its place)
        self.assertEqual(self.calls, ["setVisible", "setPosition", "setLabel"])

    def test_a_line_that_changes_changes_where_it_is(self):
        self.board.show([("a", Line("A")), ("b", Line("Kappa hi")), ("c", Line("C"))])
        self.calls.clear()
        # Kappa's picture came: B is laid out anew, with an emote
        self.board.show([("a", Line("A")), ("b2", Line("      hi", [(0, 28, 28, "/k.png")])), ("c", Line("C"))])
        self.assertEqual(self.shown(), [(0, "A"), (35, "      hi"), (70, "C")])
        self.assertEqual(self.calls, ["setLabel", "setImage", "setPosition"])  # nothing hidden

    def test_a_jump_writes_over_the_lines_where_they_are(self):
        self.board.show([("a", Line("A")), ("b", Line("B"))])
        self.calls.clear()
        self.board.show([("x", Line("X")), ("y", Line("Y")), ("z", Line("Z"))])
        self.assertEqual(self.shown(), [(0, "X"), (35, "Y"), (70, "Z")])
        self.assertNotIn("setVisible", self.calls)
        self.board.show([])
        self.assertEqual(self.shown(), [])

    def test_more_emotes_than_pictures(self):
        board = chatview.Board(lambda i: self.controls.setdefault(i, kodi_stubs.placed(FakeControl(self.calls), i)), (20, 70), 3, 35,
                               emote_slots=1)
        board.show([("a", Line("A", [(0, 28, 28, "/1"), (40, 28, 28, "/2")]))])
        self.assertEqual(self.controls[L.OSD_CHAT_EMOTES].image, "/1")
        self.assertNotIn(L.OSD_CHAT_EMOTES + 1, self.controls)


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

    def __init__(self, messages):
        self.entry = {"id": 7, "login": "teosgame", "user_id": "981"}
        self.frame = L.OVERLAY
        self.live = False
        self.controls, self.values = {}, {}
        self.client = type("Client", (), {"get": lambda client, path, **params: messages})()
        self.worker = type("Now", (), {"submit": lambda worker, key, job: job() or True})()

    def getControl(self, control_id):
        return self.controls.setdefault(control_id, kodi_stubs.placed(kodi_stubs.Control(), control_id))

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

    def noted(self, messages):
        """A chat whose fetching waits for `run`, and what its note said at each change of its lines."""
        window, jobs, seen = Window(messages), [], []
        window.worker = type("Later", (), {"submit": lambda worker, key, job: jobs.append(job)})()

        class Noting(kodi_stubs.Control):
            def setLabel(self, label):
                seen.append(window.values.get("kodeck.chatnote"))
                super().setLabel(label)

            def setVisible(self, visible):
                seen.append(window.values.get("kodeck.chatnote"))
                super().setVisible(visible)
        window.getControl = lambda control_id: window.controls.setdefault(
            control_id, kodi_stubs.placed(Noting(), control_id))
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
        picture = window.controls[L.OSD_CHAT_EMOTES]
        self.assertTrue(picture.visible and picture.image.endswith(".png"))
        self.assertEqual(self.arrived, [self.emotes.TWITCH % ("25", "default")])


def lines_of(window):
    shown = [(c.position[1], c.label) for i, c in window.controls.items()
             if L.OSD_CHAT_LINES <= i < L.OSD_CHAT_EMOTES and c.visible and c.label]
    return [label for _, label in sorted(shown)]


PNG = b"\x89PNG\r\n\x1a\n" + b"\0\0\0\rIHDR" + struct.pack(">II", 56, 56) + b"\x08\x06\0\0\0"
