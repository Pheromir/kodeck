"""Kodeck's own window: a sidebar of pages, a home page of rows, grids for the rest, and previews on focused tiles."""

import os
import shutil
import threading
import time
import traceback
from urllib.parse import urlsplit

import xbmc
import xbmcgui

from . import api, detail, files, items, kodi, link, pickers, playback, settings_page
from .sheets import Sheets
from . import layout as L

PAGES = [
    ("home", 30020), ("live", 30021), ("continue", 30011), ("library", 30012), ("starred", 30013),
    ("channels", 30014), ("search", 30015), ("settings", 30023),
]
NAV = {"channel": "channels"}  # pages without an entry of their own in the sidebar
PLAY_ACTIONS = (79, 229)  # the remote's Play and Play/Pause
CLOSE_ACTIONS = (xbmcgui.ACTION_PREVIOUS_MENU, xbmcgui.ACTION_NAV_BACK)
LATEST = 20  # how many of the newest recordings the home page shows
PREVIEW_DELAY = 0.9  # seconds on a tile before its preview starts, so scrolling past doesn't load sheets
FRAME_SECS = 1.0
STATES_SECS = 30  # how often running recordings, their states (reconnecting …) and pictures are asked for again
TILES = L.ROW_LISTS + (L.GRID,)
DIMMED = "FF6A6B70"  # a setting that has no effect while the one it needs is off
REDRAW_FRAME = 0.05  # long enough for Kodi to draw a frame
LISTS = TILES + (L.CHANNELS, L.SETTINGS)  # what keeps its place when a page is loaded again
NO_DIALOG = 9999  # what Kodi answers where no dialog is in front


