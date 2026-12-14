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
        self.assertTrue(self.keyboard.getControl(L.KEYBOARD_REDRAW).visible)  # hidden for a frame only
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
        self.assertEqual(self.options.getSelectedPosition(), 1)
        self.assertEqual(self.dropdown.getControl(L.CHOICE_GROUP).position, (760, 380))
        self.assertEqual(self.dropdown.getControl(L.CHOICE_BACKGROUND).height, 3 * L.CHOICE_ROW + 2 * L.CHOICE_PADDING)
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
