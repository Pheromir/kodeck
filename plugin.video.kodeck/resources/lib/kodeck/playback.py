"""What Kodi plays for a recording, for the plugin's lists and Kodeck's own window alike."""

import json
import os
import time
from urllib.parse import urlencode

import xbmc
import xbmcgui

from . import api, items, kodi

FANART = os.path.join(kodi.PATH, "fanart.jpg")


def save_subtitles(client, history_id):
    folder = kodi.temp_dir()
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "%d.vtt" % history_id)
    with open(path, "wb") as f:
        f.write(client.request("GET", "/history/%d/subtitles.vtt" % history_id, raw=True))
    return path


def adaptive():
    """Whether inputstream.adaptive can play a running recording: only it lets one pause it and go back in it, Kodi's
    own HLS reader plays it live only. One that is missing (LibreELEC doesn't bring it) Kodi offers to install from
    its repository, asking first; one that is installed but off is turned on."""
    if xbmc.getCondVisibility("System.AddonIsEnabled(inputstream.adaptive)"):
        return True
    if not xbmc.getCondVisibility("System.HasAddon(inputstream.adaptive)"):
        kodi.log("inputstream.adaptive is missing: asking to install it for running recordings")
        xbmc.executebuiltin("InstallAddon(inputstream.adaptive)", True)
        if not xbmc.getCondVisibility("System.HasAddon(inputstream.adaptive)"):
            kodi.log("inputstream.adaptive not installed: the running recording plays live only", xbmc.LOGWARNING)
            return False
        if xbmc.getCondVisibility("System.AddonIsEnabled(inputstream.adaptive)"):
            return True
    answer = json.loads(xbmc.executeJSONRPC(json.dumps({
        "jsonrpc": "2.0", "id": 1, "method": "Addons.SetAddonEnabled",
        "params": {"addonid": "inputstream.adaptive", "enabled": True},
    })))
    kodi.log("Turning inputstream.adaptive on for running recordings: %s" % answer.get("result", answer.get("error")))
    return answer.get("result") == "OK"


def proxy_url(history_id, snapshot=False):
    """The service's playlist for a running recording (see liveproxy.py), None while the service doesn't run."""
    port = kodi.home().getProperty(kodi.PROXY)
    if not port:
        return None
    return "http://127.0.0.1:%s/%s/%d.m3u8" % (port, "snapshot" if snapshot else "live", history_id)


def playable_item(client, entry, snapshot=False):
    """A ListItem that plays `entry` (a `/history/{id}` answer) with the device's token. A running recording plays
    live through the service's playlist, or with `snapshot` as it is now, which seeks into its earlier parts too."""
    history_id = entry["id"]
    live = items.is_live(entry)
    if live and adaptive():
        path = proxy_url(history_id, snapshot) or client.url("/history/%d/live.m3u8" % history_id)
        item = xbmcgui.ListItem(path=path, offscreen=True)
        item.setProperty("inputstream", "inputstream.adaptive")
        item.setProperty("inputstream.adaptive.manifest_headers", client.header_string())
        item.setProperty("inputstream.adaptive.stream_headers", client.header_string())
    else:
        # without inputstream.adaptive, Kodi's own HLS reader takes the headers after the pipe for every segment too
        path = "/history/%d/%s" % (history_id, "live.m3u8" if live else "media")
        item = xbmcgui.ListItem(path=client.kodi_url(path), offscreen=True)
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
    item.setArt({"thumb": client.kodi_url(thumb_path, v=version), "fanart": FANART})
    if shown["transcript"]:
        try:
            item.setSubtitles([save_subtitles(client, history_id)])
        except (api.ApiError, api.Unreachable, OSError) as e:
            kodi.log("No subtitles for %d: %s" % (history_id, e), xbmc.LOGWARNING)
    return item


def announce(entry, offset=None, snapshot=False):
    """Tells the service which recording starts, so it can save where playback stops; for a running recording also
    where to go once it plays (its live playlist starts where it is now) and whether it plays as a snapshot."""
    started = {"id": entry["id"], "live": items.is_live(entry)}
    if started["live"] and offset:
        started["from"] = offset
    if snapshot:
        started["snapshot"] = True
    kodi.home().setProperty(kodi.PLAYING, json.dumps(started))


def start(client, entry, offset=None, snapshot=False):
    """Plays `entry` from Kodeck's window or player, from `offset` seconds when given. A running recording goes
    through the plugin's address, which resolves to the service's playlist: Kodi keeps what it saves about a played
    item under the address it was asked to play, and asking the service's playlist for it when playback stops would
    keep Kodi waiting (it asks while the service can't answer)."""
    if items.is_live(entry):
        query = {"id": entry["id"]}
        if offset:
            query["from"] = "%.1f" % offset
        if snapshot:
            query["snapshot"] = "1"
        xbmc.Player().play("plugin://%s/play?%s" % (kodi.ID, urlencode(query)))
        return
    item = playable_item(client, entry)
    if offset:
        item.setProperty("StartOffset", "%.1f" % offset)
    announce(entry)
    xbmc.Player().play(item.getPath(), item)
