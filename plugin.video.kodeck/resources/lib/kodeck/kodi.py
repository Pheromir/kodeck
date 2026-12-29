"""The few calls into Kodi the add-on makes, in one place."""

import json
import os
import threading
import time
import traceback
import uuid
from urllib.parse import unquote

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from . import addresses, api, fonts, items, marks, po, services
from . import layout as L
from .pictures import Pictures

ID = "plugin.video.kodeck"
ADDON = xbmcaddon.Addon(ID)
PATH = ADDON.getAddonInfo("path")
VERSION = ADDON.getAddonInfo("version")
USER_AGENT = "Kodeck/" + VERSION
PLAYING = "kodeck.playing"  # home window property: what the plugin just started, for the service
PLAY_FAILED = "kodeck.failed"  # home window property: the plugin didn't get what is to play; for the player waiting for it
PROXY = "kodeck.proxy"  # home window property: the port the service serves what plays at (see note_service)

# The keys the windows ask for, by Kodi's action ids
BACK = (xbmcgui.ACTION_PREVIOUS_MENU, xbmcgui.ACTION_NAV_BACK)
PLAY = (79, 229)  # the remote's Play and Play/Pause
REDRAW_FRAME = 0.05  # seconds, long enough for Kodi to draw a frame


# The languages Kodeck has texts in: a setting's value, and its strings.po
LANGUAGES = {"en": "resource.language.en_gb", "de": "resource.language.de_de"}
TEXT_PREFIX = "kodeck.t"  # home window properties with the chosen language's texts, for the windows' XML
LANGUAGE_CHECK = 3  # seconds a language is used before the setting is read again
_texts = {"language": None, "strings": {}, "checked": 0.0}
_texts_lock = threading.Lock()


def language():
    """The language Kodeck's texts are in: the setting's, or Kodi's where it is left to Kodi (or one Kodeck lacks
    texts for, which gets English)."""
    chosen = setting("language") or "system"
    if chosen == "system":
        chosen = xbmc.getLanguage(xbmc.ISO_639_1) or "en"
    return chosen if chosen in LANGUAGES else "en"


def texts(force=False):
    """The chosen language's texts, read again once it changed; they also go to the home window, where the windows'
    XML takes them (Kodi's own $ADDON[…] would be in Kodi's language)."""
    with _texts_lock:
        now = time.monotonic()
        if not force and _texts["language"] and now - _texts["checked"] < LANGUAGE_CHECK:
            return _texts["strings"]
        _texts["checked"] = now
        chosen = language()
        if force or chosen != _texts["language"]:
            folder = os.path.join(PATH, "resources", "language")
            strings = po.read(os.path.join(folder, LANGUAGES["en"], "strings.po"))
            if chosen != "en":
                strings.update(po.read(os.path.join(folder, LANGUAGES[chosen], "strings.po")))
            window = home()
            for string_id, text in strings.items():
                window.setProperty("%s%d" % (TEXT_PREFIX, string_id), text)
            _texts["language"], _texts["strings"] = chosen, strings
        return _texts["strings"]


def t(string_id):
    return texts().get(string_id) or ADDON.getLocalizedString(string_id)


def recordings_text(count):
    return t(30407) if count == 1 else t(30406) % count


SERVICES_FOR = 600  # seconds Tapedeck's list of its services is good for: an extension may come, or bring new words
_services = {"base": None, "known": services.Services(), "until": 0.0}


def learn_services(client):
    """Asks Tapedeck for its services where what is known of them is old or another server's: for whoever is about to show
    channels or recordings."""
    now = time.monotonic()
    if _services["base"] != client.base:
        _services.update(base=client.base, known=services.Services(), until=0.0)
    if now < _services["until"]:
        return
    try:
        _services["known"] = services.Services(client.get("/services"))
    except (api.Unauthorized, api.Unreachable):
        return  # what is loaded next fails as well, and says so: they are asked for again with it
    except api.ApiError as e:
        log("Tapedeck lists no services, which one before 0.2.0 doesn't: %s" % e, xbmc.LOGDEBUG)
    _services["until"] = now + SERVICES_FOR


