"""Opens Kodeck's player (osd.py) over a recording's playback, and again where the viewer changes its look."""

import threading

import xbmc

from . import api, kodi
from .osd import Osd, Theater, has_chat


class Session(threading.Thread):
    """Shows the controls over one recording's playback, from when Kodi shows the video until playback stops."""

    WAIT_FOR_VIDEO = 10  # seconds
    ASK_FOR_VIDEO = 2

    def __init__(self, history_id, start_at=None, snapshot=False):
        super().__init__(daemon=True)
        self.history_id = history_id
        self.start_at, self.snapshot = start_at, snapshot
        self.cancelled = threading.Event()
        self.dialog = None

    def run(self):
        client = kodi.client()
        try:
            entry = kodi.handed_over(self.history_id) or client.get("/history/%d" % self.history_id)
        except (api.ApiError, api.Unreachable) as e:
            kodi.log("No controls for %d: %s" % (self.history_id, e), xbmc.LOGWARNING)
            return
        # Kodi turns to its fullscreen video a moment after playback starts; a window opened before would be replaced
        # by it
        if not self.wait_for_video():
            return
        try:
            heat = client.get("/history/%d/heatmap" % self.history_id) or {}
        except (api.ApiError, api.Unreachable):
            heat = None  # the player asks again
        chat = has_chat(heat)
        # theater mode is for the chat: without one, the video over the whole screen (the setting stays)
        theater = chat and kodi.setting_bool("theater")
        while not self.cancelled.is_set():
            look = Theater if theater else Osd
            self.dialog = look(look.XML, kodi.PATH, "default", "1080i")
            self.dialog.client, self.dialog.entry, self.dialog.has_chat = client, entry, chat
            self.dialog.heat = heat
            self.dialog.start_at, self.dialog.snapshot, self.start_at = self.start_at, self.snapshot, None
            if self.cancelled.is_set():
                return
            self.dialog.doModal()
            self.dialog.finish()
            switch, reopen, chat = self.dialog.switch, self.dialog.reopen, self.dialog.has_chat
            entry, heat = self.dialog.entry, self.dialog.heat
            self.dialog = None
            if not (switch or reopen) or not xbmc.Player().isPlayingVideo():
                return
            if switch:
                theater = not theater
                kodi.set_setting("theater", "true" if theater else "false")

    def wait_for_video(self):
        waited, asked = 0.0, False
        while not xbmc.getCondVisibility("Window.IsActive(fullscreenvideo)"):
            if self.cancelled.wait(0.1):
                return False
            waited += 0.1
            if not asked and waited >= self.ASK_FOR_VIDEO and xbmc.Player().isPlayingVideo():
                # a recording started anew from the player (going back to an earlier part, or live) plays behind
                # the menus Kodi went back to: Kodi turns to its fullscreen video only for a start from a menu
                xbmc.executebuiltin("ActivateWindow(fullscreenvideo)")
                asked = True
            if waited >= self.WAIT_FOR_VIDEO:
                return False
        return not self.cancelled.is_set()

    def close(self):
        self.cancelled.set()
        dialog = self.dialog
        if dialog is not None:
            dialog.close()
