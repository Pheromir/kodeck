import unittest

from . import kodi_stubs

kodi_stubs.install()

from kodeck import entry, pickers  # noqa: E402
from kodeck import layout as L  # noqa: E402


class Action:
    def __init__(self, action_id):
        self.action_id = action_id

    def getId(self):
        return self.action_id


class Entry(unittest.TestCase):
    def test_keys_fill_the_rows(self):
        self.assertTrue(all(len(row) == entry.COLUMNS for row in entry.KEY_ROWS))
        self.assertEqual(len(entry.KEYS), len(set(entry.KEYS)))
        for needed in ":/.-_@?=":
            self.assertIn(needed, entry.KEYS)

    def test_typing(self):
        text = entry.typed("https:", "/")
        self.assertEqual(text, "https:/")
        self.assertEqual(entry.typed(text, entry.DELETE), "https:")
        self.assertEqual(entry.typed("a", entry.SPACE), "a ")
        self.assertEqual(entry.typed("abc", entry.CLEAR), "")
        self.assertEqual(entry.typed("", entry.DELETE), "")

    def test_a_long_text_shows_its_end(self):
        self.assertEqual(entry.shown("abc"), "abc" + entry.CURSOR)
        long = "x" * 80 + "end"
        self.assertEqual(entry.shown(long, 10), "…" + "x" * 6 + "end" + entry.CURSOR)

    def test_buttons_and_the_keys_over_them(self):
        self.assertEqual([entry.button_under(c, 5) for c in range(12)], [0, 0, 0, 1, 1, 2, 2, 2, 3, 3, 4, 4])
        self.assertEqual([entry.column_over(b, 5) for b in range(5)], [1, 3, 6, 8, 10])
        self.assertTrue(all(entry.button_under(entry.column_over(b, 5), 5) == b for b in range(5)))

    def test_a_dropdown_opens_below_its_row_or_above(self):
        self.assertEqual(entry.dropdown_top(300, 80, 200), 380)
        self.assertEqual(entry.dropdown_top(900, 80, 200), 700)  # no room below
        self.assertEqual(entry.dropdown_top(100, 80, 1000), 40)  # no room either way


class Message(unittest.TestCase):
    def setUp(self):
        self.kodi = kodi_stubs.reset()

    def box(self, **values):
        box = pickers.Message("script-kodeck-message.xml", "", "default", "1080i")
        for key, value in values.items():
            setattr(box, key, value)
        box.onInit()
        return box

    def test_a_question(self):
        box = self.box(heading="Kodeck", text="Turn it on?", yes="Yes", no="No")
        self.assertEqual([box.getProperty("kodeck." + key) for key in ("heading", "text", "yes", "no")],
                         ["Kodeck", "Turn it on?", "Yes", "No"])
        self.assertEqual(box.getFocusId(), L.MESSAGE_YES)
        box.onClick(L.MESSAGE_YES)
        self.assertEqual((box.agreed, box.closed.is_set()), (True, True))

    def test_no_and_back_are_a_no(self):
        for leave in (lambda box: box.onClick(L.MESSAGE_NO), lambda box: box.onAction(Action(92))):
            box = self.box(text="?", yes="Yes", no="No")
            leave(box)
            self.assertEqual((box.agreed, box.closed.is_set()), (False, True))

    def test_something_told_has_one_button(self):
        self.assertEqual(self.box(text="!", yes="OK").getProperty("kodeck.no"), "")


class Chooser(unittest.TestCase):
    def box(self, count, current=-1):
        kodi_stubs.reset()
        box = pickers.Chooser("script-kodeck-chooser.xml", "", "default", "1080i")
        box.heading, box.options, box.current = "Moments", [("Text %d" % n, "%d:00" % n) for n in range(count)], current
        box.onInit()
        return box

    def test_choosing(self):
        box = self.box(3, 1)
        options = box.getControl(L.CHOOSER_LIST)
        self.assertEqual([(i.label, i.label2) for i in options.items][:2], [("Text 0", "0:00"), ("Text 1", "1:00")])
        self.assertEqual((options.selected, box.getFocusId()), (1, L.CHOOSER_LIST))
        options.selectItem(2)
        box.onClick(L.CHOOSER_LIST)
        self.assertEqual((box.chosen, box.closed.is_set()), (2, True))

    def test_back_chooses_nothing(self):
        box = self.box(3)
        box.onAction(Action(92))
        self.assertEqual((box.chosen, box.closed.is_set()), (-1, True))

    def test_as_high_as_its_options_up_to_what_it_shows(self):
        def background(count):
            _, (left, top, width, height, _) = kodi_stubs.Drawn("script-kodeck-chooser.xml", self.box(count).properties).images
            self.assertEqual((2 * left + width, 2 * top + height), (1920, 1080))  # in the middle of the screen
            return height
        heights = [background(count) for count in (3, L.CHOOSER_SHOWN, 40, 0)]
        self.assertEqual(heights[1] - heights[0], (L.CHOOSER_SHOWN - 3) * L.CHOOSER_ROW)
        self.assertEqual(heights[1], heights[2])