def service_name(login):
    """What a channel's service is called; "" where that isn't known."""
    return t(30423) if services.built_in(login) == "other" else _services["known"].name(login)


def service_mark(login):
    """The local file with the mark of a channel's service; "" where there is no room for one."""
    try:
        return marks.picture(os.path.join(temp_dir(), "pictures"), _services["known"].mark(login))
    except OSError as e:
        log("A service's mark: %s" % e, xbmc.LOGWARNING)
        return ""


def channel_text(login, name):
    """A channel's name with its service's behind it, in grey: many are on several, under the same name."""
    service = service_name(login)
    return "%s[COLOR FF9A9CA3] · %s[/COLOR]" % (name, service) if service else name


def state_text(entry, now):
    """What a running recording's badge says in place of LIVE (see items.state_text), in Kodeck's language."""
    texts()  # looks whether that changed
    return items.state_text(entry, now, t,
                            lambda login, reason: _services["known"].held(login, reason, _texts["language"]))


def _settings():
    # a new instance, since one keeps the settings it was created with and the service runs for long
    return xbmcaddon.Addon(ID)


def setting(key):
    return _settings().getSetting(key)


def settings(keys):
    """Several settings by their key, from one look at them: Kodi reads the add-on's files for each new object."""
    kept = _settings()
    return {key: kept.getSetting(key) for key in keys}


def setting_bool(key):
    return _settings().getSettingBool(key)


def setting_int(key):
    return _settings().getSettingInt(key)


def selected(control_id):
    """Which item a list of the window in front has selected, counted from 0; -1 where there is no such list. Not by
    the list's own getSelectedPosition: see layout.spot."""
    try:
        return max(0, int(xbmc.getInfoLabel("Container(%d).CurrentItem" % control_id)) - 1)
    except ValueError:
        return -1


def when_shown(control_id, limit=0.5):
    """Waits until Kodi shows a control, so that it can take the focus: a property just set shows it with the next
    frame."""
    until = time.monotonic() + limit
    while not xbmc.getCondVisibility("Control.IsVisible(%d)" % control_id) and time.monotonic() < until:
        time.sleep(0.03)


def redraw(window):
    """Has Kodi draw a window again. It does only once it saw something change, which a list's changed item and a label's
    new text are not: they would show with the next key. The clear cover over them (make_skin.REDRAWN), hidden for a frame,
    is."""
    window.setProperty("kodeck.redraw", "1")
    time.sleep(REDRAW_FRAME)
    window.setProperty("kodeck.redraw", "")


def set_setting(key, value):
    _settings().setSetting(key, value)


def token(kept_settings=None):
    """The device's token, for the server that gave it only: none while the settings name another one. It stays kept,
    as the address may be mistyped; linking with the other server replaces it."""
    now = kept_settings or _settings()
    kept, given_by = now.getSetting("token"), now.getSetting("token_server")
    server = api.normalize_base(now.getSetting("server_url"))
    if kept and not given_by:
        # from a Kodeck before 0.3.24, which didn't note the server: it is the one there is
        set_setting("token_server", server)
        return kept
    return kept if api.same_server(given_by, server) else ""


def keep_token(new, server):
    set_setting("token_server", server)
    set_setting("token", new)


def forget_token():
    set_setting("token", "")
    set_setting("token_server", "")


_client = {"settings": None, "client": None, "looked": 0.0}
_client_lock = threading.Lock()


def client(max_age=0.0):
    """The client for the settings there are; the same one until they change, as it keeps its connections. With `max_age`
    for the settings of so many seconds ago: Kodi reads them from its files each time."""
    with _client_lock:
        if _client["client"] is None or time.monotonic() - _client["looked"] >= max_age:
            now = _settings()
            wanted = (now.getSetting("server_url"), token(now), now.getSettingBool("verify_tls"))
            if _client["settings"] != wanted:
                _client.update(settings=wanted, client=api.Client(*wanted, user_agent=USER_AGENT))
            _client["looked"] = time.monotonic()
        return _client["client"]


