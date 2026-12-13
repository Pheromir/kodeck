"""Kodeck's own window: a sidebar of pages, a home page of rows, grids for the rest, and previews on focused tiles."""

import os
import threading
import time

import xbmc
import xbmcgui

from . import api, detail, items, kodi, link, playback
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
STATES_SECS = 30  # how often running recordings' states (reconnecting, private show …) are asked for again
TILES = L.ROW_LISTS + (L.GRID,)


class Window(xbmcgui.WindowXML):
    client = None
    ready = False
    played_from = None  # the list that had focus when playback started
    badged = None  # (list, position) of the focused tile whose counting badge the window draws over it

    def onInit(self):
        if self.ready:
            # back from playing: Kodi focuses the sidebar again; the positions changed, and the service saves the
            # last one when playback stops
            if self.played_from:
                self.setFocusId(self.played_from)
            threading.Thread(target=self.refresh, args=(1.5,), daemon=True).start()
            return
        self.ready = True
        # a page is loaded from Kodi's thread (a click) and, after playback, from a thread of its own: one at a time
        self.loading = threading.RLock()
        self.entries = {}
        self.rows = []
        self.page, self.query, self.more = None, {}, None
        self.getControl(L.SIDEBAR_LIST).addItems([self.page_item(page, string_id) for page, string_id in PAGES])
        self.preview = Preview(self)
        self.preview.start()
        self.states = States(self)
        self.states.start()
        self.open_page("home")

    def page_item(self, page, string_id):
        item = xbmcgui.ListItem(kodi.t(string_id), offscreen=True)
        item.setArt({"icon": "kodeck-icon-%s.png" % page})
        item.setProperty("page", page)
        return item

    # -- pages

    def open_page(self, page, **query):
        if page == "settings":
            kodi.ADDON.openSettings()
            self.client = kodi.client()
            return
        if page == "search":
            text = xbmcgui.Dialog().input(kodi.t(30017)).strip()
            if not text:
                return
            page, query = "search", {"q": text}
        self.page, self.query, self.more = page, query, None
        self.setProperty("kodeck.preview", "")
        self.setProperty("kodeck.page", page)
        self.setProperty("kodeck.nav", NAV.get(page, page))
        self.setProperty("kodeck.empty", "")
        try:
            with self.loading:
                self.load()
        except (api.ApiError, api.Unreachable) as e:
            kodi.log("Loading %s failed: %s" % (page, e), xbmc.LOGERROR)
            self.setProperty("kodeck.empty", kodi.explain(e))
        self.focus_content()

    def refresh(self, delay=0):
        time.sleep(delay)
        focus = self.played_from or self.getFocusId()
        self.played_from = None
        try:
            with self.loading:
                positions = {cid: self.getControl(cid).getSelectedPosition() for cid in TILES + (L.CHANNELS,)}
                self.load()
                for cid, position in positions.items():
                    if position > 0:
                        self.getControl(cid).selectItem(position)
        except (api.ApiError, api.Unreachable) as e:
            kodi.log("Refreshing %s failed: %s" % (self.page, e), xbmc.LOGWARNING)
            return
        if focus in TILES + (L.CHANNELS,) and self.getControl(focus).size():
            self.setFocusId(focus)

    def load(self):
        loaders = {
            "home": self.load_home, "live": self.load_live, "continue": self.load_continue,
            "library": self.load_history, "starred": self.load_history, "channel": self.load_history,
            "search": self.load_history, "channels": self.load_channels,
        }
        self.fetch(loaders[self.page])

    def fetch(self, load):
        try:
            load()
        except api.Unauthorized as e:
            kodi.set_setting("token", "")
            xbmcgui.Dialog().ok(kodi.t(30200), kodi.explain(e))
            if not link.link(kodi.client()):
                raise
            self.client = kodi.client()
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
                self.getControl(group).setPosition(L.CONTENT_X, L.row_y(len(self.rows)))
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
        limit = kodi.setting_int("page_size") or 50
        entries = self.client.get("/history", status="done,recording", limit=limit, **filters)
        self.more = items.next_before(entries, limit)
        self.show_grid(title, entries, empty)

    def load_more(self):
        _, filters, _ = self.history_filter()
        limit = kodi.setting_int("page_size") or 50
        entries = self.client.get("/history", status="done,recording", limit=limit, before=self.more, **filters)
        self.more = items.next_before(entries, limit)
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
            item.setArt({"thumb": items.picture(self.client, channel["picture"]) or ""})
            listed.append(item)
        control.addItems(listed)
        self.entries[L.CHANNELS] = channels
        self.setProperty("kodeck.empty", "" if channels else kodi.t(30024))

    def fill(self, control_id, entries):
        now = int(time.time())
        if self.badged and self.badged[0] == control_id:
            self.badged = None  # the tile it was drawn over is gone; the next look at the focus puts it back
        control = self.getControl(control_id)
        control.reset()
        control.addItems([self.tile(entry, now) for entry in entries])
        self.entries[control_id] = list(entries)

    def tile(self, entry, now):
        shown = items.describe(entry, kodi.t, now)
        item = xbmcgui.ListItem(shown["title"], items.tile_details(entry), offscreen=True)
        path, version = items.thumbnail_path(entry, now)
        item.setArt({"thumb": self.client.kodi_url(path, v=version)})
        if shown["live"]:
            self.badge(item, entry, now)
        else:
            item.setProperty("length", items.length_text(shown["duration"]))
        tag = item.getVideoInfoTag()
        tag.setDuration(shown["duration"])
        if shown["resume"]:
            tag.setResumePoint(*shown["resume"])
        return item

    @staticmethod
    def badge(item, entry, now):
        """LIVE, or the state Tapedeck's web app shows in its place (Reconnecting · 4:12, Private show …)."""
        state = items.state_text(entry, now, kodi.t)
        item.setProperty("state", state or "")
        item.setProperty("statesize", str(items.state_width(state)) if state else "")
        item.setProperty("live", "" if state else "true")

    def update_states(self, recordings=None):
        """Counts the badges down; with `recordings` (a fresh `/recordings`), takes their states over first. The
        focused tile's counting badge is the window's (see follow_focus): a list item whose text changes is drawn
        anew, and its scrolling title would start over every second."""
        fresh = {r["history_id"]: r for r in recordings or []}
        now = int(time.time())
        with self.loading:
            for control_id in TILES:
                control = self.getControl(control_id)
                for index, entry in enumerate(self.entries.get(control_id) or []):
                    if not items.is_live(entry) or index >= control.size():
                        continue
                    if entry["id"] in fresh:
                        items.update_live(entry, fresh[entry["id"]])
                    elif not items.counts_down(entry):
                        continue
                    if (control_id, index) != self.badged or not items.counts_down(entry):
                        self.badge(control.getListItem(index), entry, now)
            self.follow_focus(now)

    def follow_focus(self, now):
        """Draws the focused tile's counting badge over it, in place of the tile's own, and gives the tile it left
        its own badge back."""
        tile = self.focused_tile()
        entry = tile and tile["entry"]
        state = entry and items.counts_down(entry) and items.state_text(entry, now, kodi.t)
        focus = self.getFocusId()
        key = (focus, self.getControl(focus).getSelectedPosition()) if state else None
        if key != self.badged and self.badged:
            control_id, index = self.badged
            entries = self.entries.get(control_id) or []
            if index < len(entries) and index < self.getControl(control_id).size():
                self.badge(self.getControl(control_id).getListItem(index), entries[index], now)
        if not state:
            self.badged = None
            self.setProperty("kodeck.focusstate", "")
            return
        if key != self.badged:
            item = self.getControl(focus).getListItem(key[1])
            item.setProperty("statesize", "")
            inset = L.RING + L.BADGE_INSET
            self.getControl(L.FOCUS_BADGE).setPosition(tile["x"] + inset, tile["y"] + inset)
            self.badged = key
        self.setProperty("kodeck.focusstate", state)
        self.setProperty("kodeck.focusstatesize", str(items.state_width(state)))

    def shows_running(self):
        return any(items.is_live(e) for control_id in TILES for e in self.entries.get(control_id) or [])

    # -- focus and keys

    def focus_content(self):
        if self.page == "home" and self.rows:
            self.setFocusId(self.rows[0])
        elif self.page == "channels" and self.getControl(L.CHANNELS).size():
            self.setFocusId(L.CHANNELS)
        elif self.page not in ("home", "channels") and self.getControl(L.GRID).size():
            self.setFocusId(L.GRID)
        else:
            self.setFocusId(L.SIDEBAR_LIST)

    def focused_entry(self):
        focus = self.getFocusId()
        if focus not in TILES:
            return None
        position = self.getControl(focus).getSelectedPosition()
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
            if self.getControl(L.GRID).getSelectedPosition() >= len(self.entries[L.GRID]) - 2 * L.GRID_COLUMNS:
                try:
                    with self.loading:
                        self.fetch(self.load_more)
                except (api.ApiError, api.Unreachable) as e:
                    # what is listed stays; the next step down asks again
                    kodi.log("Loading more of %s failed: %s" % (self.page, e), xbmc.LOGWARNING)
                    kodi.notify(kodi.explain(e), error=True)

    def onClick(self, control_id):
        if control_id == L.SIDEBAR_LIST:
            self.open_page(self.getControl(L.SIDEBAR_LIST).getSelectedItem().getProperty("page"))
        elif control_id in TILES:
            entry = self.focused_entry()
            if entry:
                self.open_detail(entry)
        elif control_id == L.CHANNELS:
            channel = self.entries[L.CHANNELS][self.getControl(L.CHANNELS).getSelectedPosition()]
            self.open_page("channel", login=channel["login"], name=channel["name"])

    def open_detail(self, entry):
        try:
            full = self.client.get("/history/%d" % entry["id"])
        except (api.ApiError, api.Unreachable) as e:
            kodi.notify(kodi.explain(e), error=True)
            return
        start = detail.show(self.client, full)
        if start is not None:
            self.play(full, start)

    def play(self, entry, start):
        self.setProperty("kodeck.preview", "")
        self.played_from = self.getFocusId()
        playback.start(entry, start)

    # -- the focused tile's preview

    def focused_tile(self):
        """Where the focused tile is and what it shows, for its preview; None while no recording's tile has focus."""
        focus = self.getFocusId()
        entry = self.focused_entry()
        if not entry or xbmc.getCondVisibility("Player.HasVideo"):
            return None
        if focus in self.rows:
            # where the focused tile is among the visible ones; the row scrolls only at its edges
            position = int(xbmc.getInfoLabel("Container(%d).Position" % focus) or 0)
            clip = L.PREVIEW_ROW
            x, y = L.CONTENT_X + position * L.ROW_ITEM_WIDTH, L.row_y(self.rows.index(focus)) + L.ROW_HEADER
        else:
            column = int(xbmc.getInfoLabel("Container(%d).Column" % L.GRID) or 0)
            row = int(xbmc.getInfoLabel("Container(%d).Row" % L.GRID) or 0)
            clip, (x, y) = L.PREVIEW_GRID, L.grid_position(column, row)
        return {"clip": clip, "x": x - L.RING, "y": y - L.RING, "entry": entry}

    def show_frame(self, tile, path):
        """Shows a frame (a picture of its own, see sheets.py) over the focused tile."""
        self.getControl(L.PREVIEW_IMAGE[tile["clip"]]).setImage(path, False)
        if self.getProperty("kodeck.preview") != str(tile["clip"]):
            self.getControl(tile["clip"]).setPosition(tile["x"], tile["y"])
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
                # the player is in front: no tile to preview, and no need to ask Kodi ten times a second
                shown = None
                self.stopped.wait(1.0)
                continue
            try:
                tile = self.window.focused_tile()
            except (RuntimeError, ValueError):
                continue
            key = tile and (tile["clip"], tile["entry"]["id"], tile["x"], tile["y"])
            now = time.monotonic()
            if key != shown:
                self.window.setProperty("kodeck.preview", "")
                shown, index, next_at = key, 0, now + PREVIEW_DELAY
                frames = items.preview_frames(tile["entry"], int(time.time())) if tile else []
                if frames:
                    sheets.want(self.window.client, tile["entry"], items.sheet_order(frames))
                continue
            if not frames or now < next_at:
                continue
            frame = frames[index % len(frames)]
            sheet = items.frame_cell(frame)[0]
            # a frame waits for its sheet, and the next one comes a full second after it
            if sheets.ready(tile["entry"], sheet):
                path = sheets.frame_path(tile["entry"], frame)
                if not path:
                    frames = []  # no Pillow, or a sheet it can't read: no preview
                    continue
                self.window.show_frame(tile, path)
                index += 1
                next_at = now + FRAME_SECS
        sheets.stop()


