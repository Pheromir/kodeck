"""Kodeck's own boxes in place of Kodi's dialogs: a message or question, a list to choose from, a dropdown and a
keyboard."""

import xbmcgui

from . import entry, kodi
from . import layout as L

ACTION_BACKSPACE = 110
REMOTE_DIGITS = range(58, 68)  # a remote's number keys, 0 to 9
CANCEL, DONE = "cancel", "done"
# what the buttons of L.KEYBOARD_BUTTONS do
BAR = dict(zip((control_id for control_id, _ in L.KEYBOARD_BUTTONS), (entry.SPACE, entry.DELETE, entry.CLEAR, CANCEL, DONE)))


class Message(xbmcgui.WindowXMLDialog):
    heading = text = yes = no = ""
    agreed = False

    def onInit(self):
        for key in ("heading", "text", "yes", "no"):
            self.setProperty("kodeck." + key, getattr(self, key))
        self.setFocusId(L.MESSAGE_YES)

    def onClick(self, control_id):
        self.agreed = control_id == L.MESSAGE_YES
        self.close()

    def onAction(self, action):
        if action.getId() in kodi.BACK:
            self.close()


class Chooser(xbmcgui.WindowXMLDialog):
    heading = ""
    options = ()  # (text, what stands at its right)
    current = -1
    chosen = -1

    def onInit(self):
        self.setProperty("kodeck.heading", self.heading)
        options = self.getControl(L.CHOOSER_LIST)
        options.reset()
        options.addItems([xbmcgui.ListItem(text, detail, offscreen=True) for text, detail in self.options])
        self.setProperty("kodeck.rows", str(max(1, min(len(self.options), L.CHOOSER_SHOWN))))
        options.selectItem(max(self.current, 0))
        self.setProperty("kodeck.placed", "true")
        kodi.when_shown(L.CHOOSER_LIST)
        self.setFocusId(L.CHOOSER_LIST)

    def onClick(self, control_id):
        if control_id == L.CHOOSER_LIST:
            self.chosen = kodi.selected(L.CHOOSER_LIST)
            self.close()

    def onAction(self, action):
        if action.getId() in kodi.BACK:
            self.close()


class Dropdown(xbmcgui.WindowXMLDialog):
    labels = ()
    current = -1
    anchor = (0, 0, 0)  # left, top and height of the row it opens at
    chosen = -1

    def onInit(self):
        options = self.getControl(L.CHOICE_LIST)
        options.reset()
        listed = [xbmcgui.ListItem(text, offscreen=True) for text in self.labels]
        for index, item in enumerate(listed):
            item.setProperty("current", "true" if index == self.current else "")
        options.addItems(listed)
        self.setProperty("kodeck.rows", str(len(self.labels)))
        left, row_top, row_height = self.anchor
        height = len(self.labels) * L.CHOICE_ROW + 2 * L.CHOICE_PADDING
        self.setProperty("kodeck.at.box", L.spot(left, entry.dropdown_top(row_top, row_height, height)))
        options.selectItem(max(self.current, 0))
        self.setProperty("kodeck.placed", "true")
        kodi.when_shown(L.CHOICE_LIST)
        self.setFocusId(L.CHOICE_LIST)

    def onClick(self, control_id):
        if control_id == L.CHOICE_LIST:
            self.chosen = kodi.selected(L.CHOICE_LIST)
            self.close()

    def onAction(self, action):
        if action.getId() in kodi.BACK:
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
        self.getControl(L.KEYBOARD_FIELD).setLabel(entry.shown(self.text))
        kodi.redraw(self)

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
        if action_id in kodi.BACK:
            self.close()
        elif action_id == ACTION_BACKSPACE:
            self.press(entry.DELETE)
        elif action_id in REMOTE_DIGITS:
            self.press(str(action_id - REMOTE_DIGITS[0]))


def confirm(heading, text, yes, no=""):
    """Asks something, `yes` and `no` being the buttons; whether the viewer chose `yes`. Back is a no."""
    box = Message("script-kodeck-message.xml", kodi.PATH, "default", "1080i")
    box.heading, box.text, box.yes, box.no = heading, text, yes, no
    box.doModal()
    agreed = box.agreed
    del box
    return agreed


def tell(heading, text):
    """Tells something, until the viewer has read it."""
    confirm(heading, text, kodi.t(30213))


def pick(heading, options, current=-1):
    """The index of one of `options` (`(text, what stands at its right)`), or -1."""
    box = Chooser("script-kodeck-chooser.xml", kodi.PATH, "default", "1080i")
    box.heading, box.options, box.current = heading, list(options), current
    box.doModal()
    chosen = box.chosen
    del box
    return chosen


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
