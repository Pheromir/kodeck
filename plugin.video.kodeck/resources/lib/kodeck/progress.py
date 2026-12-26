"""The service: tells Tapedeck where playback of one of its recordings stopped, opens Kodeck's player over what it
plays, and serves what Kodi plays (see localserver.py)."""

import json
import os
import threading
import time

import xbmc

from . import emotes, files, heads, kodi, localserver, osd, pictures, session, steady
from .api import ApiError, Unreachable
from .worker import Worker

REPORT_EVERY = 30
TIDY_EVERY = files.DAY
SETTINGS_FOR = 2.0  # seconds a request takes the settings as they were: a running recording has thousands an hour
# what the address of a recording that plays has in it (see localserver.py)
PLAYED = ("/media/%d.mp4", "/live/%d.m3u8", "/snapshot/%d.m3u8", "/stream/%d.m3u8")


class Tracker(xbmc.Player):
    def __init__(self):
        super().__init__()
        self.session = None  # Kodeck's own controls over the video
        # tells Tapedeck where playback is, one after the other, so that the last one counts
        self.sender = Worker(lambda key, e: kodi.log("Saving a position: %s: %s" % (type(e).__name__, e), xbmc.LOGERROR))
        self.sender.start()
        self.reset()

    def reset(self):
        self.history_id = None
        self.position = None  # not known until the first look: a stop before it must not save 0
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
        if not any(name % started["id"] in playing for name in PLAYED):
            return
        if kodi.setting_bool("own_player"):
            self.session = session.Session(started["id"], start_at=started.get("from"),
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

    def report(self):
        """Tells Tapedeck where playback is, without waiting for the answer: a slow network would hold up what Kodi has
        to say next, such as that another recording started, whose player is to open."""
        if self.history_id is None or self.position is None or not kodi.setting_bool("report_progress"):
            return
        self.reported_at = time.monotonic()
        history_id, position = self.history_id, round(self.position, 1)
        if position == self.reported:
            return
        self.reported = position
        self.sender.submit((history_id, position), lambda: self.send(history_id, position))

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
        self.report()
        self.reset()

    def onPlayBackEnded(self):
        self.onPlayBackStopped()

    def onPlayBackError(self):
        self.onPlayBackStopped()


def tidy(beginnings):
    """What is in the add-on's folder for a while only: nobody asks for it after a day (subtitles, the player's
    pictures left by a Kodi that ended meanwhile), Tapedeck's pictures, the chat's emotes and recordings' `beginnings`
    (heads.Heads) after thirty."""
    files.tidy(kodi.temp_dir(), files.DAY)
    pictures.tidy(os.path.join(kodi.temp_dir(), "pictures"))
    emotes.forget_old(os.path.join(kodi.temp_dir(), "emotes"))
    beginnings.forget_old(pictures.KEEP_FOR)


def housekeeping(beginnings, first=True):
    """As Kodi starts, and once a day: a device that sleeps rather than goes off runs it for weeks. On a thread of its
    own."""
    try:
        tidy(beginnings)
        if first:
            kodi.forget_addresses()
    except Exception as e:  # none of it is needed to play
        kodi.log("Tidying up: %s: %s" % (type(e).__name__, e), xbmc.LOGWARNING)


def start_proxy():
    """What Kodi plays, at an address the plugin finds (kodi.service_address): `(the server, what it reads from)`."""

    def fetch(history_id):
        client = kodi.client(SETTINGS_FOR)
        return client.request("GET", "/history/%d/live.m3u8" % history_id, raw=True).decode("utf-8")

    def base(history_id):
        return kodi.client(SETTINGS_FOR).url("/history/%d/" % history_id)

    def ask(address, asked_range, deadline=None):
        return kodi.client(SETTINGS_FOR).open(address, asked_range, deadline)

    source = steady.Source(ask, lambda text: kodi.log(text, xbmc.LOGWARNING))
    beginnings = heads.Heads(os.path.join(kodi.temp_dir(), "heads"), source.open,
                             lambda text: kodi.log(text, xbmc.LOGDEBUG))
    proxy = localserver.Proxy(fetch, base, source.open, heads=beginnings)
    osd.PROXY = proxy
    kodi.note_service(proxy.port, proxy.secret)
    return proxy, source


def run():
    monitor = xbmc.Monitor()
    kodi.token()  # notes which server gave a token kept by an older Kodeck, before its address may change
    proxy, source = start_proxy()
    errors, tidied_at = kodi.Errors("Service"), time.time()
    threading.Thread(target=housekeeping, args=(proxy.heads,), daemon=True).start()
    try:
        tracker = Tracker()
        while not monitor.waitForAbort(1):
            try:
                tracker.sample()
                if time.time() - tidied_at >= TIDY_EVERY and not tracker.isPlayingVideo():
                    tidied_at = time.time()
                    threading.Thread(target=housekeeping, args=(proxy.heads, False), daemon=True).start()
            except Exception:  # whatever went wrong in one look: nothing plays through Kodeck without the service
                errors.note()
        tracker.close_controls()
        tracker.report()
        tracker.sender.wait(3)  # Kodi stopped playback as it shuts down: let that last position reach Tapedeck
        tracker.sender.stop()
    finally:
        source.stop()
        kodi.clear_toast()
        kodi.forget_service()
        proxy.close()
