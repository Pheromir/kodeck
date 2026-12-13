import time
from urllib.parse import parse_qsl, urlencode, urlsplit

import xbmc
import xbmcgui
import xbmcplugin

from . import api, device, gui, items, kodi, link, playback

BASE = "plugin://%s/" % kodi.ID
FANART = playback.FANART
LIVE_COLOR = "FFE5484D"
MENU = [
    (30010, "recordings", {}, "DefaultInProgressShows.png"),
    (30011, "continue", {}, "DefaultRecentlyAddedEpisodes.png"),
    (30012, "history", {}, "DefaultVideo.png"),
    (30013, "history", {"starred": "true"}, "DefaultFavourites.png"),
    (30014, "channels", {}, "DefaultTVShows.png"),
    (30015, "search", {}, "DefaultAddonsSearch.png"),
]


def plugin_url(route, **params):
    query = urlencode([(k, v) for k, v in params.items() if v not in (None, "")])
    return BASE + route + ("?" + query if query else "")


def ask_address():
    """The server's address, asked for the first time; None when the viewer gives none."""
    address = api.normalize_base(xbmcgui.Dialog().input(kodi.t(30101), "https://"))
    if not urlsplit(address).netloc:
        return None
    kodi.set_setting("server_url", address)
    return address


def connect():
    """A client the server answers, linking this device first where it has to; None when the viewer gives up."""
    if not kodi.setting("server_url").strip() and not ask_address():
        return None
    client = kodi.client()
    if client.token:
        return client
    if not device.needs_link(client.get("/auth/me")):
        return client
    return kodi.client() if link.link(client) else None


def folder(handle, label, url, icon, plot=None):
    item = xbmcgui.ListItem(label, offscreen=True)
    item.setArt({"icon": icon, "thumb": icon, "fanart": FANART})
    if plot:
        item.getVideoInfoTag().setPlot(plot)
    xbmcplugin.addDirectoryItem(handle, url, item, True)


def show_root(client, handle, params):
    if not kodi.setting_bool("classic_view"):
        # Kodi waits for a listing until this ends: end it first, or its busy dialog sits over the window
        xbmcplugin.endOfDirectory(handle, succeeded=False)
        gui.open_window(client)
        return
    for string_id, route, query, icon in MENU:
        folder(handle, kodi.t(string_id), plugin_url(route, **query), icon)
    xbmcplugin.endOfDirectory(handle)


def entry_item(client, entry, now):
    shown = items.describe(entry, kodi.t, now)
    label = shown["label"]
    if shown["live"]:
        label = "[COLOR %s]%s[/COLOR]  %s" % (LIVE_COLOR, kodi.t(30400), label)
    item = xbmcgui.ListItem(label, offscreen=True)
    tag = item.getVideoInfoTag()
    tag.setMediaType("video")
    tag.setTitle(label)
    tag.setPlot(shown["plot"])
    tag.setDuration(shown["duration"])
    tag.setDateAdded(shown["date_added"])
    tag.setPremiered(shown["premiered"])
    tag.setStudios([shown["channel"]])
    tag.setPlaycount(1 if shown["watched"] else 0)
    if shown["resume"]:
        tag.setResumePoint(*shown["resume"])
    path, version = items.thumbnail_path(entry, now)
    thumb = client.kodi_url(path, v=version)
    item.setArt({"thumb": thumb, "icon": thumb, "fanart": FANART})
    item.setProperty("IsPlayable", "true")
    return item


def list_entries(client, handle, entries, next_page=None):
    now = int(time.time())
    xbmcplugin.setContent(handle, "videos")
    for entry in entries:
        xbmcplugin.addDirectoryItem(handle, plugin_url("play", id=entry["id"]), entry_item(client, entry, now), False)
    if next_page:
        folder(handle, kodi.t(30016), next_page, "DefaultFolder.png")
    xbmcplugin.addSortMethod(handle, xbmcplugin.SORT_METHOD_UNSORTED)
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def show_recordings(client, handle, params):
    list_entries(client, handle, [items.from_recording(r) for r in client.get("/recordings")])


def show_continue(client, handle, params):
    list_entries(client, handle, client.get("/continue"))