class Left(Exception):
    """The window closed while a page was on its way."""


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
    badged = None  # (list, position) of the focused running recording, whose picture and badge the window draws
    overlay_picture = None  # the picture the window draws over it

    def onInit(self):
        if self.ready:
            # back from playing: Kodi focuses the sidebar again; the positions changed, and the service saves the
            # last one when playback stops
            if self.played_from:
                self.setFocusId(self.played_from)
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
            page, query = "search", {"q": text}
        self.setProperty("kodeck.preview", "")
        self.setProperty("kodeck.page", page)
        kodi.home().setProperty("kodeck.nav", NAV.get(page, page))  # for the sidebar's layout (see make_skin.ringed)
        self.setProperty("kodeck.empty", "")
        with self.loading:
            self.page, self.query, self.more = page, query, None
            try:
                self.load()
            except Left:
                return
            except (api.ApiError, api.Unreachable) as e:
                kodi.log("Loading %s failed: %s" % (page, e), xbmc.LOGERROR)
                if page not in ("home", "channels", "settings"):
                    self.fill(L.GRID, [])  # the tiles of the page before this one
                self.setProperty("kodeck.empty", kodi.explain(e))
        self.focus_content()

    def left(self):
        return self.closing is not None and self.closing.is_set() or xbmc.Monitor().abortRequested()

    def refresh(self, delay=0):
        if self.closing is not None and self.closing.wait(delay) or self.left():
            return
        focus = self.played_from or self.getFocusId()
        self.played_from = None
        try:
            with self.loading:
                positions = {cid: self.position(cid) for cid in LISTS}
                self.load(len(self.entries.get(L.GRID) or []))
                for cid, position in positions.items():
                    if position > 0:
                        self.getControl(cid).selectItem(position)
        except Left:
            return
        except (api.ApiError, api.Unreachable) as e:
            kodi.log("Refreshing %s failed: %s" % (self.page, e), xbmc.LOGWARNING)
            return
        if focus in LISTS and self.getControl(focus).size():
            kodi.when_shown(focus)
            self.setFocusId(focus)

    def load(self, listed=0):
        """Loads the page; a grid of the history again with the `listed` tiles it had, more than its first page."""
        self.pictures.drop()
        self.listed = listed
        loaders = {
            "home": self.load_home, "live": self.load_live, "continue": self.load_continue,
            "library": self.load_history, "starred": self.load_history, "channel": self.load_history,
            "search": self.load_history, "channels": self.load_channels, "settings": self.load_settings,
        }
        self.fetch(loaders[self.page])

    def fetch(self, load):
        try:
            load()
        except api.Unauthorized as e:
            client = link.again(e)
            if client is None:
                raise
            self.client = client
            load()

    def load_home(self):
        live = [items.from_recording(r) for r in self.client.get("/recordings")]
        rows = [
            (30021, live),
            (30011, self.client.get("/continue")),
            (30022, self.client.get("/history", status="done", limit=LATEST)),
        ]
        self.rows = []
        for (string_id, entries), group, header, row in zip(rows, L.ROW_GROUPS, L.ROW_HEADERS, L.ROW_LISTS):
            self.fill(row, entries)
            self.getControl(header).setLabel(kodi.t(string_id))
            if entries:
                self.setProperty("kodeck.at.%d" % group, L.spot(0, L.row_y(len(self.rows))))
                self.rows.append(row)
        if not self.rows:
            self.setProperty("kodeck.empty", kodi.t(30024))

    def show_grid(self, title, entries, empty):
        self.setProperty("kodeck.title", title)
        self.fill(L.GRID, entries)
        self.setProperty("kodeck.empty", "" if entries else empty)

    def load_live(self):
        self.show_grid(kodi.t(30021), [items.from_recording(r) for r in self.client.get("/recordings")], kodi.t(30025))

    def load_continue(self):
        self.show_grid(kodi.t(30011), self.client.get("/continue"), kodi.t(30024))

    def history_filter(self):
        if self.page == "starred":
            return kodi.t(30013), {"starred": "true"}, kodi.t(30024)
        if self.page == "channel":
            return self.query["name"], {"login": self.query["login"]}, kodi.t(30024)
        if self.page == "search":
            return kodi.t(30018) % self.query["q"], {"q": self.query["q"]}, kodi.t(30026) % self.query["q"]
        return kodi.t(30012), {}, kodi.t(30024)

    def load_history(self):
        title, filters, empty = self.history_filter()
        entries, more = self.history_page(filters)
        while more and len(entries) < self.listed:
            found, more = self.history_page(filters, more)
            entries += found
        self.more = more
        self.show_grid(title, entries, empty)

    def history_page(self, filters, before=None):
        """A page of the history: its entries, and the `before` of the next one."""
        limit = kodi.setting_int("page_size") or 50
        entries = self.client.get("/history", status="done,recording", limit=limit, before=before, **filters)
        return entries, items.next_before(entries, limit)

    def load_more(self):
        _, filters, _ = self.history_filter()
        entries, self.more = self.history_page(filters, self.more)
        now = int(time.time())
        self.entries[L.GRID] += entries
        self.getControl(L.GRID).addItems([self.tile(entry, now) for entry in entries])

    def load_channels(self):
        self.setProperty("kodeck.title", kodi.t(30014))
        channels = items.channels(self.client.get("/channels"), self.client.get("/unscheduled"))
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
        return {entry["id"]: kodi.setting(entry["id"]) for entry in settings_page.entries()
                if entry["kind"] != "action"}

    def load_settings(self):
        self.setProperty("kodeck.title", kodi.t(30023))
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
        """Kodi draws again only once it saw something change, and a list's changed item isn't seen: the settings would
        show what they were until the next key. Nor is a menu's end, whose last faint picture stays. The clear cover over
        them, hidden for a frame, is."""
        self.setProperty("kodeck.redraw", "1")
        time.sleep(REDRAW_FRAME)
        self.setProperty("kodeck.redraw", "")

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
        if self.left():
            raise Left  # while its entries came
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
        if self.live_pictures.get(history_id):
            item.setArt({"thumb": self.live_pictures[history_id]})
            return

        def put(path):
            if not self.live_pictures.get(history_id):
                item.setArt({"thumb": path})
        path, version = items.thumbnail_path(entry, now)
        self.pictures.show(self.client, self.client.url(path, v=version), put, live=items.is_live(entry))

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
            for control_id in TILES:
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

    def sync_running(self, recordings):
        """Takes recordings that started into the list of running ones (Home's first row, the Now page) and leaves
        those that ended out, item by item: the list isn't built anew, so what has focus keeps it. True when the
        page has to be laid out anew (Home's first row comes or goes)."""
        with self.loading:
            control_id = {"home": L.ROW_LISTS[0], "live": L.GRID}.get(self.page)
            if control_id is None:
                return False
            entries = self.entries.setdefault(control_id, [])
            if self.page == "home" and bool(entries) != bool(recordings):
                return True
            running = {r["history_id"] for r in recordings}
            control = self.getControl(control_id)
            for index in reversed(range(len(entries))):
                if entries[index]["id"] not in running:
                    control.removeItem(index)
                    del entries[index]
                    self.seen_tile = None
                    if self.badged and self.badged[0] == control_id:
                        self.badged = None  # positions moved; the next look at the focus finds it again
            known = {e["id"] for e in entries}
            now = int(time.time())
            for recording in recordings:
                if recording["history_id"] not in known:
                    entry = items.from_recording(recording)
                    entries.append(entry)
                    control.addItem(self.tile(entry, now))
            if self.page == "live":
                self.setProperty("kodeck.empty", "" if entries else kodi.t(30025))
        return False

    def watches_running(self):
        """Whether running recordings are shown, or may come: Home and the Now page list them as they start."""
        return self.page in ("home", "live") or self.shows_running()

    def shows_running(self):
        return any(items.is_live(e) for control_id in TILES for e in self.entries.get(control_id) or [])

    # -- focus and keys

    def focus_content(self):
        if self.page == "home" and self.rows:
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
        if action_id in CLOSE_ACTIONS:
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
        elif action_id in PLAY_ACTIONS and self.focused_entry():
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
    """Goes through the focused tile's frames once it has stayed focused for a moment."""

    def __init__(self, window):
        super().__init__(daemon=True)
        self.window = window
        self.stopped = threading.Event()

    def run(self):
        monitor = xbmc.Monitor()
        sheets = Sheets(os.path.join(kodi.temp_dir(), "previews"))
        sheets.start()
        shown, frames, index, next_at = None, [], 0, 0.0
        while not self.stopped.wait(0.1) and not monitor.abortRequested():
            if xbmc.getCondVisibility("Player.HasVideo"):
                # the player is in front: no tile to preview, and no need to ask Kodi ten times a second. Its frames
                # go too: with no tile focused afterwards, nothing would be new, and they would be shown for no tile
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
        key = tile and (tile["clip"], tile["entry"]["id"], tile["x"], tile["y"])
        now = time.monotonic()
        if key != shown:
            self.window.setProperty("kodeck.preview", "")
            frames = items.preview_frames(tile["entry"], int(time.time())) if tile else []
            if frames:
                sheets.want(self.window.client, tile["entry"], items.sheet_order(frames))
            return key, frames, 0, now + PREVIEW_DELAY
        if tile is None or not frames or now < next_at:
            return shown, frames, index, next_at
        frame = frames[index % len(frames)]
        sheet = items.frame_cell(frame)[0]
        # a frame waits for its sheet, and the next one comes a full second after it
        if sheets.ready(tile["entry"], sheet):
            path = sheets.frame_path(tile["entry"], frame)
            if not path:
                return shown, [], index, next_at  # no Pillow, or a sheet it can't read: no preview
            self.window.show_frame(tile, path)
            return shown, frames, index + 1, now + FRAME_SECS
        return shown, frames, index, next_at


