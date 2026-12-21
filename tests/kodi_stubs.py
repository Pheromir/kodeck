"""Just enough of Kodi's Python modules to run the add-on outside Kodi, keeping what it did."""

import json
import os
import re
import sys
import tempfile
import threading
import time
import types

PLUGIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin.video.kodeck")


def _strings():
    path = os.path.join(PLUGIN, "resources", "language", "resource.language.en_gb", "strings.po")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    return {int(i): s.replace('\\"', '"') for i, s in re.findall(r'msgctxt "#(\d+)"\nmsgid "((?:[^"\\]|\\.)*)"', text)}


class State:
    """What Kodi holds and what the add-on asked of it, reset per test."""

    def __init__(self):
        self.settings = {"server_url": "", "token": "", "verify_tls": "true", "page_size": "50", "report_progress": "true",
                         "classic_view": "true"}
        self.strings = _strings()
        self.directory = []
        self.ended = []
        self.resolved = []
        self.content = None
        self.builtins = []
        self.notifications = []
        self.oks = []
        self.inputs = []
        self.asked = []  # what Kodeck's keyboard started from
        self.selects = []
        self.rpc = []
        self.rpc_results = {}  # a JSON-RPC method's result, "OK" for others
        self.questions = []
        self.paths = {}  # Kodi's special:// folders, for those a test sets up
        self.answers = []
        self.window_id = 13000
        self.choices = []
        self.conditions = {}
        self.window = {}
        self.log = []
        self.temp = tempfile.mkdtemp(prefix="kodeck-test-")
        self.dialog = None
        self.player = {"time": 0.0, "total": 0.0, "playing": True, "paused": False, "seeks": [], "stops": 0,
                       "subtitles": False}
        self.frame = None  # what RenderCapture hands out: (BGRA bytes, aspect), None for nothing
        self.captures = []


state = State()


def reset():
    global state
    state = State()
    loaded = sys.modules.get("kodeck.kodi")
    if loaded:
        # the texts a test chose stay with the module, a language of another test's settings
        loaded._texts.update(language=None, strings={}, checked=0.0)
    return state


def _module(name, **members):
    module = types.ModuleType(name)
    module.__dict__.update(members)
    sys.modules[name] = module
    return module


class Addon:
    def __init__(self, addon_id=None):
        pass

    def getSetting(self, key):
        return state.settings.get(key, "")

    def getSettingBool(self, key):
        return state.settings.get(key) == "true"

    def getSettingInt(self, key):
        return int(state.settings.get(key) or 0)

    def setSetting(self, key, value):
        state.settings[key] = value

    def getLocalizedString(self, string_id):
        return state.strings.get(string_id, "")

    def getAddonInfo(self, key):
        return {"path": PLUGIN, "version": "0.1.0", "id": "plugin.video.kodeck"}[key]


class InfoTag:
    def __init__(self):
        self.values = {}

    def __getattr__(self, name):
        if not name.startswith("set"):
            raise AttributeError(name)
        return lambda *args: self.values.__setitem__(name[3:].lower(), args[0] if len(args) == 1 else args)


class ListItem:
    def __init__(self, label="", label2="", path="", offscreen=False):
        self.label, self.label2, self.path = label, label2, path
        self.art, self.properties, self.subtitles, self.mime = {}, {}, [], None
        self.tag = InfoTag()

    def getVideoInfoTag(self):
        return self.tag

    def setArt(self, art):
        self.art.update(art)

    def setProperty(self, key, value):
        self.properties[key] = value

    def setMimeType(self, mime):
        self.mime = mime

    def setContentLookup(self, enabled):
        pass

    def setSubtitles(self, paths):
        self.subtitles = paths

    def setLabel(self, label):
        self.label = label

    def setLabel2(self, label):
        self.label2 = label

    def getPath(self):
        return self.path

    def getProperty(self, key):
        return self.properties.get(key, "")


