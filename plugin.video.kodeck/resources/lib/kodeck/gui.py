"""Kodeck's own window: a sidebar of pages, a home page of rows, grids for the rest, and previews on focused tiles."""

import os
import shutil
import threading
import time
import traceback
import uuid
from contextlib import contextmanager
from urllib.parse import urlsplit

import xbmc
import xbmcgui

from . import api, detail, files, items, kodi, link, pickers, playback, settings_page
from .sheets import Sheets, forget_old
from . import layout as L

PAGES = [
    ("home", 30020), ("live", 30021), ("continue", 30011), ("library", 30012), ("starred", 30013),
    ("channels", 30014), ("search", 30015), ("settings", 30023),
]
NAV = {"channel": "channels"}  # pages without an entry of their own in the sidebar
LATEST = 20  # how many of the newest recordings the home page shows
PREVIEW_DELAY = 0.9  # seconds on a tile before its preview starts, so scrolling past doesn't load sheets
FRAME_SECS = 1.0
SHEET_WAIT = 3.0  # skip a missing preview sheet rather than leave the preview stuck on it
STATES_SECS = 30  # how often running recordings, their states (reconnecting …) and pictures are asked for again
TILES = L.ROW_LISTS + (L.GRID,)
HISTORY_PAGES = ("library", "starred", "channel", "search")
DIMMED = "FF6A6B70"  # a setting that has no effect while the one it needs is off
HINT_AFTER = 0.7  # seconds a page may take before it says that it is on its way
ASLEEP = 60  # seconds the clock went on without the window's threads: the device slept
NETWORK_BACK = 5  # seconds after it woke up before Tapedeck is asked: Wi-Fi takes a moment
ROW_TITLES = (30021, 30011, 30022)  # Home's rows
LISTS = TILES + (L.CHANNELS, L.SETTINGS)  # what keeps its place when a page is loaded again
NO_DIALOG = 9999  # what Kodi answers where no dialog is in front
KODIS_HOME = 10000  # Kodi's home window
AT_HOME = 0.5  # seconds it is in front before this one counts as left


class Left(Exception):
    """The window closed while a page was on its way."""


def entry_key(entry):
    """What tells an entry of a list from the others: a recording's or a setting's id, a channel's login."""
    return entry.get("id") or entry.get("login")


