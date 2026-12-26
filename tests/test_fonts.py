import glob
import os
import re
import struct
import tempfile
import unittest

from . import kodi_stubs

kodi_stubs.install()

from kodeck import detail, fonts, items, kodi  # noqa: E402


def table4(ranges, listed=None):
    """A cmap subtable of format 4 for `ranges` of `(first, last)`; `listed` is one more segment, `(first, glyphs)`,
    whose glyphs are given one by one (0: none)."""
    segments = [(first, last, (1 - first) & 0xFFFF, 0) for first, last in ranges]
    glyphs = b""
    if listed:
        first, ids = listed
        segments.append((first, first + len(ids) - 1, 0, None))
        glyphs = struct.pack(">%dH" % len(ids), *ids)
    segments.append((0xFFFF, 0xFFFF, 1, 0))
    count = len(segments)
    offsets = [2 * (count - i) if offset is None else offset for i, (_, _, _, offset) in enumerate(segments)]
    body = struct.pack(">%dH" % count, *[s[1] for s in segments]) + b"\0\0"
    body += struct.pack(">%dH" % count, *[s[0] for s in segments])
    body += struct.pack(">%dH" % count, *[s[2] for s in segments])
    body += struct.pack(">%dH" % count, *offsets) + glyphs
    return struct.pack(">HHHHHHH", 4, 14 + len(body), 0, 2 * count, 0, 0, 0) + body


def table12(ranges):
    groups = b"".join(struct.pack(">III", first, last, 1) for first, last in ranges)
    return struct.pack(">HHIII", 12, 0, 16 + len(groups), 0, len(ranges)) + groups


def make_font(subtables, units=1000, ascender=1069, descender=-293, gap=0, advances=()):
    """A font file with just what fonts.Font reads: head, hhea, a cmap of `(platform, encoding, subtable)` and the
    glyphs' `advances`."""
    head = b"\0" * 18 + struct.pack(">H", units) + b"\0" * 34
    hhea = b"\0" * 4 + struct.pack(">hhh", ascender, descender, gap) + b"\0" * 24 + struct.pack(">H", len(advances))
    cmap = struct.pack(">HH", 0, len(subtables))
    at = 4 + 8 * len(subtables)
    for platform, encoding, subtable in subtables:
        cmap += struct.pack(">HHI", platform, encoding, at)
        at += len(subtable)
    cmap += b"".join(subtable for _, _, subtable in subtables)
    tables = [(b"cmap", cmap), (b"head", head), (b"hhea", hhea)]
    if advances:
        tables.append((b"hmtx", b"".join(struct.pack(">Hh", advance, 0) for advance in advances)))
    out = struct.pack(">IHHHH", 0x00010000, len(tables), 0, 0, 0)
    at = 12 + 16 * len(tables)
    data = b""
    for tag, content in tables:
        out += struct.pack(">4sIII", tag, 0, at + len(data), len(content))
        data += content
    return out + data


LATIN = [(0x20, 0x7E), (0xA0, 0xFF), (0x2013, 0x2014)]


class FontTest(unittest.TestCase):
    def test_what_it_has_and_how_high_its_lines_are(self):
        font = fonts.Font(make_font([(3, 1, table4(LATIN))]))
        self.assertAlmostEqual(font.line, 1.362)
        for there in "Aä–":
            self.assertTrue(font.has(ord(there)), there)
        for missing in "Ж中♡🔥":
            self.assertFalse(font.has(ord(missing)), missing)

    def test_the_table_for_all_of_unicode_wins(self):
        font = fonts.Font(make_font([(3, 1, table4(LATIN)), (3, 10, table12(LATIN + [(0x1F525, 0x1F525)]))]))
        self.assertTrue(font.has(0x1F525))
        self.assertFalse(font.has(0x1F4A6))

    def test_a_glyph_listed_as_none_is_not_there(self):
        font = fonts.Font(make_font([(0, 3, table4(LATIN, listed=(0x400, [5, 0, 7])))]))
        self.assertEqual([font.has(c) for c in (0x400, 0x401, 0x402, 0x403)], [True, False, True, False])

    def test_a_file_that_is_no_font(self):
        with self.assertRaises((KeyError, struct.error)):
            fonts.Font(b"not a font at all, but long enough to be read as one")

    def test_fontset(self):
        text = """<fonts><fontset id="Default"><font><name>font13</name><filename>a.ttf</filename><size>30</size></font>
            <font><name>font45_title</name><filename>b.ttf</filename><size>45</size><linespacing>1.1</linespacing></font>
            <font><name>broken</name><filename>c.ttf</filename><size>big</size></font></fontset>
            <fontset id="Arial"><font><name>font13</name><filename>arial.ttf</filename><size>28</size></font></fontset></fonts>"""
        self.assertEqual(fonts.fontset(text, "Arial"), {"font13": ("arial.ttf", 28.0, 1.0)})
        default = fonts.fontset(text, "Gone")  # a fontset the skin doesn't have: its first
        self.assertEqual(default, {"font13": ("a.ttf", 30.0, 1.0), "font45_title": ("b.ttf", 45.0, 1.1)})