class States(threading.Thread):
    """Keeps the running recordings' badges current: their countdowns every second, their states from Tapedeck every
    STATES_SECS, while any is shown and nothing plays."""

    def __init__(self, window):
        super().__init__(daemon=True)
        self.window = window
        self.stopped = threading.Event()

    def run(self):
        asked = ticked = time.monotonic()
        # the focused tile's badge follows the focus quickly; the countdowns move once a second
        while not self.stopped.wait(0.2):
            if xbmc.getCondVisibility("Player.HasVideo") or not self.window.shows_running():
                continue
            now = time.monotonic()
            try:
                if now - ticked < 1.0:
                    with self.window.loading:
                        self.window.follow_focus(int(time.time()))
                    continue
                ticked = now
                recordings = None
                if now - asked >= STATES_SECS:
                    asked = now
                    try:
                        recordings = self.window.client.get("/recordings")
                    except (api.ApiError, api.Unreachable) as e:
                        kodi.log("Asking for the running recordings' states failed: %s" % e, xbmc.LOGWARNING)
                self.window.update_states(recordings)
            except (RuntimeError, ValueError):
                pass


def open_window(client):
    window = Window("script-kodeck-main.xml", kodi.PATH, "default", "1080i")
    window.client = client
    window.doModal()
    if window.ready:
        window.preview.stopped.set()
        window.states.stopped.set()
    del window