class States(threading.Thread):
    """Keeps the running recordings current while any is shown, or may come, and nothing plays: their countdowns
    every second; every STATES_SECS which run (one that started comes in, one that ended goes), their states and
    their latest pictures, which Tapedeck makes anew every 30 s. The pictures are fetched to local files, which Kodi
    shows at once, where a new address would leave the tile empty until its picture arrived."""

    def __init__(self, window):
        super().__init__(daemon=True)
        self.window = window
        self.stopped = threading.Event()
        self.folder = os.path.join(kodi.temp_dir(), "live")
        self.fetched = 0
        self.replaced = []  # pictures shown until the tiles took their successors

    def run(self):
        shutil.rmtree(self.folder, ignore_errors=True)
        os.makedirs(self.folder, exist_ok=True)
        asked = ticked = time.monotonic()
        # the focused tile follows the focus quickly; the countdowns move once a second
        monitor = xbmc.Monitor()
        while not self.stopped.wait(0.2) and not monitor.abortRequested():
            if xbmc.getCondVisibility("Player.HasVideo") or not self.window.watches_running():
                continue
            now = time.monotonic()
            try:
                if now - ticked < 1.0:
                    with self.window.loading:
                        self.window.follow_focus(int(time.time()))
                    continue
                ticked = now
                recordings, pictures = None, None
                if now - asked >= STATES_SECS:
                    asked = now
                    recordings = self.ask()
                    if recordings is not None:
                        if self.window.sync_running(recordings):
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

    def ask(self):
        try:
            return self.window.client.get("/recordings")
        except (api.ApiError, api.Unreachable) as e:
            kodi.log("Asking for the running recordings failed: %s" % e, xbmc.LOGWARNING)
            return None

    def pictures(self):
        """Fetches the shown running recordings' latest pictures: {id: local file}."""
        shown = {e["id"] for control_id in TILES for e in self.window.entries.get(control_id) or [] if items.is_live(e)}
        fetched = {}
        for history_id in shown:
            try:
                data = self.window.client.request("GET", "/history/%d/thumbnail" % history_id, raw=True)
            except (api.ApiError, api.Unreachable) as e:
                kodi.log("The latest picture of %d: %s" % (history_id, e), xbmc.LOGWARNING)
                continue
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