class WindowsFonts(unittest.TestCase):
    def test_kodeck_knows_each_the_windows_name(self):
        """What the skin's font lacks is left out of a text by what these tell, and a name some skins don't have is drawn
        much smaller."""
        used = set()
        for path in glob.glob(os.path.join(kodi_stubs.PLUGIN, "resources", "skins", "default", "1080i", "*.xml")):
            with open(path, encoding="utf-8") as f:
                used |= set(re.findall("<font>([^<]*)</font>", f.read()))
        self.assertEqual(used - set(kodi.SkinText.NAMES), set())


class PlainTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, items, "showable", items.showable)

    def test_leaves_out_what_the_font_lacks(self):
        font = fonts.Font(make_font([(3, 1, table4(LATIN))]))
        items.showable = font.has
        self.assertEqual(items.plain("Goal: ride 💦🔥 – später ♡ 中文 ok"), "Goal: ride – später ok")
        self.assertEqual(items.plain("👩‍👩‍👧 family ❤️"), " family ")

    def test_letters_and_digits_of_another_shape_become_ordinary_ones(self):
        """They are characters of their own, which a font for text lacks: whole words went, and the number of a part."""
        items.showable = fonts.Font(make_font([(3, 1, table4(LATIN))])).has
        for text, shown in (("𝓐𝓵𝓵𝓮𝓼 𝗻𝗲𝘂 𝟜", "Alles neu 4"), ("Ｌｉｖｅ！　Ⓛⓘⓥⓔ", "Live! Live"), ("🄻🅸🆅🅴 ᴛᴠ", "LIVE TV"),
                            ("Teil ➊ ❷ ⓷ ⓭ ⑳", "Teil 1 2 3 13 20"),
                            # a raised small capital is two steps away; an accent or a stroke the font lacks goes alone
                            ("ᶸ Ṽ ɕ ɖ Ɖ ɐ", "U V c d D a")):
            self.assertEqual(items.plain(text), shown)

    def test_signs_and_words_of_another_shape_too(self):
        items.showable = fonts.Font(make_font([(3, 1, table4(LATIN))])).has
        for text, shown in (("Neu❗ Was❓ ❝Ja❞ 1 ➕ 1", 'Neu! Was? "Ja" 1 + 1'), ("🆕 A 🆚 B 🆗", "NEW A VS B OK"),
                            ("【LIVE】Spiel ❨1❩ a‒b", "[LIVE]Spiel [1] a-b")):
            self.assertEqual(items.plain(text), shown)

    def test_letters_above_others_are_no_letters_of_the_text(self):
        items.showable = fonts.Font(make_font([(3, 1, table4(LATIN))])).has
        self.assertEqual(items.plain("L\u0363i\u0368v\u0336e"), "Live")

    def test_a_text_whose_letters_all_went_leaves_nothing(self):
        """Its signs alone would stand where the channel and the date do for a recording without a title."""
        items.showable = fonts.Font(make_font([(3, 1, table4(LATIN))])).has
        self.assertEqual(items.plain("【生放送】ゲーム配信！"), "")
        self.assertEqual(items.plain("【APEX】行く！"), "[APEX]!")
        self.assertEqual(items.plain("❗❗ 🔥"), "!! ")  # there were none

    def test_what_the_font_has_keeps_its_shape(self):
        items.showable = lambda codepoint: True
        self.assertEqual(items.plain("𝓛ive ➊ ①"), "𝓛ive ➊ ①")

    def test_what_is_no_other_shape_of_something_still_goes(self):
        items.showable = fonts.Font(make_font([(3, 1, table4(LATIN))])).has
        # a word of Chinese isn't its number, a flag not its letters
        self.assertEqual(items.plain("三国 ㊗ 🇩🇪 ok"), " ok")

    def test_a_fraction_doesnt_become_part_of_the_number_before_it(self):
        items.showable = lambda codepoint: codepoint not in (0xBD, 0x2044)
        self.assertEqual(items.plain("1½ h"), "1 1/2 h")

    def test_another_shape_brings_no_formatting_in(self):
        items.showable = fonts.Font(make_font([(3, 1, table4(LATIN))])).has
        self.assertEqual(items.plain("［B］loud［/B］ ＄INFO［Network.IPAddress］"), "loud INFO[Network.IPAddress]")
        self.assertEqual(items.words("［COLOR red］x"), ["x"])

    def test_guesses_without_a_font(self):
        items.showable = None
        self.assertEqual(items.plain("hot 🔥 stream ★ 中文 ❤️"), "hot stream 中文 ")
        self.assertEqual(items.plain("𝓛𝓲𝓿𝓮 🅻🅸🆅🅴 ➋ 🔥"), "Live LIVE 2 ")

    def test_plain_text_stays_as_it_is(self):
        items.showable = None
        self.assertEqual(items.plain("a  b  [EN] – c"), "a  b  [EN] – c")


