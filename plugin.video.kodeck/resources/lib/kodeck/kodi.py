"""The few calls into Kodi the add-on makes, in one place."""

import json
import os

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from . import api, fonts, items

ID = "plugin.video.kodeck"
ADDON = xbmcaddon.Addon(ID)
PATH = ADDON.getAddonInfo("path")
VERSION = ADDON.getAddonInfo("version")
USER_AGENT = "Kodeck/" + VERSION
PLAYING = "kodeck.playing"  # home window property: what the plugin just started, for the service
PROXY = "kodeck.proxy"  # home window property: the address of the service's playlists for running recordings


def t(string_id):
    return ADDON.getLocalizedString(string_id)


def recordings_text(count):
    return t(30407) if count == 1 else t(30406) % count


def _settings():
    # a new instance, since one keeps the settings it was created with and the service runs for long
    return xbmcaddon.Addon(ID)


def setting(key):
    return _settings().getSetting(key)


def setting_bool(key):
    return _settings().getSettingBool(key)


def setting_int(key):
    return _settings().getSettingInt(key)


def set_setting(key, value):
    _settings().setSetting(key, value)


def client():
    return api.Client(setting("server_url"), setting("token"), setting_bool("verify_tls"), USER_AGENT)


def log(message, level=xbmc.LOGINFO):
    xbmc.log("[%s] %s" % (ID, message), level)


def notify(message, error=False):
    icon = xbmcgui.NOTIFICATION_ERROR if error else xbmcgui.NOTIFICATION_INFO
    xbmcgui.Dialog().notification("Kodeck", message, icon, 5000, False)


def temp_dir():
    return xbmcvfs.translatePath("special://temp/kodeck/")


def device_name():
    name = xbmc.getInfoLabel("System.FriendlyName").strip() or "Kodi"
    return name if "kodi" in name.lower() else "Kodi " + name


def home():
    return xbmcgui.Window(10000)


class SkinText:
    """The fonts of the active skin that Kodeck's windows name: Kodi draws a character a font lacks as an empty box,
    and cuts a text box's last line where the box ends. Reading the fonts tells which characters to leave out and how
    high whole lines are (see fonts.py)."""

    NAMES = ("font10", "font12", "font13", "font_flag", "font25_title", "font30_title", "font45_title")

    def __init__(self):
        self.named = {}  # font name: (fonts.Font, size, line spacing)
        self.files = []  # the distinct fonts among them
        try:
            self.load()
        except Exception as e:  # an unusual skin or font: Kodeck then guesses (see items.plain)
            log("The skin's fonts can't be read: %s" % e, xbmc.LOGWARNING)
            self.named, self.files = {}, []

    def load(self):
        skin = xbmcvfs.translatePath("special://skin/")
        font_xml = next(path for path in (os.path.join(skin, folder, "Font.xml") for folder in sorted(os.listdir(skin)))
                        if os.path.isfile(path))
        chosen = json.loads(xbmc.executeJSONRPC(json.dumps({
            "jsonrpc": "2.0", "id": 1, "method": "Settings.GetSettingValue", "params": {"setting": "lookandfeel.font"},
        }))).get("result")
        wanted = chosen.get("value") if isinstance(chosen, dict) else None
        with open(font_xml, encoding="utf-8") as f:
            table = fonts.fontset(f.read(), wanted)
        loaded = {}
        for name in self.NAMES:
            # a name the skin doesn't have is drawn in its font13, as Kodi does
            filename, size, spacing = table.get(name) or table["font13"]
            if filename not in loaded:
                path = os.path.join(skin, "fonts", filename)
                if not os.path.isfile(path):
                    path = xbmcvfs.translatePath("special://xbmc/media/Fonts/" + filename)
                with open(path, "rb") as f:
                    loaded[filename] = fonts.Font(f.read())
            self.named[name] = (loaded[filename], size, spacing)
        self.files = list(loaded.values())

    def showable(self, codepoint):
        return all(font.has(codepoint) for font in self.files)

    def size(self, name, default):
        """A font's size in the window's coordinates, `default` when the skin's fonts couldn't be read."""
        return self.named[name][1] if name in self.named else default

    def line_height(self, name):
        """A line's height in a font, in the window's coordinates; None when the skin's fonts couldn't be read."""
        if name not in self.named:
            return None
        font, size, spacing = self.named[name]
        return font.line * size * spacing


TEXT = SkinText()
if TEXT.files:
    items.showable = TEXT.showable


def explain(error):
    if isinstance(error, api.Unreachable):
        return t(30300) % error
    if isinstance(error, api.Unauthorized):
        return t(30302)
    if isinstance(error, api.Forbidden):
        return t(30301)
    return t(30303) % error.message