def show_history(client, handle, params):
    limit = kodi.setting_int("page_size") or 50
    filters = {k: params.get(k) for k in ("login", "q", "starred")}
    entries = client.get("/history", status="done,recording", limit=limit, before=params.get("before"), **filters)
    before = items.next_before(entries, limit)
    list_entries(client, handle, entries, plugin_url("history", before=before, **filters) if before else None)


def show_channels(client, handle, params):
    for channel in items.channels(client.get("/channels"), client.get("/unscheduled")):
        item = xbmcgui.ListItem(channel["name"], offscreen=True)
        picture = items.picture(client, channel["picture"]) or "DefaultActor.png"
        item.setArt({"thumb": picture, "icon": picture, "fanart": FANART})
        item.getVideoInfoTag().setPlot(kodi.recordings_text(channel["recordings"]))
        xbmcplugin.addDirectoryItem(handle, plugin_url("history", login=channel["login"]), item, True)
    xbmcplugin.addSortMethod(handle, xbmcplugin.SORT_METHOD_LABEL_IGNORE_THE)
    xbmcplugin.endOfDirectory(handle)


def show_search(client, handle, params):
    query = xbmcgui.Dialog().input(kodi.t(30017)).strip()
    xbmcplugin.endOfDirectory(handle, succeeded=False)
    if query:
        # as a folder of its own, so going back from the results doesn't open the keyboard again
        xbmc.executebuiltin("Container.Update(%s)" % plugin_url("history", q=query))


def seconds(text):
    """A place in a video from an address's `from`; None for none or anything else."""
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return value if 0 < value < 10 ** 7 else None


def play(client, handle, params):
    """Resolves a recording to what Kodi plays. Kodeck's window and player start everything through here (see
    playback.start), with the place to start from as `from` (seconds: Kodi takes it from the item they play; in a
    running recording the player seeks to it once it plays) and `snapshot` for a running recording's snapshot (see
    liveproxy.py)."""
    try:
        history_id = int(params.get("id", ""))
    except ValueError:
        fail(handle, "play")
        return
    entry = client.get("/history/%d" % history_id)
    snapshot = params.get("snapshot") == "1"
    item = playback.playable_item(client, entry, snapshot)
    playback.announce(entry, seconds(params.get("from")), snapshot)
    xbmcplugin.setResolvedUrl(handle, True, item)


def relink():
    if not kodi.setting("server_url").strip() and not ask_address():
        return
    client = kodi.client()
    client.token = None
    try:
        if not client.get("/auth/me").get("protected"):
            xbmcgui.Dialog().ok(kodi.t(30200), kodi.t(30210))
            return
    except (api.ApiError, api.Unreachable) as e:
        xbmcgui.Dialog().ok(kodi.t(30200), kodi.explain(e))
        return
    link.link(client)


def unlink():
    kodi.set_setting("token", "")
    kodi.notify(kodi.t(30212))


VIEWS = {
    "": show_root,
    "recordings": show_recordings,
    "continue": show_continue,
    "history": show_history,
    "channels": show_channels,
    "search": show_search,
    "play": play,
}
ACTIONS = {"link": relink, "unlink": unlink}


def fail(handle, route):
    if route == "play":
        xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem(offscreen=True))
    else:
        xbmcplugin.endOfDirectory(handle, succeeded=False)


def run(argv):
    route = urlsplit(argv[0]).path.strip("/")
    if route in ACTIONS:
        ACTIONS[route]()
        return
    handle = int(argv[1])
    params = dict(parse_qsl(argv[2].lstrip("?")))
    try:
        client = connect() if route in VIEWS else None
        if client is None:
            fail(handle, route)
            return
        VIEWS[route](client, handle, params)
    except api.Unauthorized as e:
        fail(handle, route)
        kodi.set_setting("token", "")
        xbmcgui.Dialog().ok(kodi.t(30200), kodi.explain(e))
        if link.link(kodi.client()):
            xbmc.executebuiltin("Container.Refresh")
    except (api.ApiError, api.Unreachable) as e:
        kodi.log("%s failed: %s" % (route or "root", e), xbmc.LOGERROR)
        fail(handle, route)
        kodi.notify(kodi.explain(e), error=True)
