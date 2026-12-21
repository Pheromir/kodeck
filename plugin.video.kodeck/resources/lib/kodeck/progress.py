"""The service: tells Tapedeck where playback of one of its recordings stopped, opens Kodeck's player over what it
plays, and serves what Kodi plays (see localserver.py)."""

import json
import os
import threading
import time

import xbmc

from . import files, kodi, localserver, osd, pictures
from .api import ApiError, Unreachable

REPORT_EVERY = 30
# what the address of a recording that plays has in it: the service's (see localserver.py), else Tapedeck's
PLAYED = ("/media/%d.mp4", "/live/%d.m3u8", "/snapshot/%d.m3u8", "/stream/%d.m3u8", "/history/%d/")


class Tracker(xbmc.Player):
    def __init__(self):
        super().__init__()
        self.session = None  # Kodeck's own controls over the video
        self.sending = None  # the thread telling Tapedeck where playback stopped
        self.reset()

    def reset(self):
        self.history_id = None
        self.position = None  # not known until the first look: a stop before it must not save 0
        self.reported = None
        self.reported_at = 0.0

    def onAVStarted(self):
        self.report(wait=False)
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
        if not any(name % started["id"] in playing for name in PLAYED):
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
            position = self.getTime()
        except RuntimeError:
            return
        if position <= 0:
            return  # Kodi says 0 until it has gone to where playback resumes
        self.position = position
        if time.monotonic() - self.reported_at >= REPORT_EVERY:
            self.report()

    def report(self, wait=True):
        """Tells Tapedeck where playback is. From Kodi's callbacks without waiting for the answer: a slow network
        would hold up the next one, such as another recording starting and its player opening."""
        if self.history_id is None or self.position is None or not kodi.setting_bool("report_progress"):
            return
        self.reported_at = time.monotonic()
        history_id, position = self.history_id, round(self.position, 1)
        if position == self.reported:
            return
        self.reported = position
        if wait:
            self.send(history_id, position)
        else:
            self.sending = threading.Thread(target=self.send, args=(history_id, position), daemon=True)
            self.sending.start()

    def send(self, history_id, position):
        try:
            kodi.client().put("/history/%d/progress" % history_id, {"position": position})
        except (ApiError, Unreachable) as e:
            kodi.log("Saving the position of %d failed: %s" % (history_id, e), xbmc.LOGWARNING)
            if self.history_id == history_id and self.reported == position:
                self.reported = None  # the next report tries again

    def close_controls(self):
        if self.session is not None:
            self.session.close()
            self.session = None

    def onPlayBackStopped(self):
        self.close_controls()
        self.report(wait=False)
        self.reset()

    def onPlayBackEnded(self):
        self.close_controls()
        self.report(wait=False)
        self.reset()

    def onPlayBackError(self):
        self.close_controls()
        self.reset()


def tidy():
    """What is in the add-on's folder for a while only: nobody asks for it after a day (subtitles, the player's
    pictures left by a Kodi that ended meanwhile), Tapedeck's pictures after thirty."""
    files.tidy(kodi.temp_dir(), files.DAY)
    pictures.tidy(os.path.join(kodi.temp_dir(), "pictures"))


def housekeeping():
    """Once as Kodi starts, on a thread of its own."""
    try:
        tidy()
        kodi.forget_addresses()
    except Exception as e:  # none of it is needed to play
        kodi.log("Tidying up: %s: %s" % (type(e).__name__, e), xbmc.LOGWARNING)


def start_proxy():
    """What Kodi plays, at an address the plugin finds in a home window property."""
    last = []

    def client():
        """The same one until the settings change: a player asks for a segment every few seconds."""
        new = (kodi.setting("server_url"), kodi.token(), kodi.setting("verify_tls"))
        if last[:1] != [new]:
            last[:] = [new, kodi.client()]
        return last[1]

    def fetch(history_id):
        return client().request("GET", "/history/%d/live.m3u8" % history_id, raw=True).decode("utf-8")

    def base(history_id):
        return client().url("/history/%d/" % history_id)

    proxy = localserver.Proxy(fetch, base, lambda address, asked_range: client().open(address, asked_range))
    osd.PROXY = proxy
    kodi.home().setProperty(kodi.PROXY, proxy.address)
    return proxy


def run():
    monitor = xbmc.Monitor()
    kodi.token()  # notes which server gave a token kept by an older Kodeck, before its address may change
    proxy = start_proxy()
    threading.Thread(target=housekeeping, daemon=True).start()
    try:
        tracker = Tracker()
        while not monitor.waitForAbort(1):
            tracker.sample()
        tracker.close_controls()
        tracker.report()
        if tracker.sending is not None:
            tracker.sending.join(5)  # Kodi stopped playback as it shuts down: let that last position reach Tapedeck
    finally:
        kodi.home().clearProperty(kodi.PROXY)  # what no longer answers must not be asked to play
        proxy.close()
