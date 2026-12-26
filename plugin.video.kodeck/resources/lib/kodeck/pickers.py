"""Kodeck's own boxes in place of Kodi's dialogs: a message or question, a list to choose from, a dropdown and a
keyboard."""

import threading

import xbmc
import xbmcgui

from . import entry, kodi
from . import layout as L

SELECT, ACTION_BACKSPACE, ENTER = 7, 110, 135
REMOTE_DIGITS = range(58, 68)  # a remote's number keys, 0 to 9
BACKSPACE_KEY = 0xF008  # Kodi's button code for a real keyboard's Backspace, which means Back in its menus
KEYS_ON_SCREEN = "keys_on_screen"  # setting: whether text was typed with them the last time
LAYER, CANCEL, DONE = "layer", "cancel", "done"
# what the buttons of L.KEYBOARD_BUTTONS do
BAR = dict(zip((button[0] for button in L.KEYBOARD_BUTTONS),
               (LAYER, entry.SPACE, entry.DELETE, entry.CLEAR, CANCEL, DONE)))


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
    """Keys on the screen for a remote, and a text field a real keyboard, or a phone's app, types into. Kodi gives letters
    to a text field only: with anything else focused they do what they stand for in its menus, and an "s" opens the one to
    turn the device off. So this opens where text was typed the last time, on the keys or in the field.

    OK on a text field opens Kodi's own keyboard, which has every sign: what is typed there is taken, and it is done.
    Enter of a real keyboard is the same to Kodi, but means that the text is done already (see watch)."""

    heading = ""
    text = ""
    result = None
    layer = entry.SMALL
    on_screen = by_hand = False  # how text was typed: with the keys on the screen, into the field
    kodis = None  # the text Kodi's own keyboard opened with, while it is there and until its OK

    def onInit(self):
        self.over = threading.Event()
        self.getControl(L.KEYBOARD_HEADING).setLabel(self.heading)
        self.getControl(L.KEYBOARD_FIELD).setText(self.text)
        self.show_keys()
        self.setFocusId(L.KEYBOARD_KEYS if kodi.setting_bool(KEYS_ON_SCREEN) else L.KEYBOARD_FIELD)
        threading.Thread(target=self.watch, daemon=True).start()

    def show_keys(self):
        self.keys = entry.keys(kodi.language(), self.layer)
        for index, key in enumerate(self.keys):
            self.setProperty("kodeck.key.%d" % index, key)
        self.setProperty("kodeck.layer", entry.LAYERS[(self.layer + 1) % len(entry.LAYERS)])

    def press(self, key):
        self.on_screen = True
        self.text = entry.typed(self.text, key)
        self.getControl(L.KEYBOARD_FIELD).setText(self.text)
        kodi.redraw(self)

    def take(self):
        """Notes what the field has: what it says itself can't be asked for without holding Kodi up (see layout.spot)."""
        self.text = xbmc.getInfoLabel("Control.GetLabel(%d).index(1)" % L.KEYBOARD_FIELD)

    def watch(self):
        """Takes Kodi's own keyboard away again where Enter opened it: whoever typed into the field is done."""
        while not self.over.wait(0.05):
            if xbmc.getCondVisibility("Window.IsActive(virtualkeyboard)"):
                if self.kodis is None:
                    self.kodis = self.text
                if self.by_hand:
                    xbmc.executebuiltin("Dialog.Close(virtualkeyboard,true)")

    def onClick(self, control_id):
        if control_id == L.KEYBOARD_FIELD:  # its text changed
            self.take()
            self.by_hand = self.by_hand or self.kodis is None
        elif 0 <= control_id - L.KEYBOARD_KEYS < len(self.keys):
            self.press(self.keys[control_id - L.KEYBOARD_KEYS])
        elif BAR.get(control_id) == LAYER:
            self.layer = (self.layer + 1) % len(entry.LAYERS)
            self.show_keys()
            kodi.redraw(self)
        elif BAR.get(control_id) == DONE:
            self.finish()
        elif BAR.get(control_id) == CANCEL:
            self.leave()
        elif control_id in BAR:
            self.press(BAR[control_id])

    def onAction(self, action):
        action_id, in_field = action.getId(), self.getFocusId() == L.KEYBOARD_FIELD
        if action_id in kodi.BACK:
            if action.getButtonCode() == BACKSPACE_KEY and self.text and not in_field:
                self.press(entry.DELETE)
            else:
                self.leave()
        elif in_field:
            if action_id in (SELECT, ENTER):  # Kodi's own keyboard has come and gone
                self.take()
                if self.by_hand or action_id == ENTER or self.kodis not in (None, self.text):
                    self.finish()
                self.kodis = None
        elif action_id == ACTION_BACKSPACE:
            self.press(entry.DELETE)
        elif action_id in REMOTE_DIGITS:
            self.press(str(action_id - REMOTE_DIGITS[0]))

    def finish(self):
        self.result = self.text
        if self.on_screen != self.by_hand and kodi.setting_bool(KEYS_ON_SCREEN) != self.on_screen:
            kodi.set_setting(KEYS_ON_SCREEN, "true" if self.on_screen else "false")
        self.leave()

    def leave(self):
        self.over.set()
        self.close()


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
    keyboard.leave()  # Kodi may have closed it
    result = keyboard.result
    del keyboard
    return result