class Dialog:
    def input(self, heading, defaultt="", type=0):
        return state.inputs.pop(0) if state.inputs else ""

    def ok(self, heading, message):
        state.oks.append(message)
        return True

    def yesno(self, heading, message, nolabel="", yeslabel="", autoclose=0):
        state.questions.append(message)
        return state.answers.pop(0) if state.answers else True

    def select(self, heading, labels, autoclose=0, preselect=-1, useDetails=False):
        state.selects.append((labels, preselect))
        return state.choices.pop(0) if state.choices else -1

    def notification(self, heading, message, icon="", time=0, sound=True):
        state.notifications.append(message)


def answer_boxes(test):
    """Kodeck's own boxes for a test: what they said goes to the state, and the answers come from it, as Kodi's do."""
    from kodeck import pickers

    def confirm(heading, text, yes, no):
        state.questions.append(text)
        return state.answers.pop(0) if state.answers else True

    def pick(heading, options, current=-1):
        state.selects.append((options, current))
        return state.choices.pop(0) if state.choices else -1

    def ask(heading, text=""):
        state.asked.append(text)
        return state.inputs.pop(0) if state.inputs else None

    for name, answer in (("tell", lambda heading, text: state.oks.append(text)), ("confirm", confirm), ("pick", pick),
                         ("ask", ask)):
        test.addCleanup(setattr, pickers, name, getattr(pickers, name))
        setattr(pickers, name, answer)


class Window:
    def __init__(self, window_id):
        pass

    def getProperty(self, key):
        return state.window.get(key, "")

    def setProperty(self, key, value):
        state.window[key] = value

    def clearProperty(self, key):
        state.window.pop(key, None)


class Control:
    def __init__(self):
        self.label, self.image, self.visible = "", None, True
        self.items, self.selected, self.percent, self.position = [], 0, 0.0, (0, 0)

    def setLabel(self, label):
        self.label = label

    def setImage(self, image, use_cache=True):
        self.image = image

    def setPercent(self, percent):
        self.percent = percent

    def setHeight(self, height):
        self.height = height

    def setWidth(self, width):
        self.width = width

    def setPosition(self, x, y):
        self.position = (x, y)

    def reset(self):
        self.items, self.selected = [], 0

    def addItems(self, items):
        self.items += list(items)

    def addItem(self, item):
        self.items.append(item)

    def size(self):
        return len(self.items)

    def selectItem(self, position):
        self.selected = position

    def getSelectedPosition(self):
        return self.selected

    def getSelectedItem(self):
        return self.items[self.selected] if 0 <= self.selected < len(self.items) else None

    def getListItem(self, index):
        return self.items[index]

    def removeItem(self, index):
        del self.items[index]
        if self.selected > index or self.selected >= len(self.items):
            self.selected = max(0, self.selected - 1)

    def setVisible(self, visible):
        self.visible = visible


def placed(control, control_id):
    """A control where the windows' XML puts it: the player's chat relies on where its lines are."""
    from kodeck import layout as L
    if L.OSD_CHAT_LINES <= control_id < L.OSD_CHAT_EMOTES:
        control.position = (0, (control_id - L.OSD_CHAT_LINES) * L.CHAT_LINE)
    elif L.OSD_CHAT_EMOTES <= control_id < L.OSD_CHAT_EMOTES + L.CHAT_EMOTE_SLOTS:
        control.width = L.CHAT_EMOTE
    return control


class WindowXMLDialog:
    """Runs `onInit` and waits until the dialog closes itself, or until `state.dialog_timeout`."""

    def __init__(self, *args, **kwargs):
        self.controls = {}
        self.properties = {}
        self.focus = None
        self.closed = threading.Event()
        state.dialog = self

    def getControl(self, control_id):
        return self.controls.setdefault(control_id, placed(Control(), control_id))

    def setFocusId(self, control_id):
        self.focus = control_id

    def getFocusId(self):
        return self.focus

    def setProperty(self, key, value):
        self.properties[key] = value

    def getProperty(self, key):
        return self.properties.get(key, "")

    def close(self):
        self.closed.set()

    def doModal(self):
        self.onInit()
        self.closed.wait(getattr(state, "dialog_timeout", 10))


class WindowXML(WindowXMLDialog):
    pass


