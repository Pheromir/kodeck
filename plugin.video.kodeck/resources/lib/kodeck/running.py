"""Running recordings in Kodeck's window: their tiles' badges and latest pictures, which count and change while they are
looked at, and the lists they come into as they start and leave as they end."""

import functools
import os
import shutil
import threading
import time
import traceback
import uuid

import xbmc

from . import api, files, items, kodi
from . import layout as L
from .sheets import forget_old
from .worker import side_by_side

STATES_SECS = 30  # how often running recordings, their states (reconnecting …) and pictures are asked for again
ASLEEP = 60  # seconds the clock went on without the window's threads: the device slept
NETWORK_BACK = 5  # seconds after it woke up before Tapedeck is asked: Wi-Fi takes a moment
HISTORY_PAGES = ("library", "starred", "channel", "search")


class RunningTiles:
    """The part of gui.Window for them."""

    @staticmethod
    def badge(item, entry, now):
        """LIVE, or the state Tapedeck's web app shows in its place (Reconnecting · 4:12, Private show …)."""
        state = kodi.state_text(entry, now)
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
        state = kodi.state_text(entry, now)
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
            kodi.learn_services(self.window.client)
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
        def left():
            return self.stopped.is_set() or page != self.window.page or client is not self.window.client

        def ask(history_id):
            if left():
                return
            try:
                came[history_id] = client.request("GET", "/history/%d/thumbnail" % history_id, raw=True)
            except (api.ApiError, api.Unreachable) as e:
                kodi.log("The latest picture of %d: %s" % (history_id, e), xbmc.LOGWARNING)
        came, fetched = {}, {}
        side_by_side([functools.partial(ask, history_id) for history_id in shown])
        for history_id, data in sorted(came.items()):
            if left():
                break
            self.fetched += 1
            path = os.path.join(self.folder, "%d-%d.jpg" % (history_id, self.fetched))
            files.write(path, data)
            old = self.window.live_pictures.get(history_id)
            self.window.live_pictures[history_id] = fetched[history_id] = path
            if old:
                self.replaced.append(old)
        return fetched