def unlinked_client():
    """One without the device's token, for linking it anew."""
    return api.Client(setting("server_url"), None, setting_bool("verify_tls"), USER_AGENT)


def secret_file():
    return xbmcvfs.translatePath("special://profile/addon_data/%s/service" % ID)


def note_service(port, secret):
    """Leaves where the service serves what plays for the plugin and the windows. Kodi's remote interface tells what is on
    a window: there is the port only, and the secret the addresses are made with is in a file, beside the settings with the
    token."""
    path = secret_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="ascii") as f:
        f.write("%d %s" % (port, secret))
    home().setProperty(PROXY, str(port))


def service_address(form, history_id, within=0.0):
    """Where the service serves a recording in one of its forms, once it runs `within` seconds; "" while it doesn't."""
    until = time.monotonic() + within
    while True:
        port = home().getProperty(PROXY)
        if port:
            try:
                with open(secret_file(), encoding="ascii") as f:
                    kept_port, secret = f.read().split()
                if kept_port == port:
                    return addresses.address(port, secret, form, history_id)
            except (OSError, ValueError):
                pass  # it is just being written
        if time.monotonic() >= until or xbmc.Monitor().waitForAbort(0.1):
            return ""


def forget_service():
    """What no longer answers must not be asked to play."""
    home().clearProperty(PROXY)
    try:
        os.remove(secret_file())
    except OSError:
        pass


HANDED_OVER = "kodeck.entry"  # home window property: a recording's `/history/{id}`, for who needs it next
HANDED_FOR = 30  # seconds it is good for


def hand_over(entry):
    """Leaves a recording's data for the plugin's play and then the player, which would each ask Tapedeck again."""
    home().setProperty(HANDED_OVER, json.dumps({"at": time.time(), "entry": entry}))


def handed_over(history_id):
    """What was left for this recording just now; None for nothing. It is good once per step."""
    text = home().getProperty(HANDED_OVER)
    home().clearProperty(HANDED_OVER)
    try:
        left = json.loads(text)
        if left["entry"]["id"] == history_id and 0 <= time.time() - left["at"] < HANDED_FOR:
            return left["entry"]
    except (ValueError, KeyError, TypeError):
        pass
    return None


def rpc(method, **params):
    """Kodi's answer to one of its JSON-RPC methods: a dict with `result` or `error`."""
    return json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})))


def stop():
    """Stops what plays. Not by Player.stop: Kodi holds all of Python up until playback has ended, the service with it,
    and may itself wait for a part of the video the service passes on. So this is sent, and not waited for."""
    xbmc.executebuiltin("PlayerControl(Stop)")


def play_pause():
    """Pauses what plays, or goes on; sent like `stop`, as Player.pause waits the same way."""
    xbmc.executebuiltin("PlayerControl(Play)")


def forget_addresses():
    """Takes the pictures out of Kodi's cache whose addresses have the device's token in them, as Kodeck before 0.3.24
    gave them to Kodi (see pictures.py). Only Kodeck's own, which name it."""
    found = rpc("Textures.GetTextures", properties=["url"],
                filter={"field": "url", "operator": "contains", "value": "Authorization=Bearer"}).get("result")
    listed = found.get("textures") or [] if isinstance(found, dict) else []
    mine = [t["textureid"] for t in listed if "User-Agent=Kodeck" in unquote(t.get("url") or "")]
    for texture in mine:
        rpc("Textures.RemoveTexture", textureid=texture)
    if mine:
        log("Took %d pictures out of Kodi's cache whose addresses had the token in them" % len(mine))


def log(message, level=xbmc.LOGINFO):
    xbmc.log("[%s] %s" % (ID, message), level)


