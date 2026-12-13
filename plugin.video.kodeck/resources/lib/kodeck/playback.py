"""What Kodi plays for a recording, for the plugin's lists and Kodeck's own window alike."""

import json
import os
import time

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


def playable_item(client, entry):
    """A ListItem that plays `entry` (a `/history/{id}` answer) with the device's token."""
    history_id = entry["id"]
    live = items.is_live(entry)
    if live and xbmc.getCondVisibility("System.AddonIsEnabled(inputstream.adaptive)"):
        item = xbmcgui.ListItem(path=client.url("/history/%d/live.m3u8" % history_id), offscreen=True)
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


def announce(entry):
    """Tells the service which recording starts, so it can save where playback stops."""
    kodi.home().setProperty(kodi.PLAYING, json.dumps({"id": entry["id"], "live": items.is_live(entry)}))


def start(client, entry, offset=None):
    """Plays `entry` from Kodeck's window, from `offset` seconds when given."""
    item = playable_item(client, entry)
    if offset:
        item.setProperty("StartOffset", "%.1f" % offset)
    announce(entry)
    xbmc.Player().play(item.getPath(), item)