class Window(xbmcgui.WindowXML):
    """Several threads work on what the window lists: Kodi's (keys, clicks), States' and a refresh's. `loading` is the
    lock for all of it: whoever changes the page, `entries`, `rows`, `badged` or a list's items holds it, and reads
    them only once it has it. The previews' thread only reads what has focus."""

    client = None
    pictures = None  # Tapedeck's pictures as local files (see pictures.py)
    ready = False
    closing = None  # set once the window closes: a thread of its own then leaves its controls alone
    played_from = None  # the list that had focus when playback started
    selected = None  # the last known selected item of each list (see position)
    seen_tile = None  # the focused tile as it was last seen (see focused_tile)
    noted_focus = window_id = None
    behind = False  # whether a menu or box is in front
    home_since = None  # when Kodi's home window came in front of this one
    failed = False  # whether the page couldn't be loaded, and says why in place of what it lists
    badged = None  # (list, position) of the focused running recording, whose picture and badge the window draws
    overlay_picture = None  # the picture the window draws over it

    def onInit(self):
        if self.ready:
            # back from playing: Kodi focuses the sidebar again; the positions changed, and the service saves the
            # last one when playback stops
            if self.played_from:
                self.setFocusId(self.played_from)
                self.played_from = None
            threading.Thread(target=self.refresh, args=(1.5,), daemon=True).start()
            return
        self.ready = True
        self.window_id = xbmcgui.getCurrentWindowId()  # this window, active as it opens
        self.closing = threading.Event()
        # a page is loaded from Kodi's thread (a click) and, after playback, from a thread of its own: one at a time
        self.loading = threading.RLock()
        self.entries = {}
        self.selected = {}
        self.live_pictures = {}  # a running recording's id: its latest picture, a local file (see States)
        self.rows = []
        self.page, self.query, self.more = None, {}, None
        self.getControl(L.SIDEBAR_LIST).addItems([self.page_item(page, string_id) for page, string_id in PAGES])
        self.pictures = kodi.pictures()
        self.preview = Preview(self)
        self.preview.start()
        self.states = States(self)
        self.states.start()
        self.open_page("home")

    def show_language(self):
        """Shows the window in the language just chosen in the settings, without leaving the page."""
        kodi.texts(force=True)
        sidebar = self.getControl(L.SIDEBAR_LIST)
        for index, (_, string_id) in enumerate(PAGES):
            sidebar.getListItem(index).setLabel(kodi.t(string_id))
        threading.Thread(target=self.refresh, daemon=True).start()

    def page_item(self, page, string_id):
        item = xbmcgui.ListItem(kodi.t(string_id), offscreen=True)
        item.setArt({"icon": "kodeck-icon-%s.png" % page})
        item.setProperty("page", page)
        return item

    # -- pages

    def open_page(self, page, **query):
        if page == "search":
            text = (pickers.ask(kodi.t(30017)) or "").strip()
            if not text:
                return
            query = {"q": text}
        self.setProperty("kodeck.preview", "")
        self.setProperty("kodeck.page", page)
        kodi.home().setProperty("kodeck.nav", NAV.get(page, page))  # for the sidebar's layout (see make_skin.ringed)
        self.setProperty("kodeck.empty", "")
        with self.loading:
            self.badged = self.seen_tile = None
            self.setProperty("kodeck.focuslive", "")
            self.setProperty("kodeck.focusstate", "")
            self.page, self.query, self.more = page, query, None
            try:
                self.load()
            except Left:
                return
            except (api.ApiError, api.Unreachable) as e:
                kodi.log("Loading %s failed: %s" % (page, e), xbmc.LOGERROR)
                if page not in ("home", "channels", "settings"):
                    self.fill(L.GRID, [])  # the tiles of the page before this one
                self.failed = True
                self.setProperty("kodeck.empty", kodi.explain(e))
        self.focus_content()

    def left(self):
        return self.closing is not None and self.closing.is_set() or xbmc.Monitor().abortRequested()

    def refresh(self, delay=0):
        """Loads the page again behind what it shows; what is selected and has the focus then keeps both, also where
        the viewer moved while it was loaded."""
        if self.closing is not None and self.closing.wait(delay) or self.left():
            return
        try:
            with self.loading:
                self.load(len(self.entries.get(L.GRID) or []), again=True)
        except Left:
            pass
        except (api.ApiError, api.Unreachable) as e:
            kodi.log("Refreshing %s failed: %s" % (self.page, e), xbmc.LOGWARNING)

    def load(self, listed=0, again=False):
        """Loads the page; `again` where it shows already, a grid of the history then with the `listed` tiles it had,
        more than its first page. Each page's `ask_…` asks Tapedeck, and returns what shows the answer."""
        self.pictures.drop()
        self.listed = listed
        self.setProperty("kodeck.title", self.title())
        ask = {
            "home": self.ask_home, "live": self.ask_live, "continue": self.ask_continue,
            "library": self.ask_history, "starred": self.ask_history, "channel": self.ask_history,
            "search": self.ask_history, "channels": self.ask_channels, "settings": lambda: self.load_settings,
        }[self.page]
        if again:
            show = self.fetch(ask)
        else:
            with self.hint():
                show = self.fetch(ask)
        if self.left():
            raise Left  # while its entries came
        with self.keeping_place(*(LISTS if again else ())):
            self.setProperty("kodeck.empty", "")
            show()
        self.failed = False

    def fetch(self, ask):
        """What `ask` returns, the device linked anew first where Tapedeck turned it away."""
        try:
            return ask()
        except api.Unauthorized as e:
            client = link.again(e)
            if client is None:
                raise
            self.client = client
            return ask()

    @contextmanager
    def hint(self):
        """Says that the page is on its way, where that takes a moment (Tapedeck out of reach, say)."""
        lock, over = threading.Lock(), []

        def tell():
            with lock:
                if not over:
                    self.setProperty("kodeck.empty", kodi.t(30027))
        timer = threading.Timer(HINT_AFTER, tell)
        timer.daemon = True
        timer.start()
        try:
            yield
        finally:
            timer.cancel()
            with lock:
                over.append(True)

    @contextmanager
    def keeping_place(self, *lists):
        """For changes to what `lists` list. Kodi builds a list anew with every item that comes or goes, its first one
        selected, and hides a row without tiles, which takes the focus from it. So the entry that was selected is again
        afterwards (or the one in its place), and the list has the focus if it had."""
        places, focus = {control_id: self.place(control_id) for control_id in lists}, self.focused()
        yield
        for control_id, (index, key) in places.items():
            keys = [entry_key(entry) for entry in self.entries.get(control_id) or []]
            index = keys.index(key) if key and key in keys else min(index, len(keys) - 1)
            self.selected[control_id] = max(0, index)
            if index > 0:
                self.getControl(control_id).selectItem(index)
        if focus in lists:
            self.focus_list(focus)

    def place(self, control_id):
        """Which item of a list is selected, and which entry that is."""
        index, entries = self.position(control_id), self.entries.get(control_id) or []
        return index, entry_key(entries[index]) if 0 <= index < len(entries) else None

    def title(self):
        if self.page == "channel":
            return self.query["name"]
        if self.page == "search":
            return kodi.t(30018) % self.query["q"]
        return kodi.t(dict(PAGES)[self.page])

    def ask_home(self):
        running, others = self.client.get("/recordings"), self.ask_rows()
        return lambda: self.show_home([items.from_recording(r) for r in running], *others)

    def ask_rows(self):
        """What Home's other rows list: what the viewer was watching, and the newest."""
        return self.client.get("/continue"), self.client.get("/history", status="done", limit=LATEST)

    def show_home(self, *rows):
        listed = dict(zip(L.ROW_LISTS, rows))
        self.rows = [row for row in L.ROW_LISTS if listed[row]]
        for row, group, header, string_id in zip(L.ROW_LISTS, L.ROW_GROUPS, L.ROW_HEADERS, ROW_TITLES):
            self.getControl(header).setLabel(kodi.t(string_id))
            if listed[row]:
                self.setProperty("kodeck.at.%d" % group, L.spot(0, L.row_y(self.rows.index(row))))
                self.fill(row, listed[row])
        gone = [row for row in L.ROW_LISTS if not listed[row]]
        if self.rows and self.focused() in gone:
            self.setFocusId(self.rows[0])  # before its row goes: Kodi would open the sidebar
        for row in gone:
            self.fill(row, [])
        if not self.rows:
            self.setProperty("kodeck.empty", kodi.t(30024))

    def show_grid(self, entries, empty):
        self.fill(L.GRID, entries)
        self.setProperty("kodeck.empty", "" if entries else empty)

    def ask_live(self):
        entries = [items.from_recording(r) for r in self.client.get("/recordings")]
        return lambda: self.show_grid(entries, kodi.t(30025))

    def ask_continue(self):
        entries = self.client.get("/continue")
        return lambda: self.show_grid(entries, kodi.t(30024))

    def history_filter(self):
        """What the page asks the history for, and what it says when there is none."""
        if self.page == "starred":
            return {"starred": "true"}, kodi.t(30024)
        if self.page == "channel":
            return {"login": self.query["login"]}, kodi.t(30024)
        if self.page == "search":
            return {"q": self.query["q"]}, kodi.t(30026) % self.query["q"]
        return {}, kodi.t(30024)

    def ask_history(self):
        filters, empty = self.history_filter()
        entries, more = self.history_page(filters)
        while more and len(entries) < self.listed:
            found, more = self.history_page(filters, more)
            entries += found

        def show():
            self.more = more
            self.show_grid(entries, empty)
        return show

    def history_page(self, filters, before=None):
        """A page of the history: its entries, and the `before` of the next one."""
        limit = kodi.setting_int("page_size") or 50
        entries = self.client.get("/history", status="done,recording", limit=limit, before=before, **filters)
        return entries, items.next_before(entries, limit)

    def load_more(self):
        entries, self.more = self.history_page(self.history_filter()[0], self.more)
        now = int(time.time())
        with self.keeping_place(L.GRID):
            self.entries[L.GRID] += entries
            self.getControl(L.GRID).addItems([self.tile(entry, now) for entry in entries])

    def ask_channels(self):
        channels = items.channels(self.client.get("/channels"), self.client.get("/unscheduled"))
        return lambda: self.show_channels(channels)

    def show_channels(self, channels):
        control = self.getControl(L.CHANNELS)
        control.reset()
        listed = []
        for channel in channels:
            item = xbmcgui.ListItem(channel["name"], kodi.recordings_text(channel["recordings"]), offscreen=True)
            address = items.picture(self.client, channel["picture"])
            if address:
                self.pictures.show(self.client, address, lambda path, item=item: item.setArt({"thumb": path}))
            listed.append(item)
        control.addItems(listed)
        self.entries[L.CHANNELS] = channels
        self.setProperty("kodeck.empty", "" if channels else kodi.t(30024))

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

    def redraw(self):
        """After a setting changed, and a menu's end, whose last faint picture stays else."""
        kodi.redraw(self)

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

    def fill(self, control_id, entries):
        now = int(time.time())
        self.seen_tile = None
        if self.badged and self.badged[0] == control_id:
            self.badged = None  # the tile it was drawn over is gone; the next look at the focus puts it back
        control = self.getControl(control_id)
        control.reset()
        control.addItems([self.tile(entry, now) for entry in entries])
        self.entries[control_id] = list(entries)

    def tile(self, entry, now):
        shown = items.describe(entry, kodi.t, now)
        item = xbmcgui.ListItem(shown["title"], items.tile_details(entry), offscreen=True)
        self.show_picture(item, entry, now)
        if shown["live"]:
            self.badge(item, entry, now)
        else:
            item.setProperty("length", items.length_text(shown["duration"]))
        tag = item.getVideoInfoTag()
        tag.setDuration(shown["duration"])
        if shown["resume"]:
            tag.setResumePoint(*shown["resume"])
        return item

    def show_picture(self, item, entry, now):
        """A tile's picture: a running recording's latest where States has it, else once it is here."""
        history_id = entry["id"]
        live = items.is_live(entry)
        if live and self.live_pictures.get(history_id):
            item.setArt({"thumb": self.live_pictures[history_id]})
            return

        def put(path):
            if not live or not self.live_pictures.get(history_id):
                item.setArt({"thumb": path})
        path, version = items.thumbnail_path(entry, now)
        self.pictures.show(self.client, self.client.url(path, v=version), put, live=live)

    @staticmethod
    def badge(item, entry, now):
        """LIVE, or the state Tapedeck's web app shows in its place (Reconnecting · 4:12, Private show …)."""
        state = items.state_text(entry, now, kodi.t)
        item.setProperty("state", state or "")
        item.setProperty("statesize", str(items.state_width(state)) if state else "")
        item.setProperty("live", "" if state else "true")

    def update_states(self, recordings=None, pictures=None):
        """Counts the badges down; with `recordings` (a fresh `/recordings`), takes their states over first, and
        with `pictures` (an id's latest picture) shows those. The focused running recording is the window's to draw
        (see follow_focus): a list item that changes is drawn anew, and its scrolling title would start over."""
        fresh = {r["history_id"]: r for r in recordings or []}
        pictures = pictures or {}
        now = int(time.time())
        with self.loading:
            for control_id in self.visible_tiles():
                control = self.getControl(control_id)
                for index, entry in enumerate(self.entries.get(control_id) or []):
                    if not items.is_live(entry) or index >= control.size():
                        continue
                    if entry["id"] in fresh:
                        items.update_live(entry, fresh[entry["id"]])
                    if (control_id, index) == self.badged:
                        continue
                    item = control.getListItem(index)
                    if entry["id"] in pictures:
                        item.setArt({"thumb": pictures[entry["id"]]})
                    if entry["id"] in fresh or items.counts_down(entry):
                        self.badge(item, entry, now)
            self.follow_focus(now)

    def follow_focus(self, now):
        """The focused tile, while it is a running recording's, is the window's to draw: its latest picture and its
        badge go over it, so that nothing of the tile changes while it has focus. The tile it left gets them back."""
        tile = self.focused_tile()
        entry = tile and tile["entry"]
        live = bool(entry) and items.is_live(entry)
        key = (tile["list"], tile["index"]) if live else None
        if key != self.badged and self.badged:
            self.restore(self.badged, now)
        if not live:
            self.badged = None
            self.setProperty("kodeck.focusstate", "")
            self.setProperty("kodeck.focuslive", "")
            return
        if key != self.badged:
            item = self.getControl(key[0]).getListItem(key[1])
            item.setProperty("statesize", "")
            item.setProperty("live", "")
            inset = L.RING + L.BADGE_INSET
            self.setProperty("kodeck.at.badge", L.spot(tile["x"] + inset, tile["y"] + inset))
            self.badged, self.overlay_picture = key, None
        state = items.state_text(entry, now, kodi.t)
        self.setProperty("kodeck.focusstate", state or "")
        self.setProperty("kodeck.focusstatesize", str(items.state_width(state)) if state else "")
        self.setProperty("kodeck.focuslive", "" if state else "true")
        picture = self.live_pictures.get(entry["id"])
        # the preview's thread clears the clip whenever the focus moves: put it back
        if picture and (picture != self.overlay_picture or self.getProperty("kodeck.preview") != str(tile["clip"])):
            self.show_frame(tile, picture)
            self.overlay_picture = picture

    def restore(self, key, now):
        """Gives a tile the window drew over its own badge and latest picture back."""
        control_id, index = key
        entries = self.entries.get(control_id) or []
        if index >= len(entries) or index >= self.getControl(control_id).size():
            return
        item = self.getControl(control_id).getListItem(index)
        self.badge(item, entries[index], now)
        picture = self.live_pictures.get(entries[index]["id"])
        if picture:
            item.setArt({"thumb": picture})

    def sync_history(self, recordings):
        """A running recording missing from /recordings may now have an MP4. Ask just for those entries,
        outside the lock: a library may have many pages, or the viewer may leave while we wait."""
        running = {r["history_id"] for r in recordings}
        with self.loading:
            if self.page not in HISTORY_PAGES:
                return False
            client, entries = self.client, self.entries.get(L.GRID)
            missing = [e["id"] for e in entries or [] if items.is_live(e) and e["id"] not in running]
        changed = {}
        for history_id in missing:
            if self.left() or self.client is not client or self.entries.get(L.GRID) is not entries:
                return False
            try:
                entry = client.get("/history/%d" % history_id)
            except api.ApiError as e:
                if e.status == 404:
                    return True  # removed: the next page may have to move up
                kodi.log("Updating recording %d: %s" % (history_id, e), xbmc.LOGWARNING)
                continue
            except api.Unreachable:
                break  # leave the remaining entries alone until the next look
            if entry and entry["id"] == history_id and not items.is_live(entry):
                changed[history_id] = entry
        with self.loading:
            if (changed and not self.left() and self.client is client and self.entries.get(L.GRID) is entries
                    and self.page in HISTORY_PAGES):
                with self.keeping_place(L.GRID):
                    self.fill(L.GRID, [changed.get(e["id"], e) for e in entries])
        return False

    def sync_running(self, recordings):
        """Takes recordings that started into the list of running ones (Home's first row, the Now page) and leaves
        those that ended out, item by item. True when the page has to be loaded anew: Home's first row comes or goes, or
        the page couldn't be loaded before."""
        if self.page in HISTORY_PAGES:
            return self.sync_history(recordings)
        with self.loading:
            control_id = {"home": L.ROW_LISTS[0], "live": L.GRID}.get(self.page)
            if control_id is None or self.left():
                return False
            entries = self.entries.setdefault(control_id, [])
            if self.failed or self.page == "home" and bool(entries) != bool(recordings):
                return True
            running, known = {r["history_id"] for r in recordings}, {e["id"] for e in entries}
            ended = [index for index, entry in enumerate(entries) if entry["id"] not in running]
            begun = [items.from_recording(r) for r in recordings if r["history_id"] not in known]
            if not ended and not begun:
                return False
            control, now = self.getControl(control_id), int(time.time())
            with self.keeping_place(control_id):
                for index in reversed(ended):
                    control.removeItem(index)
                    del entries[index]
                if begun:
                    entries += begun
                    control.addItems([self.tile(entry, now) for entry in begun])
                if ended:
                    self.seen_tile = None
                    if self.badged and self.badged[0] == control_id:
                        self.badged = None  # positions moved; the next look at the focus finds it again
                if self.page == "live":
                    self.setProperty("kodeck.empty", "" if entries else kodi.t(30025))
        return False

    def sync_home(self, continued, latest):
        """Takes what came to Home's other rows, or left them, into them: a recording that was saved just now, say. A
        row that lists the same isn't touched. True when the page has to be loaded anew, as a row comes or goes."""
        with self.loading:
            if self.page != "home" or self.left():
                return False
            fresh = dict(zip(L.ROW_LISTS[1:], (continued, latest)))
            if any(bool(entries) != bool(self.entries.get(row)) for row, entries in fresh.items()):
                return True
            for row, entries in fresh.items():
                if entries != self.entries[row]:  # the position may have changed on another device
                    with self.keeping_place(row):
                        self.fill(row, entries)
        return False

    def visible_tiles(self):
        """Other pages keep their lists, but need neither countdowns nor new pictures."""
        if self.page == "home":
            return L.ROW_LISTS
        return () if self.page in (None, "channels", "settings") else (L.GRID,)

    def watches_running(self):
        """Whether running recordings are shown, or may come: Home and the Now page list them as they start."""
        return self.page in ("home", "live") or self.shows_running()

    def shows_running(self):
        return any(items.is_live(e) for control_id in self.visible_tiles() for e in self.entries.get(control_id) or [])

    # -- focus and keys

    def focus_content(self):
        if self.getProperty("kodeck.empty"):
            target = L.SIDEBAR_LIST  # a message, and nothing to select
        elif self.page == "home" and self.rows:
            target = self.rows[0]
        elif self.page == "channels" and self.getControl(L.CHANNELS).size():
            target = L.CHANNELS
        elif self.page == "settings":
            control = self.getControl(L.SETTINGS)
            rows = self.entries.get(L.SETTINGS) or []
            control.selectItem(settings_page.step_past_headings(rows, max(0, self.position(L.SETTINGS)), 1))
            target = L.SETTINGS
        elif self.page not in ("home", "channels") and self.getControl(L.GRID).size():
            target = L.GRID
        else:
            target = L.SIDEBAR_LIST
        # Kodi gives no focus to what it doesn't show yet: a page just opened takes a frame
        kodi.when_shown(target)
        self.setFocusId(target)

    def focus_list(self, control_id):
        """Gives a list the focus, or what the page has in its place where it is empty by now."""
        if self.getControl(control_id).size():
            kodi.when_shown(control_id)
            self.setFocusId(control_id)
        else:
            self.focus_content()

    def focused(self):
        """What has the focus; None where nothing has, which Kodi tells with an error."""
        try:
            return self.getFocusId()
        except RuntimeError:
            return None

    def position(self, control_id):
        """Which item of a list is selected, -1 where it has none (see layout.spot for why the list isn't asked). Kodi
        answers for the window in front only: while that is another, what it last was."""
        if not self.getControl(control_id).size():
            return -1
        found = kodi.selected(control_id)
        if found >= 0:
            self.selected[control_id] = found
        return self.selected.get(control_id, 0)

    def focused_entry(self):
        focus = self.getFocusId()
        if focus not in TILES:
            return None
        position = self.position(focus)
        entries = self.entries.get(focus) or []
        return entries[position] if 0 <= position < len(entries) else None

    def onAction(self, action):
        action_id, focus = action.getId(), self.getFocusId()
        if action_id in kodi.BACK:
            if focus == L.SIDEBAR_LIST:
                self.close()
            else:
                self.setFocusId(L.SIDEBAR_LIST)
        elif action_id == xbmcgui.ACTION_MOVE_RIGHT and focus == L.SIDEBAR_LIST:
            self.focus_content()
        elif action_id in (xbmcgui.ACTION_MOVE_UP, xbmcgui.ACTION_MOVE_DOWN) and focus == L.SETTINGS:
            # a group's heading is no setting: the focus passes it
            step = -1 if action_id == xbmcgui.ACTION_MOVE_UP else 1
            before = self.position(L.SETTINGS)
            position = settings_page.step_past_headings(self.entries.get(L.SETTINGS) or [], before, step)
            if position != before:
                self.getControl(L.SETTINGS).selectItem(position)
        elif action_id in (xbmcgui.ACTION_MOVE_UP, xbmcgui.ACTION_MOVE_DOWN) and focus in self.rows:
            step = -1 if action_id == xbmcgui.ACTION_MOVE_UP else 1
            index = self.rows.index(focus) + step
            if 0 <= index < len(self.rows):
                self.setFocusId(self.rows[index])
        elif action_id in kodi.PLAY and self.focused_entry():
            entry = self.focused_entry()
            resume = items.resume(entry, int(time.time()))
            self.play(entry, resume[0] if resume else None)
        elif focus == L.GRID and self.more and action_id == xbmcgui.ACTION_MOVE_DOWN:
            if self.position(L.GRID) >= len(self.entries[L.GRID]) - 2 * L.GRID_COLUMNS:
                try:
                    with self.loading:
                        self.fetch(self.load_more)
                except (api.ApiError, api.Unreachable) as e:
                    # what is listed stays; the next step down asks again
                    kodi.log("Loading more of %s failed: %s" % (self.page, e), xbmc.LOGWARNING)
                    kodi.notify(kodi.explain(e), error=True)

    def onClick(self, control_id):
        if control_id == L.SIDEBAR_LIST:
            self.open_page(PAGES[self.position(L.SIDEBAR_LIST)][0])
        elif control_id in TILES:
            entry = self.focused_entry()
            if entry:
                self.open_detail(entry)
        elif control_id == L.CHANNELS:
            channel = self.entries[L.CHANNELS][self.position(L.CHANNELS)]
            self.open_page("channel", login=channel["login"], name=channel["name"])
        elif control_id == L.SETTINGS:
            self.change_setting(self.position(L.SETTINGS))

    def open_detail(self, entry):
        try:
            full = self.client.get("/history/%d" % entry["id"])
        except (api.ApiError, api.Unreachable) as e:
            kodi.notify(kodi.explain(e), error=True)
            return
        playback.prepare(full)
        start, changed, full = detail.show(self.client, full, self.pictures)
        if start is not None:
            self.play(full, start, True)
        elif changed:
            # out of Continue watching, its tile's progress gone or full: the page anew, the focus where it was
            threading.Thread(target=self.refresh, daemon=True).start()

    def play(self, entry, start, whole=False):
        """Plays `entry` from `start`; `whole` where it is the recording's `/history/{id}`, with all the player shows."""
        try:
            self.fetch(lambda: playback.check(self.client, entry))
        except (api.ApiError, api.Unreachable) as e:
            kodi.log("Recording %d can't be played: %s" % (entry["id"], e), xbmc.LOGWARNING)
            pickers.tell(kodi.t(30218), kodi.explain(e))
            return
        if whole:
            kodi.hand_over(entry)
        self.setProperty("kodeck.preview", "")
        self.played_from = self.getFocusId()
        playback.start(entry, start)

    # -- the focused tile's preview

    def in_front(self):
        """Whether nothing is in front of this window: a menu or box, another window."""
        return xbmcgui.getCurrentWindowDialogId() == NO_DIALOG and self.window_id in (None, xbmcgui.getCurrentWindowId())

    def left_behind(self):
        """Whether the viewer went to Kodi's home window, with the Home key, say. Kodi then forgets the way back to this
        one, which would go on behind it for as long as Kodi runs, and ask Tapedeck: one more with each time."""
        if xbmcgui.getCurrentWindowId() != KODIS_HOME:
            self.home_since = None
            return False
        self.home_since = self.home_since or time.monotonic()
        return time.monotonic() - self.home_since >= AT_HOME

    def focused_tile(self):
        """Where the focused tile is and what it shows, for its preview; None while no recording's tile has focus. Kodi
        answers where a list's selected item is for what is in front only: behind a menu the tile is what it was."""
        if xbmc.getCondVisibility("Player.HasVideo"):
            return None
        if not self.in_front():
            self.behind = True
        else:
            if self.behind:
                self.behind = False
                self.redraw()
            focus = self.getFocusId()
            if self.noted_focus != focus:
                self.noted_focus = focus
                kodi.home().setProperty("kodeck.focus", str(focus))  # which list keeps its ring behind a menu
            entry = self.focused_entry()
            if entry and focus in self.rows:
                # where the focused tile is among the visible ones; the row scrolls only at its edges
                self.see(focus, entry, L.PREVIEW_ROW, "Position")
            elif entry and focus == L.GRID:
                self.see(focus, entry, L.PREVIEW_GRID, "Column", "Row")
            else:
                self.seen_tile = None
        return self.seen_tile

    def see(self, focus, entry, clip, *asked):
        """Notes where the focused tile is."""
        places = [xbmc.getInfoLabel("Container(%d).%s" % (focus, name)) for name in asked]
        if not all(places):
            return  # a menu opened just now
        if clip == L.PREVIEW_ROW:
            x, y = L.CONTENT_X + int(places[0]) * L.ROW_ITEM_WIDTH, L.row_y(self.rows.index(focus)) + L.ROW_HEADER
        else:
            x, y = L.grid_position(int(places[0]), int(places[1]))
        self.seen_tile = {"clip": clip, "x": x - L.RING, "y": y - L.RING, "entry": entry, "list": focus,
                          "index": self.selected.get(focus, 0)}

    def show_frame(self, tile, path):
        """Shows a frame (a picture of its own, see sheets.py) over the focused tile."""
        self.setProperty("kodeck.frame", path)
        if self.getProperty("kodeck.preview") != str(tile["clip"]):
            self.setProperty("kodeck.at.tile", L.spot(tile["x"], tile["y"]))
            self.setProperty("kodeck.preview", str(tile["clip"]))