def failed(what, error, level=xbmc.LOGERROR):
    """Logs that something failed; an error nobody foresaw with the place it came from, while it is handled."""
    foreseen = isinstance(error, (api.ApiError, api.Unreachable))
    log("%s failed: %s" % (what, error if foreseen else traceback.format_exc()), level)


class Errors:
    """Logs what goes wrong in a thread that has to go on; an error that comes with every look only now and then."""

    EVERY = 30  # seconds before the same one is logged again

    def __init__(self, name):
        self.name, self.logged = name, {}

    def note(self, text=None):
        """`text`, else the error that is being handled."""
        text, now = text or traceback.format_exc(), time.monotonic()
        self.logged = {known: at for known, at in self.logged.items() if now - at < self.EVERY}
        if text not in self.logged:
            self.logged[text] = now
            log("%s: %s" % (self.name, text), xbmc.LOGERROR)


TOAST = "kodeck.toast"  # home window properties: a note Kodeck's windows show for a while; .error, .long, .id
TOAST_FOR = 5.0  # seconds
TOASTING = " | ".join("Window.IsVisible(script-kodeck-%s.xml)" % name for name in ("main", "osd", "theater", "detail"))
own_toasts = False  # whether Kodeck's window is about to open, and shows what is told meanwhile
_toast = {"timer": None}
_toast_lock = threading.Lock()  # any thread may tell something


def notify(message, error=False):
    """Tells something for a few seconds: in Kodeck's own way in its windows, in Kodi's where none of them is there (its
    list view, or its settings dialog)."""
    if not own_toasts and not xbmc.getCondVisibility(TOASTING):
        icon = xbmcgui.NOTIFICATION_ERROR if error else xbmcgui.NOTIFICATION_INFO
        xbmcgui.Dialog().notification("Kodeck", message, icon, int(TOAST_FOR * 1000), False)
        return
    window, number = home(), uuid.uuid4().hex

    def over():
        # the player's service and the window each have their own: one tells nothing of the other's away
        if home().getProperty(TOAST + ".id") == number:
            home().clearProperty(TOAST)
    timer = threading.Timer(TOAST_FOR, over)
    timer.daemon = True
    with _toast_lock:
        window.setProperty(TOAST + ".id", number)
        window.setProperty(TOAST + ".error", "true" if error else "")
        window.setProperty(TOAST + ".long", "true" if len(message) > L.TOAST_SHORT else "")
        window.setProperty(TOAST, message)
        if _toast["timer"] is not None:
            _toast["timer"].cancel()
        _toast["timer"] = timer
        timer.start()


def clear_toast():
    """Takes the note away as Kodeck's window closes: Kodi waits for the add-on's threads."""
    with _toast_lock:
        if _toast["timer"] is not None:
            _toast["timer"].cancel()
            _toast["timer"] = None
            home().clearProperty(TOAST)


def temp_dir():
    return xbmcvfs.translatePath("special://temp/kodeck/")


def pictures():
    """Tapedeck's pictures as local files, for a window or a list of its own (see pictures.py)."""
    return Pictures(os.path.join(temp_dir(), "pictures"), lambda text: log("A picture: %s" % text, xbmc.LOGWARNING))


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
        chosen = rpc("Settings.GetSettingValue", setting="lookandfeel.font").get("result")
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

    def measure(self, name):
        """How wide a text is in a font, in the window's coordinates: `measure(text, bold)`; None when the skin's fonts
        couldn't be read. Kodi draws bold by thickening a glyph, which widens it by a 24th of the font's size."""
        if name not in self.named:
            return None
        font, size, _ = self.named[name]

        def measure(text, bold=False):
            return font.width(text) * size + (len(text) * size / 24.0 if bold else 0.0)
        return measure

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
    """What an error means to the viewer."""
    if isinstance(error, api.Unreachable):
        return t(30300) % error
    if isinstance(error, api.Unauthorized):
        return t(30302)
    if isinstance(error, api.Forbidden):
        return t(30301)
    if isinstance(error, api.ApiError):
        return t(30303) % error.message
    return t(30305)  # an answer that isn't as Tapedeck's are
