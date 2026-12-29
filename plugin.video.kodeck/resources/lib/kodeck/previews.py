"""The focused tile of Kodeck's window: where it is, and its recording's frames shown over it."""

import os
import threading
import time
import traceback

import xbmc
import xbmcgui

from . import items, kodi
from . import layout as L
from .sheets import Sheets

PREVIEW_DELAY = 0.9  # seconds on a tile before its preview starts, so scrolling past doesn't load sheets
FRAME_SECS = 1.0
SHEET_WAIT = 3.0  # skip a missing preview sheet rather than leave the preview stuck on it
NO_DIALOG = 9999  # what Kodi answers where no dialog is in front
KODIS_HOME = 10000  # Kodi's home window
AT_HOME = 0.5  # seconds it is in front before this one counts as left


class FocusedTile:
    """The part of gui.Window that knows it."""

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
            self.setProperty("kodeck.framemark", kodi.service_mark(tile["entry"].get("login")))  # as the tile has it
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
