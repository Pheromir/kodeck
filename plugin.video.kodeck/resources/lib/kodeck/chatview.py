"""The chat in Kodeck's player: fetched around where the video plays, on the player's worker, and shown as the lines
of a list, the newest at the bottom."""

import time

import xbmc
import xbmcgui

from . import api, kodi, timeline
from . import layout as L

SHOWN = 40  # messages looked at for what fits
RETRY = 30  # seconds before the chat is asked for again after Tapedeck didn't answer


class Chat:
    """The player's `window` gives its `client`, `entry`, `frame`, `worker`, `getControl` and `set`."""

    def __init__(self, window):
        self.window = window
        self.feed = timeline.ChatFeed(self.fetch)
        self.missing = self.down = False  # Tapedeck has none for the recording; it didn't answer just now
        self.retry_at = 0.0
        self.key = None  # what the list shows

    def fetch(self, start, end, earlier):
        params = {"from": "%.1f" % start, "to": "%.1f" % end, "earlier": earlier or None}
        return self.window.client.get("/history/%d/chat" % self.window.entry["id"], **params) or []

    def redraw(self):
        self.key = None

    def show(self, position):
        """Shows the chat up to `position`; called with every tick, so it asks the worker for more and returns."""
        window = self.window
        if not self.missing and time.monotonic() >= self.retry_at and self.feed.needs(position):
            window.worker.submit("chat", lambda: self.load(position))
        shown = self.feed.shown(position, SHOWN)
        key = (len(shown), self.missing, self.down) + tuple((m["at"], m.get("user")) for m in shown[-1:] + shown[:1])
        if key == self.key:
            return
        self.key = key
        # whole messages only, the newest at the bottom, as many as fit
        lines = []
        for message in reversed(shown):
            more = timeline.chat_lines(message, window.frame.chat_width)
            if lines and len(lines) + len(more) > window.frame.chat_lines:
                break
            lines = more + lines
        listed = [xbmcgui.ListItem(line, offscreen=True) for line in lines[-window.frame.chat_lines:]]
        control = window.getControl(L.OSD_CHAT)
        control.reset()
        control.addItems(listed)
        if listed:
            control.selectItem(len(listed) - 1)
        note = 30518 if self.missing else 30530 if self.down else 30517
        window.set("kodeck.chatnote", "" if listed else kodi.t(note))

    def load(self, position):
        """Fetches the chat around `position`, on the worker. Tapedeck not answering is no reason to give the chat
        up: it is asked again after a while."""
        try:
            self.feed.update(position)
            self.down = False
        except (api.ApiError, api.Unreachable) as e:
            kodi.log("No chat for %d: %s" % (self.window.entry["id"], e), xbmc.LOGWARNING)
            if getattr(e, "status", None) == 404:
                self.missing = True
            else:
                self.down = True
                self.retry_at = time.monotonic() + RETRY
