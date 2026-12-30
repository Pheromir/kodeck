"""Just enough of Kodi's Python modules to run the add-on outside Kodi, keeping what it did."""

import json
import os
import re
import sys
import tempfile
import threading
import time
import types
from xml.etree import ElementTree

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
        self.windows = []  # those opened, the one in front last
        self.kodi_dialog = 9999  # Kodi's own dialog in front (its power menu, say), 9999 for none
        self.folder = ""  # what Kodi's own list in front lists
        self.places = {}  # where a list's selected item is on the screen: {(list, "Position", "Column" or "Row"): it}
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
        # what stays with the module, in Kodi for as long as a window is open: the texts of another test's language, its
        # Tapedeck's services, and that Kodeck's window shows what is told
        loaded._texts.update(language=None, strings={}, checked=0.0)
        loaded._services.update(base=None)
        loaded.own_toasts = False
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
    """Without what Kodi's have too but Kodeck must not use (see layout.spot): setPosition, getSelectedPosition …"""

    def __init__(self):
        self.label = self.text = ""
        self.items, self.selected, self.percent = [], 0, 0.0

    def setText(self, text):
        self.text = text

    def setLabel(self, label):
        self.label = label

    def setPercent(self, percent):
        self.percent = percent

    def setHeight(self, height):
        self.height = height

    def reset(self):
        self.items, self.selected = [], 0

    # Kodi builds a list anew with every item that comes or goes, and selects its first (ControlList::sendLabelBind)
    def addItems(self, items):
        self.items, self.selected = self.items + list(items), 0

    def addItem(self, item):
        self.addItems([item])

    def size(self):
        return len(self.items)

    def selectItem(self, position):
        self.selected = position

    def getListItem(self, index):
        return self.items[index]

    def removeItem(self, index):
        del self.items[index]
        self.selected = 0


class Drawn:
    """What a window's XML makes of its properties: each label and picture that shows, and where it is."""

    def __init__(self, xml, properties):
        path = os.path.join(PLUGIN, "resources", "skins", "default", "1080i", xml)
        self.properties = {key.lower(): value for key, value in properties.items()}
        self.labels, self.images = [], []  # (left, top, width, height, text or path), in the order they are drawn
        for control in _tree(path).find("controls"):
            self.walk(control, 0.0, 0.0, 1.0)

    def value(self, name):
        return str(self.properties.get(name.lower(), ""))

    def holds(self, condition):
        """A condition of the window's own properties; any other (what has focus, say) holds."""
        for alternative in condition.split(" | "):
            if all(self.one(part.strip()) for part in alternative.split(" + ")):
                return True
        return False

    def one(self, part):
        negated, part = part.startswith("!"), part.lstrip("!")
        found = re.match(r"String\.(\w+)\(Window\.Property\(([^)]+)\)(?:,([^)]*))?\)$", part)
        if not found:
            return True
        value, asked = self.value(found.group(2)), (found.group(3) or "").lower()
        return negated != {"IsEmpty": not value, "IsEqual": value.lower() == asked,
                           "Contains": asked in value.lower()}[found.group(1)]

    def text(self, node):
        return re.sub(r"\$INFO\[Window\.Property\(([^)]+)\)\]", lambda m: self.value(m.group(1)), node.text or "") \
            if node is not None else ""

    def walk(self, control, x, y, size):
        if not all(self.holds(v.text) for v in control.findall("visible")):
            return
        number = lambda tag: float(control.findtext(tag) or 0)  # noqa: E731
        left, top = number("left"), number("top")
        shift = [0.0, 0.0]
        for animation in control.findall("animation"):
            if animation.text != "Conditional" or not self.holds(animation.get("condition")):
                continue
            if animation.get("effect") == "slide":
                right, down = animation.get("end").split(",")
                shift = [shift[0] + int(right), shift[1] + int(down)]
            elif animation.get("effect") == "zoom":
                about = [float(n) for n in animation.get("center").split(",")]
                size = float(animation.get("end")) / 100
                left, top = about[0] + (left - about[0]) * size, about[1] + (top - about[1]) * size
        x, y = x + left + shift[0], y + top + shift[1]
        shown = (round(x, 1), round(y, 1), round(number("width") * size, 1), round(number("height") * size, 1))
        if control.get("type") == "group":
            for child in control.findall("control"):
                self.walk(child, x, y, size)
        elif control.get("type") == "label" and self.text(control.find("label")):
            self.labels.append(shown + (self.text(control.find("label")),))
        elif control.get("type") == "image" and self.text(control.find("texture")):
            self.images.append(shown + (self.text(control.find("texture")),))


_trees = {}


def _tree(path):
    if path not in _trees:
        _trees[path] = ElementTree.parse(path).getroot()
    return _trees[path]