class SkinTextTest(unittest.TestCase):
    """The active skin's fonts, found as Kodi finds them."""

    def setUp(self):
        self.kodi = kodi_stubs.reset()
        self.skin = tempfile.mkdtemp(prefix="kodeck-skin-")
        self.system = tempfile.mkdtemp(prefix="kodeck-fonts-")
        os.makedirs(os.path.join(self.skin, "xml"))
        os.makedirs(os.path.join(self.skin, "fonts"))
        with open(os.path.join(self.skin, "xml", "Font.xml"), "w", encoding="utf-8") as f:
            f.write("""<fonts><fontset id="Default">
                <font><name>font13</name><filename>Skin.ttf</filename><size>30</size></font>
                <font><name>font12</name><filename>Skin.ttf</filename><size>25</size></font>
                <font><name>font45_title</name><filename>System.ttf</filename><size>45</size></font>
                </fontset></fonts>""")
        with open(os.path.join(self.skin, "fonts", "Skin.ttf"), "wb") as f:
            f.write(make_font([(3, 1, table4(LATIN + [(0x2661, 0x2661)]))]))
        with open(os.path.join(self.system, "System.ttf"), "wb") as f:  # not in the skin: one of Kodi's own
            f.write(make_font([(3, 1, table4(LATIN))], ascender=900, descender=-300))
        self.kodi.paths.update({"special://skin/": self.skin, "special://xbmc/media/Fonts/": self.system})

    def test_reads_the_fonts_the_windows_name(self):
        text = kodi.SkinText()
        self.assertAlmostEqual(text.line_height("font12"), 25 * 1.362)
        self.assertAlmostEqual(text.line_height("font45_title"), 45 * 1.2)
        self.assertAlmostEqual(text.line_height("font10"), 30 * 1.362)  # a name the skin lacks: its font13
        self.assertTrue(text.showable(ord("ä")))
        self.assertFalse(text.showable(0x2661))  # one of the fonts lacks it
        self.assertFalse(text.showable(0x1F525))

    def test_a_skin_it_cant_read(self):
        os.remove(os.path.join(self.skin, "xml", "Font.xml"))
        text = kodi.SkinText()
        self.assertEqual(text.files, [])
        self.assertIsNone(text.line_height("font12"))

    def test_the_detail_page_makes_its_text_boxes_whole_lines_high(self):
        self.addCleanup(setattr, kodi, "TEXT", kodi.TEXT)
        kodi.TEXT = kodi.SkinText()
        self.kodi.dialog_timeout = 0.1
        entry = {"id": 7, "login": "vexa", "title": "A title", "status": "done", "started_at": 1000, "ended_at": 5000}
        detail.show(kodi.client(), entry, kodi.pictures())
        page = self.kodi.dialog
        self.assertEqual(page.getControl(detail.TITLE).height, 108)  # two lines of 54 in the room of 150
        # three of 34.05 in 124 and three of 40.86: as the page's XML has them, so they are left alone
        self.assertEqual((detail.HEIGHTS[detail.PLOT], detail.HEIGHTS[detail.LONG_TITLE]), (102, 122))
        self.assertEqual(list(page.controls).count(detail.PLOT) + list(page.controls).count(detail.LONG_TITLE), 0)
        with open(os.path.join(kodi_stubs.PLUGIN, "resources", "skins", "default", "1080i", "script-kodeck-detail.xml"),
                  encoding="utf-8") as f:
            xml = f.read()
        for control_id, height in detail.HEIGHTS.items():
            self.assertRegex(xml, 'id="%d"><left>120</left><top>\\d+</top><width>\\d+</width><height>%d<' % (control_id, height))
        self.assertEqual(page.getProperty("kodeck.longtitle"), "")
        self.assertEqual(page.getProperty("kodeck.title"), "A title")
        # too long for two lines of the big font: the smaller one, whole
        medium = "a rather long subject of a room " * 4
        detail.show(kodi.client(), dict(entry, title=medium), kodi.pictures())
        self.assertEqual(self.kodi.dialog.getProperty("kodeck.longtitle"), "1")
        self.assertEqual(self.kodi.dialog.getProperty("kodeck.title"), medium.strip())
        # too long for that too: cut after its third line
        detail.show(kodi.client(), dict(entry, title="a rather long subject of a room, " * 12), kodi.pictures())
        cut = self.kodi.dialog.getProperty("kodeck.title")
        self.assertTrue(cut.endswith("…") and not cut.endswith(",…"), cut)
        self.assertLess(len(cut), 260)


if __name__ == "__main__":
    unittest.main()