class Monitor:
    def abortRequested(self):
        return False

    def waitForAbort(self, timeout=0):
        time.sleep(min(timeout, 0.05))
        return getattr(state, "abort", False)


class Player:
    """Shares what plays across instances, as Kodi's one player does."""

    playing_file = ""

    def __init__(self):
        self.playing = True

    @property
    def time(self):
        return state.player["time"]

    @time.setter
    def time(self, value):
        state.player["time"] = value

    def getPlayingFile(self):
        return self.playing_file

    def getTime(self):
        return state.player["time"]

    def getTotalTime(self):
        return state.player["total"]

    def isPlayingVideo(self):
        return self.playing and state.player["playing"]

    def seekTime(self, secs):
        state.player["time"] = secs
        state.player["seeks"].append(secs)

    def pause(self):
        state.player["paused"] = not state.player["paused"]

    def stop(self):
        state.player["playing"] = False
        state.player["stops"] += 1

    def showSubtitles(self, visible):
        state.player["subtitles"] = visible


class RenderCapture:
    """Hands out `state.frame` at the size asked for, the pixels repeated to fill it."""

    def getAspectRatio(self):
        return state.frame[1] if state.frame else 0.0

    def capture(self, width, height):
        state.captures.append((width, height))
        self.size = width * height * 4

    def getImage(self, msecs=0):
        if not state.frame:
            return bytearray()
        pixels = state.frame[0]
        return bytearray((pixels * (self.size // len(pixels) + 1))[:self.size])


def _builtin(command, wait=False):
    state.builtins.append(command)
    if command == "PlayerControl(Stop)":
        Player().stop()
    elif command == "PlayerControl(Play)":
        Player().pause()


def _rpc(request):
    state.rpc.append(json.loads(request))
    return json.dumps({"result": state.rpc_results.get(state.rpc[-1]["method"], "OK")})


def _translate(path):
    for prefix, folder in state.paths.items():
        if path.startswith(prefix):
            return os.path.join(folder, path[len(prefix):])
    return os.path.join(state.temp, path.replace("special://temp/", ""))


def install():
    _module("xbmcaddon", Addon=Addon)
    _module(
        "xbmc", LOGDEBUG=0, LOGINFO=1, LOGWARNING=2, LOGERROR=3, Monitor=Monitor, Player=Player, RenderCapture=RenderCapture,
        log=lambda message, level=1: state.log.append((level, message)),
        getInfoLabel=lambda label: "LibreELEC" if label == "System.FriendlyName" else "",
        ISO_639_1=0, getLanguage=lambda form=None, region=False: getattr(state, "kodi_language", "en"),
        getCondVisibility=lambda condition: state.conditions.get(condition, False),
        executebuiltin=_builtin,
        executeJSONRPC=_rpc,
    )
    _module(
        "xbmcgui", ListItem=ListItem, Dialog=Dialog, Window=Window, WindowXMLDialog=WindowXMLDialog, WindowXML=WindowXML,
        NOTIFICATION_INFO="info", NOTIFICATION_ERROR="error", ACTION_PREVIOUS_MENU=10, ACTION_NAV_BACK=92,
        ACTION_MOVE_LEFT=1, ACTION_MOVE_RIGHT=2, ACTION_MOVE_UP=3, ACTION_MOVE_DOWN=4,
        getCurrentWindowId=lambda: state.window_id,
    )
    _module(
        "xbmcplugin", SORT_METHOD_UNSORTED=0, SORT_METHOD_LABEL_IGNORE_THE=2,
        addDirectoryItem=lambda handle, url, item, isFolder=False: state.directory.append((url, item, isFolder)),
        endOfDirectory=lambda handle, succeeded=True, updateListing=False, cacheToDisc=True: state.ended.append(succeeded),
        setResolvedUrl=lambda handle, succeeded, item: state.resolved.append((succeeded, item)),
        setContent=lambda handle, content: setattr(state, "content", content),
        addSortMethod=lambda handle, method: None,
    )
    _module("xbmcvfs", translatePath=_translate)
