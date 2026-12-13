"""The service: tells Tapedeck where playback of one of its recordings stopped, opens Kodeck's player over what it
plays, and serves running recordings' playlists (see liveproxy.py)."""

import json
import time

import xbmc

from . import kodi, liveproxy, osd
from .api import ApiError, Unreachable

REPORT_EVERY = 30


class Tracker(xbmc.Player):
    def __init__(self):
        super().__init__()
        self.session = None  # Kodeck's own controls over the video
        self.reset()

    def reset(self):
        self.history_id = None
        self.position = 0.0
        self.reported = None
        self.reported_at = 0.0

    def onAVStarted(self):
        self.report()
        self.reset()
        self.close_controls()
        started = kodi.home().getProperty(kodi.PLAYING)
        kodi.home().clearProperty(kodi.PLAYING)
        if not started:
            return
        started = json.loads(started)
        try:
            playing = self.getPlayingFile()
        except RuntimeError:
            return
        # the property may be left from a start that failed
        if not any(name % started["id"] in playing for name in ("/history/%d/", "/live/%d.m3u8", "/snapshot/%d.m3u8")):
            return
        if kodi.setting_bool("own_player"):
            self.session = osd.Session(started["id"], start_at=started.get("from"),
                                       snapshot=bool(started.get("snapshot")))
            self.session.start()
        # a running recording has no place to come back to yet
        if started["live"]:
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

    def close_controls(self):
        if self.session is not None:
            self.session.close()
            self.session = None

    def onPlayBackStopped(self):
        self.close_controls()
        self.report()
        self.reset()

    def onPlayBackEnded(self):
        self.close_controls()
        self.report()
        self.reset()

    def onPlayBackError(self):
        self.close_controls()
        self.reset()


def start_proxy():
    """The playlists for running recordings, on a free port the plugin finds in a home window property."""

    def fetch(history_id):
        return kodi.client().request("GET", "/history/%d/live.m3u8" % history_id, raw=True).decode("utf-8")

    def base(history_id):
        return kodi.client().url("/history/%d/" % history_id)

    proxy = liveproxy.Proxy(fetch, base)
    osd.PROXY = proxy
    kodi.home().setProperty(kodi.PROXY, str(proxy.port))
    return proxy


def run():
    monitor = xbmc.Monitor()
    proxy = start_proxy()
    tracker = Tracker()
    while not monitor.waitForAbort(1):
        tracker.sample()
    tracker.close_controls()
    tracker.report()
    kodi.home().clearProperty(kodi.PROXY)
    proxy.close()
