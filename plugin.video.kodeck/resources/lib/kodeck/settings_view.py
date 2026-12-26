"""Kodeck's settings page in its window: the rows of settings_page.py as a list of Kodi's, and what a click changes."""

from urllib.parse import urlsplit

import xbmc
import xbmcgui

from . import api, kodi, link, pickers, settings_page
from . import layout as L

DIMMED = "FF6A6B70"  # a setting that has no effect while the one it needs is off


class SettingsView:
    """The part of gui.Window for it."""

    def setting_values(self):
        return kodi.settings([entry["id"] for entry in settings_page.entries() if entry["kind"] != "action"])

    def load_settings(self):
        rows = settings_page.rows(self.setting_values(), kodi.t)
        control = self.getControl(L.SETTINGS)
        control.reset()
        control.addItems([self.setting_item(row) for row in rows])
        self.entries[L.SETTINGS] = rows

    @staticmethod
    def setting_item(row, item=None):
        item = item or xbmcgui.ListItem(offscreen=True)
        dim = "[COLOR %s]%%s[/COLOR]" % DIMMED if row["off"] else "%s"
        item.setLabel(dim % row["label"])
        item.setLabel2(dim % row["value"])
        item.setProperty("help", row["help"])
        # see make_skin.settings_page: set once, "true" or empty
        item.setProperty("heading", "true" if row["kind"] == "heading" else "")
        item.setProperty("toggle", "true" if row["kind"] == "toggle" else "")
        item.setProperty("switch", settings_page.switch_picture(row))
        return item

    def show_settings(self):
        """Shows the settings' values again, row by row, so the focus stays where it is."""
        rows = settings_page.rows(self.setting_values(), kodi.t)
        control = self.getControl(L.SETTINGS)
        for index, row in enumerate(rows):
            if index < control.size():
                self.setting_item(row, control.getListItem(index))
        self.entries[L.SETTINGS] = rows
        self.redraw()

    @staticmethod
    def dropdown_anchor():
        """Where the focused settings row is on the screen, for a dropdown: its value's left edge, its top and height
        (the focused row's highlight, inside the row)."""
        try:
            shown = int(xbmc.getInfoLabel("Container(%d).Position" % L.SETTINGS) or 0)
        except ValueError:
            shown = 0
        width, height = L.SETTINGS_ROW
        return (L.CONTENT_X + width - 28 - L.CHOICE_WIDTH, L.GRID_TOP + shown * height + 6, height - 12)

    def change_setting(self, position):
        """Changes the setting on row `position`: a switch flips, a choice and the address ask, an action runs."""
        rows = self.entries.get(L.SETTINGS) or []
        if not 0 <= position < len(rows) or rows[position]["kind"] == "heading" or rows[position]["off"]:
            return
        entry = next(e for e in settings_page.entries() if e["id"] == rows[position]["id"])
        language = kodi.language()
        value = kodi.setting(entry["id"])
        if entry["kind"] == "toggle":
            kodi.set_setting(entry["id"], settings_page.toggled(value))
        elif entry["kind"] == "choice":
            options = entry["options"]
            chosen = pickers.choose([settings_page.option_text(label, option, kodi.t) for option, label in options],
                                    next((i for i, (option, _) in enumerate(options) if option == value), -1),
                                    self.dropdown_anchor())
            if chosen < 0:
                return
            kodi.set_setting(entry["id"], options[chosen][0])
        elif entry["kind"] == "text":
            address = api.normalize_base(pickers.ask(kodi.t(entry["label"]), value or "https://") or "")
            if not urlsplit(address).netloc:
                return
            kodi.token()  # notes which server gave it, before the address changes
            kodi.set_setting(entry["id"], address)
        elif entry["id"] == "link":
            link.relink()
        else:
            link.unlink()
        before, self.client = self.client, kodi.client()
        if before is not None and before.base != self.client.base:
            self.live_pictures = {}  # another server's recordings have the same numbers
        if kodi.language() != language:
            self.show_language()
        else:
            self.show_settings()