def chat_drawn(theater, properties):
    """The chat's lines and the pictures of their emotes and badges as the player shows them, from the lines' left and top: each
    `(left, top, text)` and `(left, top, height, path)`, top to bottom."""
    from kodeck import layout as L
    frame = L.THEATER if theater else L.OVERLAY
    left, top = frame.chat[0] + L.CHAT_LEFT, frame.chat[1] + L.CHAT_TOP
    drawn = Drawn("script-kodeck-%s.xml" % ("theater" if theater else "osd"), dict(properties, **{"kodeck.chat": "1"}))
    texts = {str(value) for key, value in properties.items() if key.startswith("kodeck.chat.line") and value}
    paths = {str(value) for key, value in properties.items()
             if key.startswith(("kodeck.chat.emote", "kodeck.chat.badge")) and not key.endswith(".at") and value}
    return (sorted((label[0] - left, label[1] - top, label[4]) for label in drawn.labels
                   if label[4] in texts and label[3] == L.CHAT_LINE and label[0] == left),
            sorted((image[0] - left, image[1] - top, image[3], image[4]) for image in drawn.images if image[4] in paths))


class WindowXMLDialog:
    """Runs `onInit` and waits until the dialog closes itself, or until `state.dialog_timeout`."""

    def __init__(self, *args, **kwargs):
        self.controls = {}
        self.properties = {}
        self.focus = None
        self.closed = threading.Event()
        state.dialog = self
        state.windows.append(self)

    def getControl(self, control_id):
        return self.controls.setdefault(control_id, Control())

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
        self.still_playing()
        return state.player["time"]

    @staticmethod
    def still_playing():
        if not state.player["playing"]:
            raise RuntimeError("Kodi is not playing any media file")

    def getTotalTime(self):
        return state.player["total"]

    def isPlayingVideo(self):
        return self.playing and state.player["playing"]

    def seekTime(self, secs):
        self.still_playing()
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


def _info_label(label):
    if label == "System.FriendlyName":
        return "LibreELEC"
    if label == "Container.FolderPath":
        return state.folder
    if label == "Player.FinishTime":
        return state.player.get("finish", "")
    in_front = next((window for window in reversed(state.windows) if not window.closed.is_set()), None)
    field = re.match(r"Control\.GetLabel\((\d+)\)\.index\(1\)$", label)
    if field:
        return in_front.getControl(int(field.group(1))).text if in_front else ""
    asked = re.match(r"Container\((\d+)\)\.(CurrentItem|Position|Column|Row)$", label)
    if state.kodi_dialog != 9999 or not asked or in_front is None or int(asked.group(1)) not in in_front.controls:
        return ""  # Kodi answers for what is in front only
    if asked.group(2) == "CurrentItem":
        return str(in_front.controls[int(asked.group(1))].selected + 1)
    return str(state.places.get((int(asked.group(1)), asked.group(2)), 0))


def _rpc(request):
    state.rpc.append(json.loads(request))
    return json.dumps({"result": state.rpc_results.get(state.rpc[-1]["method"], "OK")})


def _translate(path):
    for prefix, folder in state.paths.items():
        if path.startswith(prefix):
            return os.path.join(folder, path[len(prefix):])
    return os.path.join(state.temp, path.replace("special://temp/", "").replace("special://", ""))


def install():
    _module("xbmcaddon", Addon=Addon)
    _module(
        "xbmc", LOGDEBUG=0, LOGINFO=1, LOGWARNING=2, LOGERROR=3, Monitor=Monitor, Player=Player, RenderCapture=RenderCapture,
        log=lambda message, level=1: state.log.append((level, message)),
        getInfoLabel=_info_label,
        ISO_639_1=0, getLanguage=lambda form=None, region=False: getattr(state, "kodi_language", "en"),
        # what a window shows is there at once
        getCondVisibility=lambda condition: state.conditions.get(condition, condition.startswith("Control.IsVisible(")),
        executebuiltin=_builtin,
        executeJSONRPC=_rpc,
    )
    _module(
        "xbmcgui", ListItem=ListItem, Dialog=Dialog, Window=Window, WindowXMLDialog=WindowXMLDialog, WindowXML=WindowXML,
        NOTIFICATION_INFO="info", NOTIFICATION_ERROR="error", ACTION_PREVIOUS_MENU=10, ACTION_NAV_BACK=92,
        ACTION_MOVE_LEFT=1, ACTION_MOVE_RIGHT=2, ACTION_MOVE_UP=3, ACTION_MOVE_DOWN=4,
        getCurrentWindowId=lambda: state.window_id, getCurrentWindowDialogId=lambda: state.kodi_dialog,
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
