import time
from urllib.parse import parse_qsl, urlencode, urlsplit

import xbmc
import xbmcgui
import xbmcplugin

from . import api, device, gui, items, kodi, link, pickers, playback

ROOT = "plugin://%s" % kodi.ID
BASE = ROOT + "/"
FANART = playback.FANART
LIVE_COLOR = "FFE5484D"
PICTURES_WITHIN = 4  # seconds a list waits for pictures it hasn't got yet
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


def connect():
    """A client the server answers, linking this device first where it has to; None when the viewer gives up."""
    if not kodi.setting("server_url").strip() and not link.ask_address():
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


def leave_videos():
    """Has Kodi leave its Videos window, which it opened for Kodeck's list alone. As there is none, it goes to the root of
    Videos, and that would be what Back leads to from Kodeck's window."""
    until = time.monotonic() + 2
    while xbmc.getInfoLabel("Container.FolderPath").startswith(ROOT) and time.monotonic() < until:
        time.sleep(0.02)  # it is still on its way there
    xbmc.executebuiltin("Action(Back,videos)", True)


def open_window(handle):
    """Kodeck's own window, the device linked first where it has to be. What stands in the way is told in Kodeck's box,
    which leads to the address: without the window there are no settings to change it in."""
    # by a shortcut or a remote app; from a list of Kodi's, that is what it lists yet, and is there again afterwards
    straight = xbmc.getInfoLabel("Container.FolderPath").startswith(ROOT)
    # Kodi waits for a listing until this ends: end it first, or its busy dialog sits over the windows
    xbmcplugin.endOfDirectory(handle, succeeded=False)
    if straight:
        leave_videos()
    kodi.own_toasts = True
    while True:
        try:
            client = connect()
        except Exception as e:
            kodi.failed("Opening Kodeck", e)
            if pickers.confirm("Kodeck", kodi.explain(e), kodi.t(30217), kodi.t(30209)) and link.ask_address():
                continue
            return
        if client is not None:
            gui.open_window(client)
        return


def show_root(client, handle, params):
    for string_id, route, query, icon in MENU:
        folder(handle, kodi.t(string_id), plugin_url(route, **query), icon)
    xbmcplugin.endOfDirectory(handle)


def entry_item(entry, now, picture=None):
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
    item.setArt({"thumb": picture, "icon": picture, "fanart": FANART} if picture else {"fanart": FANART})
    item.setProperty("IsPlayable", "true")
    return item


def list_pictures(client, addresses):
    store = kodi.pictures()
    try:
        return store.fetch_all(client, addresses, PICTURES_WITHIN)
    finally:
        store.stop()


def list_entries(client, handle, entries, next_page=None):
    now = int(time.time())
    xbmcplugin.setContent(handle, "videos")
    addresses = {}
    for entry in entries:
        path, version = items.thumbnail_path(entry, now)
        addresses[entry["id"]] = client.url(path, v=version)
    pictures = list_pictures(client, addresses.values())
    for entry in entries:
        item = entry_item(entry, now, pictures.get(addresses[entry["id"]]))
        xbmcplugin.addDirectoryItem(handle, plugin_url("play", id=entry["id"]), item, False)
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
    channels = items.channels(client.get("/channels"), client.get("/unscheduled"))
    kodi.learn_services(client)
    addresses = [items.picture(client, channel["picture"]) for channel in channels]
    pictures = list_pictures(client, addresses)
    for channel, address in zip(channels, addresses):
        item = xbmcgui.ListItem(kodi.channel_text(channel["login"], channel["name"]), offscreen=True)
        picture = pictures.get(address) or "DefaultActor.png"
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
    localserver.py)."""
    try:
        history_id = int(params.get("id", ""))
    except ValueError:
        fail(handle, "play")
        return
    entry = kodi.handed_over(history_id) or client.get("/history/%d" % history_id)
    snapshot = params.get("snapshot") == "1"
    item = playback.playable_item(client, entry, snapshot)
    playback.announce(entry, seconds(params.get("from")), snapshot)
    kodi.hand_over(entry)  # for the player, which opens over it
    xbmcplugin.setResolvedUrl(handle, True, item)


VIEWS = {
    "": show_root,
    "recordings": show_recordings,
    "continue": show_continue,
    "history": show_history,
    "channels": show_channels,
    "search": show_search,
    "play": play,
}
ACTIONS = {"link": link.relink, "unlink": link.unlink}


def fail(handle, route):
    if route == "play":
        kodi.home().setProperty(kodi.PLAY_FAILED, "1")
        xbmcplugin.setResolvedUrl(handle, False, xbmcgui.ListItem(offscreen=True))
    else:
        xbmcplugin.endOfDirectory(handle, succeeded=False)


def run(argv):
    route = urlsplit(argv[0]).path.strip("/")
    if route in ACTIONS:
        ACTIONS[route]()
        return
    handle = int(argv[1])
    if not route and not kodi.setting_bool("classic_view"):
        open_window(handle)
        return
    params = dict(parse_qsl(argv[2].lstrip("?")))
    try:
        client = connect() if route in VIEWS else None
        if client is None:
            fail(handle, route)
            return
        VIEWS[route](client, handle, params)
    except api.Unauthorized as e:
        fail(handle, route)
        if link.again(e):
            xbmc.executebuiltin("Container.Refresh")
    except playback.NoService:
        kodi.log("Kodeck's service doesn't run: nothing plays without it", xbmc.LOGERROR)
        fail(handle, route)
        kodi.notify(kodi.t(30304), error=True)
    except Exception as e:
        kodi.failed(route or "root", e)
        fail(handle, route)
        kodi.notify(kodi.explain(e), error=True)