class Preview(threading.Thread):
    """Goes through the focused tile's frames once it has stayed focused for a moment; and as it looks at the window all
    the time, it also closes one that was left for good."""

    def __init__(self, window):
        super().__init__(daemon=True)
        self.window = window
        self.stopped = threading.Event()
        self.requested = None

    def run(self):
        monitor = xbmc.Monitor()
        sheets = Sheets(os.path.join(kodi.temp_dir(), "previews"))
        sheets.start()
        shown, frames, index, next_at = None, [], 0, 0.0
        while not self.stopped.wait(0.1) and not monitor.abortRequested():
            if self.window.left_behind():
                self.window.close()
                break
            if xbmc.getCondVisibility("Player.HasVideo"):
                # the player is in front: no tile to preview, and no need to ask Kodi ten times a second. Its frames
                # go too: with no tile focused afterwards, nothing would be new, and they would be shown for no tile
                if self.requested is not None:
                    sheets.cancel()
                    self.requested = None
                shown, frames = None, []
                self.stopped.wait(1.0)
                continue
            try:
                tile = self.window.focused_tile()
            except (RuntimeError, ValueError):
                continue
            try:
                shown, frames, index, next_at = self.step(sheets, tile, shown, frames, index, next_at)
            except Exception:  # whatever went wrong with one tile: the next still gets its preview
                kodi.log("Preview: %s" % traceback.format_exc(), xbmc.LOGERROR)
                shown, frames = None, []
        sheets.stop()

    def step(self, sheets, tile, shown, frames, index, next_at):
        """One look at the focused tile: its frames once it is new, else its next frame when it is time."""
        key = tile and (tile["clip"], tile["entry"]["id"], tile["x"], tile["y"],
                        tile["entry"].get("previews_at"), tile["entry"].get("previews"))
        now = time.monotonic()
        if key != shown:
            self.window.setProperty("kodeck.preview", "")
            frames = items.preview_frames(tile["entry"], int(time.time())) if tile else []
            if self.requested is not None:
                sheets.cancel()
                self.requested = None
            return key, frames, 0, now + PREVIEW_DELAY
        if tile is None or not frames or now < next_at:
            return shown, frames, index, next_at
        frame = frames[index % len(frames)]
        sheet = items.frame_cell(frame)[0]
        if self.requested != sheet:
            # Only once the focus has settled. Fetch at most one more sheet ahead.
            order = items.sheet_order(frames[index % len(frames):])
            sheets.want(self.window.client, tile["entry"], order[:2])
            self.requested = sheet
            self.wait_until = now + SHEET_WAIT
        # a frame waits for its sheet, and the next one comes a full second after it
        if sheets.ready(tile["entry"], sheet):
            path = sheets.frame_path(tile["entry"], frame)
            if path:
                self.window.show_frame(tile, path)
                return shown, frames, index + 1, now + FRAME_SECS
        elif now < self.wait_until:
            return shown, frames, index, next_at
        # A failed sheet gets another chance the next time this tile gets the focus.
        return shown, [f for f in frames if items.frame_cell(f)[0] != sheet], 0, now