class Keyboard(unittest.TestCase):
    def setUp(self):
        kodi_stubs.reset()
        self.keyboard = pickers.Keyboard("script-kodeck-keyboard.xml", "", "default", "1080i")
        self.keyboard.heading, self.keyboard.text = "Address", "https://"
        self.keyboard.onInit()

    def field(self):
        return self.keyboard.getControl(L.KEYBOARD_FIELD).label

    def press_key(self, key):
        self.keyboard.onClick(L.KEYBOARD_KEYS + entry.KEYS.index(key))

    def press_button(self, what):
        self.keyboard.onClick(next(control_id for control_id, does in pickers.BAR.items() if does == what))

    def test_keys_type_and_done_gives_the_text(self):
        self.assertEqual(self.keyboard.getControl(L.KEYBOARD_HEADING).label, "Address")
        self.assertEqual(self.keyboard.getFocusId(), L.KEYBOARD_KEYS)
        for key in "nas:8":
            self.press_key(key)
        self.assertEqual(self.field(), entry.shown("https://nas:8"))
        self.assertEqual(self.keyboard.getProperty("kodeck.redraw"), "")  # hidden for a frame only
        self.press_button(entry.DELETE)
        self.keyboard.onAction(Action(pickers.REMOTE_DIGITS[0] + 5))
        self.press_button(pickers.DONE)
        self.assertEqual(self.keyboard.result, "https://nas:5")
        self.assertTrue(self.keyboard.closed.is_set())

    def test_clear_and_cancel(self):
        self.press_button(entry.CLEAR)
        self.assertEqual(self.field(), entry.shown(""))
        self.press_button(pickers.CANCEL)
        self.assertIsNone(self.keyboard.result)
        self.assertTrue(self.keyboard.closed.is_set())

    def test_back_cancels(self):
        self.keyboard.onAction(Action(92))
        self.assertIsNone(self.keyboard.result)
        self.assertTrue(self.keyboard.closed.is_set())


class Skin(unittest.TestCase):
    def test_the_keys_lead_to_the_buttons_and_back(self):
        import re
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
        import make_skin
        xml = make_skin.keyboard_window()
        ways = {int(i): dict(re.findall(r"<(on\w+)>(\d+)<", body))
                for i, body in re.findall(r'<control type="button" id="(\d+)">(.*?)</control>', xml)}
        self.assertEqual(len(ways), len(entry.KEYS) + len(L.KEYBOARD_BUTTONS))
        m = L.KEYBOARD_KEYS + entry.KEYS.index("m")
        buttons = [control_id for control_id, _ in L.KEYBOARD_BUTTONS]
        self.assertEqual(int(ways[m]["ondown"]), buttons[2])  # the last row's 7th key: Clear under it
        self.assertEqual(int(ways[buttons[4]]["onup"]), L.KEYBOARD_KEYS + entry.KEYS.index("?"))
        self.assertEqual(int(ways[L.KEYBOARD_KEYS]["ondown"]), L.KEYBOARD_KEYS + entry.COLUMNS)
        self.assertNotIn("onleft", ways[L.KEYBOARD_KEYS])
        self.assertIn("<label>[COLOR FFFFFFFF]1[/COLOR]</label>", xml)  # not Kodi's text #1


class Dropdown(unittest.TestCase):
    def setUp(self):
        kodi_stubs.reset()
        self.dropdown = pickers.Dropdown("script-kodeck-choice.xml", "", "default", "1080i")
        self.dropdown.labels, self.dropdown.current, self.dropdown.anchor = ["a", "b", "c"], 1, (760, 300, 80)
        self.dropdown.onInit()
        self.options = self.dropdown.getControl(L.CHOICE_LIST)

    def test_it_opens_at_the_row_with_the_current_one_marked(self):
        self.assertEqual([item.label for item in self.options.items], ["a", "b", "c"])
        self.assertEqual([item.getProperty("current") for item in self.options.items], ["", "true", ""])
        self.assertEqual(self.options.selected, 1)
        _, background = kodi_stubs.Drawn("script-kodeck-choice.xml", self.dropdown.properties).images
        self.assertEqual(background[:4], (760, 380, L.CHOICE_WIDTH, 3 * L.CHOICE_ROW + 2 * L.CHOICE_PADDING))
        self.assertEqual(self.dropdown.getProperty("kodeck.placed"), "true")

    def test_a_click_chooses_back_does_not(self):
        self.options.selectItem(2)
        self.dropdown.onClick(L.CHOICE_LIST)
        self.assertEqual(self.dropdown.chosen, 2)
        self.setUp()
        self.dropdown.onAction(Action(10))
        self.assertEqual(self.dropdown.chosen, -1)


if __name__ == "__main__":
    unittest.main()
