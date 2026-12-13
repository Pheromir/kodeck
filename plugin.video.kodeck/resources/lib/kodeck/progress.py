"""The service: tells Tapedeck where playback of one of its recordings stopped."""

import json
import time

import xbmc

from . import kodi
from .api import ApiError, Unreachable

REPORT_EVERY = 30


class Tracker(xbmc.Player):
    def __init__(self):
        super().__init__()
        self.reset()

    def reset(self):
        self.history_id = None
        self.position = 0.0
        self.reported = None
        self.reported_at = 0.0

    def onAVStarted(self):
        self.report()
        self.reset()
        started = kodi.home().getProperty(kodi.PLAYING)
        kodi.home().clearProperty(kodi.PLAYING)
        if not started:
            return
        started = json.loads(started)
        try:
            playing = self.getPlayingFile()
        except RuntimeError:
            return
        # a running recording has no place to come back to yet; and the property may be left from a start that failed
        if started["live"] or "/history/%d/" % started["id"] not in playing:
            return
        self.history_id = started["id"]
        self.reported_at = time.monotonic()

    def sample(self):
        if self.history_id is None or not self.isPlayingVideo():
            return
        try:
            self.position = self.getTime()
        except RuntimeError:
            return
        if time.monotonic() - self.reported_at >= REPORT_EVERY:
            self.report()

    def report(self):
        if self.history_id is None or not kodi.setting_bool("report_progress"):
            return
        self.reported_at = time.monotonic()
        position = round(self.position, 1)
        if position == self.reported:
            return
        try:
            kodi.client().put("/history/%d/progress" % self.history_id, {"position": position})
            self.reported = position
        except (ApiError, Unreachable) as e:
            kodi.log("Saving the position of %d failed: %s" % (self.history_id, e), xbmc.LOGWARNING)

    def onPlayBackStopped(self):
        self.report()
        self.reset()

    def onPlayBackEnded(self):
        self.report()
        self.reset()

    def onPlayBackError(self):
        self.reset()


def run():
    monitor = xbmc.Monitor()
    tracker = Tracker()
    while not monitor.waitForAbort(1):
        tracker.sample()
    tracker.report()
