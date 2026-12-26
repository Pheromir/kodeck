import time
import unittest

from . import kodi_stubs

kodi_stubs.install()

from kodeck import entry, pickers  # noqa: E402
from kodeck import layout as L  # noqa: E402


class Action:
    def __init__(self, action_id, button_code=0):
        self.action_id, self.button_code = action_id, button_code

    def getId(self):
        return self.action_id

    def getButtonCode(self):
        return self.button_code


class Entry(unittest.TestCase):
    def test_keys_fill_the_rows(self):
        for language in entry.LETTERS:
            typed = [entry.keys(language, layer) for layer in (entry.SMALL, entry.CAPITALS, entry.MORE)]
            for keys in typed:
                self.assertEqual((len(keys), len(set(keys))), (entry.COLUMNS * entry.ROWS,) * 2)
                self.assertTrue(all(len(key) == 1 for key in keys))
            for needed in ":/.-_@?=&%+~[]TAPEDECKtapedeck0123456789":  # an address: a path in capitals, IPv6, a query
                self.assertTrue(any(needed in keys for keys in typed), (language, needed))

    def test_the_letters_are_where_a_language_has_them(self):
        self.assertEqual("".join(entry.keys("de")[12:23]), "qwertzuiopü")
        self.assertEqual("".join(entry.keys("en")[12:22]), "qwertyuiop")
        self.assertEqual("".join(entry.keys("de", entry.CAPITALS)[12:23]), "QWERTZUIOPÜ")
        self.assertIn("ß", entry.keys("de", entry.CAPITALS))
        self.assertEqual(entry.keys("fr"), entry.keys("en"))

    def test_typing(self):
        text = entry.typed("https:", "/")
        self.assertEqual(text, "https:/")
        self.assertEqual(entry.typed(text, entry.DELETE), "https:")
        self.assertEqual(entry.typed("a", entry.SPACE), "a ")
        self.assertEqual(entry.typed("abc", entry.CLEAR), "")
        self.assertEqual(entry.typed("", entry.DELETE), "")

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
        self.kodi = kodi_stubs.reset()
        self.kodi.settings.update(keys_on_screen="true", language="de")
        self.open()

    def open(self, text="https://"):
        self.keyboard = pickers.Keyboard("script-kodeck-keyboard.xml", "", "default", "1080i")
        self.keyboard.heading, self.keyboard.text = "Address", text
        self.keyboard.onInit()
        self.addCleanup(self.keyboard.leave)
        self.field = self.keyboard.getControl(L.KEYBOARD_FIELD)

    def press_key(self, key):
        self.keyboard.onClick(L.KEYBOARD_KEYS + self.keyboard.keys.index(key))

    def press_button(self, what):
        self.keyboard.onClick(next(control_id for control_id, does in pickers.BAR.items() if does == what))

    def type(self, text):
        """What a real keyboard does: Kodi puts it into the field and says that it changed."""
        for letter in text:
            self.field.text += letter
            self.keyboard.onClick(L.KEYBOARD_FIELD)

    def kodis_opens(self):
        self.kodi.conditions["Window.IsActive(virtualkeyboard)"] = True
        until = time.monotonic() + 3
        while self.keyboard.kodis is None and time.monotonic() < until:
            time.sleep(0.01)

    def test_keys_type_and_done_gives_the_text(self):
        self.assertEqual(self.keyboard.getControl(L.KEYBOARD_HEADING).label, "Address")
        self.assertEqual((self.keyboard.getFocusId(), self.field.text), (L.KEYBOARD_KEYS, "https://"))
        for key in "nas:8":
            self.press_key(key)
        self.assertEqual(self.field.text, "https://nas:8")
        self.assertEqual(self.keyboard.getProperty("kodeck.redraw"), "")  # hidden for a frame only
        self.press_button(entry.DELETE)
        self.keyboard.onAction(Action(pickers.REMOTE_DIGITS[0] + 5))
        self.press_button(pickers.DONE)
        self.assertEqual(self.keyboard.result, "https://nas:5")
        self.assertTrue(self.keyboard.closed.is_set())

    def test_capitals_and_signs(self):
        self.press_button(entry.CLEAR)
        drawn = []
        self.addCleanup(setattr, pickers.kodi, "redraw", pickers.kodi.redraw)
        pickers.kodi.redraw = drawn.append

        def shown():
            return self.keyboard.getProperty("kodeck.key.17"), self.keyboard.getProperty("kodeck.layer")
        self.assertEqual(shown(), ("z", "ABC"))
        self.press_button(pickers.LAYER)
        self.assertEqual((shown(), drawn), (("Z", "[#]"), [self.keyboard]))  # Kodi would show them with the next key only
        self.press_key("T")
        self.press_button(pickers.LAYER)
        self.assertEqual(self.keyboard.getProperty("kodeck.layer"), "abc")
        for key in "[]%":
            self.press_key(key)
        self.press_button(pickers.LAYER)
        self.press_key("a")
        self.assertEqual(self.field.text, "T[]%a")

    def test_clear_and_cancel(self):
        self.press_button(entry.CLEAR)
        self.assertEqual(self.field.text, "")
        self.press_button(pickers.CANCEL)
        self.assertIsNone(self.keyboard.result)
        self.assertTrue(self.keyboard.closed.is_set())

    def test_back_cancels(self):
        self.keyboard.onAction(Action(92))
        self.assertIsNone(self.keyboard.result)
        self.assertTrue(self.keyboard.closed.is_set())

    def test_a_real_keyboards_backspace_deletes(self):
        """To Kodi's menus it means Back."""
        self.open("ab")
        for left in ("a", ""):
            self.keyboard.onAction(Action(92, pickers.BACKSPACE_KEY))
            self.assertEqual((self.field.text, self.keyboard.closed.is_set()), (left, False))
        self.keyboard.onAction(Action(92, pickers.BACKSPACE_KEY))  # nothing left to delete
        self.assertTrue(self.keyboard.closed.is_set())

    def test_a_real_keyboard_types_into_the_field_and_enter_is_done(self):
        self.keyboard.setFocusId(L.KEYBOARD_FIELD)
        self.type("nas:80")
        for ignored in (pickers.REMOTE_DIGITS[0] + 8, pickers.ACTION_BACKSPACE):  # Kodi had the field do it
            self.keyboard.onAction(Action(ignored))
        self.assertEqual(self.field.text, "https://nas:80")
        self.kodis_opens()  # as it does for Enter: it goes at once
        until = time.monotonic() + 3
        while not self.kodi.builtins and time.monotonic() < until:
            time.sleep(0.01)
        self.assertEqual(self.kodi.builtins[0], "Dialog.Close(virtualkeyboard,true)")
        self.kodi.conditions.clear()
        self.keyboard.onAction(Action(pickers.SELECT))
        self.assertEqual((self.keyboard.result, self.keyboard.closed.is_set()), ("https://nas:80", True))

    def test_ok_on_the_field_opens_kodis_own(self):
        self.keyboard.setFocusId(L.KEYBOARD_FIELD)
        self.kodis_opens()
        self.kodi.conditions.clear()
        self.keyboard.onAction(Action(pickers.SELECT))  # left without a change: still here
        self.assertFalse(self.keyboard.closed.is_set())
        self.kodis_opens()
        self.assertEqual(self.kodi.builtins, [])  # it stays, as nobody typed into the field
        self.kodi.conditions.clear()
        self.field.text = "http://[fd00::1]"
        self.keyboard.onClick(L.KEYBOARD_FIELD)
        self.keyboard.onAction(Action(pickers.SELECT))
        self.assertEqual((self.keyboard.result, self.keyboard.closed.is_set()), ("http://[fd00::1]", True))

    def test_opens_where_text_was_typed_the_last_time(self):
        self.keyboard.setFocusId(L.KEYBOARD_FIELD)
        self.type("nas")
        self.press_button(pickers.DONE)
        self.assertEqual(self.kodi.settings["keys_on_screen"], "false")
        self.open()
        self.assertEqual(self.keyboard.getFocusId(), L.KEYBOARD_FIELD)
        self.press_key("n")
        self.press_button(pickers.DONE)
        self.assertEqual(self.kodi.settings["keys_on_screen"], "true")
        self.open()
        self.press_button(pickers.DONE)  # nothing was typed: that says nothing
        self.assertEqual(self.kodi.settings["keys_on_screen"], "true")


