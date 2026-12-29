"""Kodeck's own window: a sidebar of pages, a home page of rows, grids for the rest, and previews on focused tiles."""

import threading
import time
from contextlib import contextmanager

import xbmc
import xbmcgui

from . import api, detail, items, kodi, link, pickers, playback, settings_page
from . import layout as L
from .previews import FocusedTile, Preview
from .running import RunningTiles, States
from .settings_view import SettingsView

PAGES = [
    ("home", 30020), ("live", 30021), ("continue", 30011), ("library", 30012), ("starred", 30013),
    ("channels", 30014), ("search", 30015), ("settings", 30023),
]
NAV = {"channel": "channels"}  # pages without an entry of their own in the sidebar
LATEST = 20  # how many of the newest recordings the home page shows
TILES = L.ROW_LISTS + (L.GRID,)
HINT_AFTER = 0.7  # seconds a page may take before it says that it is on its way
ROW_TITLES = (30021, 30011, 30022)  # Home's rows
LISTS = TILES + (L.CHANNELS, L.SETTINGS)  # what keeps its place when a page is loaded again


class Left(Exception):
    """The window closed while a page was on its way."""


def entry_key(entry):
    """What tells an entry of a list from the others: a recording's or a setting's id, a channel's login."""
    return entry.get("id") or entry.get("login")


class Window(RunningTiles, FocusedTile, SettingsView, xbmcgui.WindowXML):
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
            except Exception as e:  # Tapedeck is away, or something else answers at its address
                kodi.failed("Loading %s" % page, e)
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
        except Exception as e:
            kodi.failed("Refreshing %s" % self.page, e, xbmc.LOGWARNING)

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

        def answers():
            show = self.fetch(ask)
            if self.page != "settings":
                kodi.learn_services(self.client)  # once Tapedeck answered: else its silence would be waited for twice
            return show
        if again:
            show = answers()
        else:
            with self.hint():
                show = answers()
        if self.left():
            raise Left  # while its entries came
        said = self.getProperty("kodeck.empty")
        with self.keeping_place(*(LISTS if again else ())):
            self.setProperty("kodeck.empty", "")
            try:
                show()
            except Exception:  # it isn't what Tapedeck answers: what the page showed stays
                self.setProperty("kodeck.empty", said)
                raise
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
            item = xbmcgui.ListItem(kodi.channel_text(channel["login"], channel["name"]),
                                    kodi.recordings_text(channel["recordings"]), offscreen=True)
            item.setProperty("mark", kodi.service_mark(channel["login"]))
            address = items.picture(self.client, channel["picture"])
            if address:
                self.pictures.show(self.client, address, lambda path, item=item: item.setArt({"thumb": path}))
            listed.append(item)
        control.addItems(listed)
        self.entries[L.CHANNELS] = channels
        self.setProperty("kodeck.empty", "" if channels else kodi.t(30024))

    def redraw(self):
        """After a setting changed, and a menu's end, whose last faint picture stays else."""
        kodi.redraw(self)

    def fill(self, control_id, entries):
        now = int(time.time())
        tiles = [self.tile(entry, now) for entry in entries]
        self.seen_tile = None
        if self.badged and self.badged[0] == control_id:
            self.badged = None  # the tile it was drawn over is gone; the next look at the focus puts it back
        control = self.getControl(control_id)
        control.reset()
        control.addItems(tiles)
        self.entries[control_id] = list(entries)

    def tile(self, entry, now):
        shown = items.describe(entry, kodi.t, now)
        item = xbmcgui.ListItem(shown["title"], items.tile_details(entry), offscreen=True)
        item.setProperty("mark", kodi.service_mark(entry.get("login")))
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
                except Exception as e:
                    # what is listed stays; the next step down asks again
                    kodi.failed("Loading more of %s" % self.page, e, xbmc.LOGWARNING)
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
