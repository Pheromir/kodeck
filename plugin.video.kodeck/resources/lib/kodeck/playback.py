"""What Kodi plays for a recording, for the plugin's lists and Kodeck's own window alike."""

import json
import os
import threading
import time
from urllib.parse import urlencode
from urllib.request import urlopen

import xbmc
import xbmcgui

from . import api, files, items, kodi, pickers

FANART = os.path.join(kodi.PATH, "fanart.jpg")
THUMB_TIMEOUT = 3  # seconds a recording's start waits for its picture at most
ADAPTIVE = "inputstream.adaptive"
ADAPTIVE_DECLINED = "kodeck.adaptive.declined"  # home window property: asked since Kodi started, and it was a no


def save_subtitles(client, history_id):
    folder = kodi.temp_dir()
    files.tidy(folder, files.DAY)  # those of recordings played before
    path = os.path.join(folder, "%d.vtt" % history_id)
    files.write(path, client.request("GET", "/history/%d/subtitles.vtt" % history_id, raw=True))
    return path


def adaptive():
    """Whether inputstream.adaptive can play a running recording: only it lets one pause it and go back in it, Kodi's
    own HLS reader plays it live only. One that is missing (LibreELEC doesn't bring it) Kodi offers to install from
    its repository; one that is turned off is turned on, once the viewer agrees. A no holds until Kodi starts again,
    so the question doesn't come with every running recording."""
    if xbmc.getCondVisibility("System.AddonIsEnabled(%s)" % ADAPTIVE):
        return True
    home = kodi.home()
    if home.getProperty(ADAPTIVE_DECLINED):
        return False
    if xbmc.getCondVisibility("System.HasAddon(%s)" % ADAPTIVE):
        if pickers.confirm("Kodeck", kodi.t(30531), kodi.t(30214), kodi.t(30215)):
            answer = kodi.rpc("Addons.SetAddonEnabled", addonid=ADAPTIVE, enabled=True)
            kodi.log("Turning %s on for running recordings: %s" % (ADAPTIVE, answer.get("result", answer.get("error"))))
            if answer.get("result") == "OK":
                return True
    else:
        kodi.log("%s is missing: asking to install it for running recordings" % ADAPTIVE)
        xbmc.executebuiltin("InstallAddon(%s)" % ADAPTIVE, True)
        if xbmc.getCondVisibility("System.AddonIsEnabled(%s)" % ADAPTIVE):
            return True
    kodi.log("Without %s the running recording plays live only" % ADAPTIVE, xbmc.LOGWARNING)
    home.setProperty(ADAPTIVE_DECLINED, "1")
    return False


def served(form, history_id):
    """The service's address for what plays (see localserver.py), so that Kodi doesn't get to see the token; None while
    the service doesn't run."""
    address = kodi.home().getProperty(kodi.PROXY)
    if not address:
        kodi.log("Kodeck's service doesn't run: Kodi asks Tapedeck itself, with the token", xbmc.LOGWARNING)
        return None
    return "%s/%s/%d.%s" % (address, form, history_id, "mp4" if form == "media" else "m3u8")


def playable_item(client, entry, snapshot=False):
    """A ListItem that plays `entry` (a `/history/{id}` answer) through the service. A running recording plays live, or
    with `snapshot` as it is now, which seeks into its earlier parts too."""
    history_id = entry["id"]
    live = items.is_live(entry)
    if live and adaptive():
        path = served("snapshot" if snapshot else "live", history_id)
        item = xbmcgui.ListItem(path=path or client.url("/history/%d/live.m3u8" % history_id), offscreen=True)
        item.setProperty("inputstream", "inputstream.adaptive")
        if not path:
            item.setProperty("inputstream.adaptive.manifest_headers", client.header_string())
            item.setProperty("inputstream.adaptive.stream_headers", client.header_string())
    else:
        # without inputstream.adaptive, Kodi's own HLS reader; headers after the pipe it takes for every segment too
        path = served("stream" if live else "media", history_id) or client.kodi_url(
            "/history/%d/%s" % (history_id, "live.m3u8" if live else "media"))
        item = xbmcgui.ListItem(path=path, offscreen=True)
    item.setMimeType("application/vnd.apple.mpegurl" if live else "video/mp4")
    item.setContentLookup(False)
    now = int(time.time())
    shown = items.describe(entry, kodi.t, now)
    tag = item.getVideoInfoTag()
    tag.setMediaType("video")
    tag.setTitle(shown["label"])
    tag.setPlot(shown["plot"])
    tag.setStudios([shown["channel"]])
    thumb_path, version = items.thumbnail_path(entry, now)
    # for Kodi's remotes and widgets, which show what plays; mostly it is here from the tile already
    thumb = kodi.pictures().fetch(client, client.url(thumb_path, v=version), live, THUMB_TIMEOUT)
    item.setArt({"thumb": thumb, "fanart": FANART} if thumb else {"fanart": FANART})
    if shown["transcript"]:
        try:
            item.setSubtitles([save_subtitles(client, history_id)])
        except (api.ApiError, api.Unreachable, OSError) as e:
            kodi.log("No subtitles for %d: %s" % (history_id, e), xbmc.LOGWARNING)
    return item


def prepare(entry):
    """Has the service fetch the beginning of a saved recording's file while its page is open (see heads.py)."""
    address = kodi.home().getProperty(kodi.PROXY)
    if not address or items.is_live(entry):
        return

    def ask():
        try:
            urlopen("%s/ahead/%d.mp4" % (address, entry["id"]), timeout=2).close()
        except OSError as e:
            kodi.log("Preparing %d: %s" % (entry["id"], e), xbmc.LOGDEBUG)
    threading.Thread(target=ask, daemon=True).start()


def check(client, entry):
    """Asks Tapedeck for the first byte of what is about to play, and raises what stands in the way: Kodi would say no
    more than that playback failed, in a box of its own."""
    path = "/history/%d/%s" % (entry["id"], "live.m3u8" if items.is_live(entry) else "media")
    client.open(client.url(path), None if items.is_live(entry) else "bytes=0-0").close()


def announce(entry, offset=None, snapshot=False):
    """Tells the service which recording starts, so it can save where playback stops; for a running recording also
    where to go once it plays (its live playlist starts where it is now) and whether it plays as a snapshot."""
    started = {"id": entry["id"], "live": items.is_live(entry)}
    if started["live"] and offset:
        started["from"] = offset
    if snapshot:
        started["snapshot"] = True
    kodi.home().setProperty(kodi.PLAYING, json.dumps(started))


def start(entry, offset=None, snapshot=False):
    """Plays `entry` from Kodeck's window or player, from `offset` seconds when given, through the plugin's address,
    which resolves to what plays (router.play). Kodi keeps what it saves about a played item under the address it is
    asked to play, and the service's is another with every start of Kodi."""
    query = {"id": entry["id"]}
    if offset:
        query["from"] = "%.1f" % offset
    if snapshot:
        query["snapshot"] = "1"
    address = "plugin://%s/play?%s" % (kodi.ID, urlencode(query))
    item = xbmcgui.ListItem(path=address, offscreen=True)
    if offset and (snapshot or not items.is_live(entry)):
        # Kodi keeps the start of the item it was asked to play for what the address resolves to
        item.setProperty("StartOffset", "%.1f" % offset)
    xbmc.Player().play(address, item)
