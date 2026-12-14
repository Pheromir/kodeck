"""Kodeck's own dropdown and keyboard, in place of Kodi's select and input dialogs."""

import time

import xbmcgui

from . import entry, kodi
from . import layout as L

CLOSE_ACTIONS = (xbmcgui.ACTION_PREVIOUS_MENU, xbmcgui.ACTION_NAV_BACK)
ACTION_BACKSPACE = 110
REMOTE_DIGITS = range(58, 68)  # a remote's number keys, 0 to 9
CANCEL, DONE = "cancel", "done"
# what the buttons of L.KEYBOARD_BUTTONS do
BAR = dict(zip((control_id for control_id, _ in L.KEYBOARD_BUTTONS), (entry.SPACE, entry.DELETE, entry.CLEAR, CANCEL, DONE)))
REDRAW_FRAME = 0.05


class Dropdown(xbmcgui.WindowXMLDialog):
    labels = ()
    current = -1
    anchor = (0, 0, 0)  # left, top and height of the row it opens at
    chosen = -1

    def onInit(self):
        options = self.getControl(L.CHOICE_LIST)
        options.reset()
        for index, text in enumerate(self.labels):
            item = xbmcgui.ListItem(text, offscreen=True)
            item.setProperty("current", "true" if index == self.current else "")
            options.addItem(item)
        rows = len(self.labels) * L.CHOICE_ROW
        self.getControl(L.CHOICE_BACKGROUND).setHeight(rows + 2 * L.CHOICE_PADDING)
        left, row_top, row_height = self.anchor
        self.getControl(L.CHOICE_GROUP).setPosition(
            left, entry.dropdown_top(row_top, row_height, rows + 2 * L.CHOICE_PADDING))
        options.selectItem(max(self.current, 0))
        self.setFocusId(L.CHOICE_LIST)
        self.setProperty("kodeck.placed", "true")

    def onClick(self, control_id):
        if control_id == L.CHOICE_LIST:
            self.chosen = self.getControl(L.CHOICE_LIST).getSelectedPosition()
            self.close()

    def onAction(self, action):
        if action.getId() in CLOSE_ACTIONS:
            self.close()


class Keyboard(xbmcgui.WindowXMLDialog):
    heading = ""
    text = ""
    result = None

    def onInit(self):
        self.getControl(L.KEYBOARD_HEADING).setLabel(self.heading)
        self.show_text()
        self.setFocusId(L.KEYBOARD_KEYS)

    def show_text(self):
        """Kodi would draw the changed text only with the next key; the clear cover over it, hidden for a frame, has
        it drawn now (see gui.Window.redraw_settings)."""
        self.getControl(L.KEYBOARD_FIELD).setLabel(entry.shown(self.text))
        cover = self.getControl(L.KEYBOARD_REDRAW)
        cover.setVisible(False)
        time.sleep(REDRAW_FRAME)
        cover.setVisible(True)

    def press(self, key):
        self.text = entry.typed(self.text, key)
        self.show_text()

    def onClick(self, control_id):
        if 0 <= control_id - L.KEYBOARD_KEYS < len(entry.KEYS):
            self.press(entry.KEYS[control_id - L.KEYBOARD_KEYS])
        elif BAR.get(control_id) == DONE:
            self.result = self.text
            self.close()
        elif BAR.get(control_id) == CANCEL:
            self.close()
        elif control_id in BAR:
            self.press(BAR[control_id])

    def onAction(self, action):
        action_id = action.getId()
        if action_id in CLOSE_ACTIONS:
            self.close()
        elif action_id == ACTION_BACKSPACE:
            self.press(entry.DELETE)
        elif action_id in REMOTE_DIGITS:
            self.press(str(action_id - REMOTE_DIGITS[0]))


def choose(labels, current, anchor):
    """The index of the option chosen in a dropdown at `anchor` (left, top and height of its row), or -1."""
    dropdown = Dropdown("script-kodeck-choice.xml", kodi.PATH, "default", "1080i")
    dropdown.labels, dropdown.current, dropdown.anchor = list(labels), current, anchor
    dropdown.doModal()
    chosen = dropdown.chosen
    del dropdown
    return chosen


def ask(heading, text=""):
    """The text typed on Kodeck's keyboard, starting from `text`; None when it is cancelled."""
    keyboard = Keyboard("script-kodeck-keyboard.xml", kodi.PATH, "default", "1080i")
    keyboard.heading, keyboard.text = heading, text
    keyboard.doModal()
    result = keyboard.result
    del keyboard
    return result