class Skin(unittest.TestCase):
    def test_the_keys_lead_to_the_field_and_the_buttons_and_back(self):
        import re
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
        import make_skin
        xml = make_skin.keyboard_window()
        ways = {int(i): dict(re.findall(r"<(on\w+)>(\d+)<", body))
                for i, body in re.findall(r'<control type="(?:button|edit)" id="(\d+)">(.*?)</control>', xml)}
        self.assertEqual(len(ways), entry.COLUMNS * entry.ROWS + len(L.KEYBOARD_BUTTONS) + 1)
        last = L.KEYBOARD_KEYS + (entry.ROWS - 1) * entry.COLUMNS
        buttons = [button[0] for button in L.KEYBOARD_BUTTONS]
        self.assertEqual([buttons.index(int(ways[last + column]["ondown"])) for column in range(entry.COLUMNS)],
                         [0, 1, 1, 2, 2, 2, 3, 3, 4, 4, 5, 5])
        for control_id in buttons:  # up and down again leads back
            self.assertEqual(int(ways[int(ways[control_id]["onup"])]["ondown"]), control_id)
        self.assertEqual({ways[L.KEYBOARD_KEYS + column]["onup"] for column in range(entry.COLUMNS)}, {str(L.KEYBOARD_FIELD)})
        self.assertEqual(int(ways[L.KEYBOARD_FIELD]["ondown"]), L.KEYBOARD_KEYS)
        self.assertEqual(int(ways[L.KEYBOARD_KEYS]["ondown"]), L.KEYBOARD_KEYS + entry.COLUMNS)
        self.assertNotIn("onleft", ways[L.KEYBOARD_KEYS])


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
