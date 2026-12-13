"""Kodeck's own window: a sidebar of pages, a home page of rows, grids for the rest, and previews on focused tiles."""

import os
import queue
import shutil
import threading
import time

import xbmc
import xbmcgui

from . import api, detail, items, kodi, link, playback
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
TILES = L.ROW_LISTS + (L.GRID,)


class Window(xbmcgui.WindowXML):
    client = None
    ready = False
    played_from = None  # the list that had focus when playback started

    def onInit(self):
        if self.ready:
            # back from playing: Kodi focuses the sidebar again; the positions changed, and the service saves the
            # last one when playback stops
            if self.played_from:
                self.setFocusId(self.played_from)
            threading.Thread(target=self.refresh, args=(1.5,), daemon=True).start()
            return
        self.ready = True
        self.entries = {}
        self.rows = []
        self.page, self.query, self.more = None, {}, None
        self.getControl(L.SIDEBAR_LIST).addItems([self.page_item(page, string_id) for page, string_id in PAGES])
        self.preview = Preview(self)
        self.preview.start()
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
            self.load()
        except (api.ApiError, api.Unreachable) as e:
            kodi.log("Loading %s failed: %s" % (page, e), xbmc.LOGERROR)
            self.setProperty("kodeck.empty", kodi.explain(e))
        self.focus_content()

    def refresh(self, delay=0):
        time.sleep(delay)
        focus = self.played_from or self.getFocusId()
        self.played_from = None
        positions = {cid: self.getControl(cid).getSelectedPosition() for cid in TILES + (L.CHANNELS,)}
        try:
            self.load()
        except (api.ApiError, api.Unreachable) as e:
            kodi.log("Refreshing %s failed: %s" % (self.page, e), xbmc.LOGWARNING)
            return
        for cid, position in positions.items():
            if position > 0:
                self.getControl(cid).selectItem(position)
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
            item.setProperty("live", "true")
        else:
            item.setProperty("length", items.length_text(shown["duration"]))
        tag = item.getVideoInfoTag()
        tag.setDuration(shown["duration"])
        if shown["resume"]:
            tag.setResumePoint(*shown["resume"])
        return item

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
                self.fetch(self.load_more)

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
        try:
            playback.start(self.client, entry, start)
        except (api.ApiError, api.Unreachable) as e:
            kodi.notify(kodi.explain(e), error=True)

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

    def show_frame(self, tile, frame, sheet_path):
        _, row, column = items.frame_cell(frame)
        item = xbmcgui.ListItem(offscreen=True)
        item.setArt({"thumb": sheet_path})
        item.setProperty("cell", str(row * L.SHEET + column))
        clip = self.getControl(tile["clip"])
        clip.reset()
        clip.addItem(item)
        if self.getProperty("kodeck.preview") != str(tile["clip"]):
            clip.setPosition(tile["x"], tile["y"])
            self.setProperty("kodeck.preview", str(tile["clip"]))


class Sheets(threading.Thread):
    """The focused tile's preview sheets on local disk, fetched in the order its frames need them. Kodi shows a local
    picture at once; one from the server shows only once it has arrived, which made the frames come unevenly."""

    def __init__(self, folder):
        super().__init__(daemon=True)
        self.folder = folder
        self.wanted = queue.Queue()
        self.generation = 0
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder, exist_ok=True)

    def path(self, entry, sheet):
        return os.path.join(self.folder, "%d-%d-%d.jpg" % (entry["id"], entry.get("previews_at") or 0, sheet))

    def ready(self, entry, sheet):
        return os.path.exists(self.path(entry, sheet))

    def want(self, client, entry, sheets):
        """Fetches these sheets in this order, dropping what an earlier tile still wanted."""
        self.generation += 1
        for sheet in sheets:
            self.wanted.put((self.generation, client, entry, sheet))

    def run(self):
        while True:
            generation, client, entry, sheet = self.wanted.get()
            if generation is None:
                return
            target = self.path(entry, sheet)
            if generation != self.generation or os.path.exists(target):
                continue
            try:
                data = client.request("GET", "/history/%d/previews/%d" % (entry["id"], sheet), raw=True,
                                      v=entry.get("previews_at") or 0)
            except (api.ApiError, api.Unreachable) as e:
                kodi.log("Preview sheet %d of %d: %s" % (sheet, entry["id"], e), xbmc.LOGWARNING)
                continue
            with open(target + ".part", "wb") as f:
                f.write(data)
            os.replace(target + ".part", target)

    def stop(self):
        self.wanted.put((None, None, None, None))
        shutil.rmtree(self.folder, ignore_errors=True)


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
                self.window.show_frame(tile, frame, sheets.path(tile["entry"], sheet))
                index += 1
                next_at = now + FRAME_SECS
        sheets.stop()


def open_window(client):
    window = Window("script-kodeck-main.xml", kodi.PATH, "default", "1080i")
    window.client = client
    window.doModal()
    if window.ready:
        window.preview.stopped.set()
    del window