class States(threading.Thread):
    """Keeps the running recordings current while any is shown, or may come, and nothing plays: their countdowns every
    second; every STATES_SECS which run (one that started comes in, one that ended goes), what Home's other rows list by
    now, and the running ones' states and latest pictures, which Tapedeck makes anew every 30 s. The pictures are fetched
    to local files, which Kodi shows at once, where a new address would leave the tile empty until its picture
    arrived."""

    def __init__(self, window):
        super().__init__(daemon=True)
        self.window = window
        self.stopped = threading.Event()
        # its own, as the next window may open before this one's last look has ended and taken its pictures away
        self.folder = os.path.join(kodi.temp_dir(), "live", uuid.uuid4().hex)
        self.fetched = 0
        self.replaced = []  # pictures shown until the tiles took their successors
        self.looked_at = time.time()

    def run(self):
        forget_old(os.path.dirname(self.folder))
        os.makedirs(self.folder, exist_ok=True)
        asked = ticked = time.monotonic()
        # the focused tile follows the focus quickly; the countdowns move once a second
        monitor = xbmc.Monitor()
        while not self.stopped.wait(0.2) and not monitor.abortRequested():
            now = time.monotonic()
            try:
                self.look_after_sleep()
                if xbmc.getCondVisibility("Player.HasVideo") or not self.window.watches_running():
                    continue
                if now - ticked < 1.0:
                    with self.window.loading:
                        self.window.follow_focus(int(time.time()))
                    continue
                ticked = now
                recordings, pictures = None, None
                if now - asked >= STATES_SECS:
                    asked = now
                    client, page = self.window.client, self.window.page
                    answer = self.ask()
                    if client is not self.window.client or page != self.window.page or self.stopped.is_set():
                        continue
                    if answer is not None:
                        recordings, rows = answer
                        running = {r["history_id"] for r in recordings}
                        for history_id in self.window.live_pictures.keys() - running:
                            self.replaced.append(self.window.live_pictures.pop(history_id))
                        if self.window.sync_running(recordings) or rows and self.window.sync_home(*rows):
                            self.window.refresh()
                        pictures = self.pictures()
                self.window.update_states(recordings, pictures)
                self.forget_replaced()
            except RuntimeError:
                pass  # Kodi's calls fail while the window opens or closes
            except Exception:  # whatever went wrong in one look: the next still keeps the tiles current
                kodi.log("Running recordings: %s" % traceback.format_exc(), xbmc.LOGERROR)
        shutil.rmtree(self.folder, ignore_errors=True)

    def forget_replaced(self):
        for path in self.replaced:
            try:
                os.remove(path)
            except OSError:
                pass  # Kodi may still hold it: the folder goes when the window closes
        self.replaced = []

    def look_after_sleep(self):
        """Loads the page again once the device woke up: what it lists is of when it fell asleep. The clock went on
        meanwhile, these looks didn't."""
        before, self.looked_at = self.looked_at, time.time()
        if self.looked_at - before > ASLEEP:
            self.window.refresh(NETWORK_BACK)

    def ask(self):
        """`(running recordings, what Home's other rows list)`, None for these on another page; None without an
        answer."""
        try:
            running = self.window.client.get("/recordings")
            return running, self.window.ask_rows() if self.window.page == "home" else None
        except (api.ApiError, api.Unreachable) as e:
            kodi.log("Asking for the running recordings failed: %s" % e, xbmc.LOGWARNING)
            return None

    def pictures(self):
        """Fetches the shown running recordings' latest pictures: {id: local file}."""
        with self.window.loading:
            client, page = self.window.client, self.window.page
            shown = {e["id"] for control_id in self.window.visible_tiles()
                     for e in self.window.entries.get(control_id) or [] if items.is_live(e)}
        fetched = {}
        for history_id in shown:
            if self.stopped.is_set() or page != self.window.page or client is not self.window.client:
                break
            try:
                data = client.request("GET", "/history/%d/thumbnail" % history_id, raw=True)
            except (api.ApiError, api.Unreachable) as e:
                kodi.log("The latest picture of %d: %s" % (history_id, e), xbmc.LOGWARNING)
                continue
            if client is not self.window.client:
                break
            self.fetched += 1
            path = os.path.join(self.folder, "%d-%d.jpg" % (history_id, self.fetched))
            files.write(path, data)
            old = self.window.live_pictures.get(history_id)
            self.window.live_pictures[history_id] = fetched[history_id] = path
            if old:
                self.replaced.append(old)
        return fetched


def open_window(client):
    window = Window("script-kodeck-main.xml", kodi.PATH, "default", "1080i")
    window.client = client
    window.doModal()
    if window.ready:
        window.closing.set()
        window.preview.stopped.set()
        window.states.stopped.set()
        window.pictures.stop()
    for name in ("kodeck.nav", "kodeck.focus"):
        kodi.home().clearProperty(name)
    kodi.clear_toast()
    del window
