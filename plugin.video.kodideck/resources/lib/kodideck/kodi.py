"""The few calls into Kodi the add-on makes, in one place."""

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from . import api

ID = "plugin.video.kodideck"
ADDON = xbmcaddon.Addon(ID)
PATH = ADDON.getAddonInfo("path")
VERSION = ADDON.getAddonInfo("version")
USER_AGENT = "Kodideck/" + VERSION
PLAYING = "kodideck.playing"  # home window property: what the plugin just started, for the service


def t(string_id):
    return ADDON.getLocalizedString(string_id)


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
    xbmcgui.Dialog().notification("Kodideck", message, icon, 5000, False)


def temp_dir():
    return xbmcvfs.translatePath("special://temp/kodideck/")


def device_name():
    name = xbmc.getInfoLabel("System.FriendlyName").strip() or "Kodi"
    return name if "kodi" in name.lower() else "Kodi " + name


def home():
    return xbmcgui.Window(10000)


def explain(error):
    if isinstance(error, api.Unreachable):
        return t(30300) % error
    if isinstance(error, api.Unauthorized):
        return t(30302)
    if isinstance(error, api.Forbidden):
        return t(30301)
    return t(30303) % error.message
