"""Emotes and badges in the player's chat, as Tapedeck's web app shows them: the platforms' own emotes (Twitch's by their
place in a message, YouTube's custom emoji and Kick's emotes by name) and, where wanted, the third-party ones a channel
has on 7TV, BetterTTV and FrankerFaceZ (Twitch; 7TV for Kick too), by name; Twitch's badges, and YouTube's for a
channel's members. Their pictures are fetched once and kept in a folder: GIFs for animated ones, since Kodi plays
animated GIFs but neither animated WebP nor APNG, and still pictures where animation is off. Nothing here imports Kodi:
fetching is handed in."""

import json
import os
import re
import struct
import threading
import time
from urllib.parse import quote

from .files import EXTENSIONS, extension, file_name, tidy, used, write
from .items import KODI_TAGS
from .services import built_in

ALL, PLATFORM, OFF = "all", "platform", "off"  # the setting chat_emotes: which emotes are pictures
SETS_FOR = 6 * 3600  # seconds a channel's third-party emotes are kept before they are asked for again
FAILED_AGAIN = 600  # seconds before a list that failed (a service down) is asked for again
KEEP_FOR = 30 * 86400  # seconds a picture or list nobody used is kept on disk
KEEP_LISTS = 30  # lists kept in memory, those used last: a big channel's takes a quarter of a megabyte
KEEP_PICTURES = 2000  # pictures' paths and sizes kept in memory, half a megabyte
TWITCH = "https://static-cdn.jtvnw.net/emoticons/v2/%s/%s/dark/2.0"
WORDS = re.compile(r"(\s+|:[\w-]+:)")  # YouTube's emoji can follow each other without a blank (":a::b:")


class Emote:
    """A picture by its address; its size, where the service says it, else once its picture is here."""

    __slots__ = ("url", "width", "height")

    def __init__(self, url, width=None, height=None):
        self.url, self.width, self.height = url, width, height

    def __eq__(self, other):
        return isinstance(other, Emote) and self.url == other.url

    def __hash__(self):
        return hash(self.url)

    def __repr__(self):
        return "Emote(%r)" % self.url


def sources(platform, user_id):
    """`(url, reader)` of the third-party lists for a channel, the global ones first: a channel's own come later and
    win a name both have, 7TV's last. Each service's only where it is at home, and none for a channel of an extension's,
    where they would make pictures of ordinary words ("Clap")."""
    found = [(url, reader) for url, reader, homes in (
        ("https://api.frankerfacez.com/v1/set/global", ffz, ("twitch",)),
        ("https://api.betterttv.net/3/cached/emotes/global", bttv, ("twitch", "youtube")),
        ("https://7tv.io/v3/emote-sets/global", seventv, ("twitch", "youtube", "kick"))) if platform in homes]
    user_id = quote(str(user_id or ""), safe="")
    if user_id and platform == "twitch":
        found += [("https://api.frankerfacez.com/v1/room/id/%s" % user_id, ffz),
                  ("https://api.betterttv.net/3/cached/users/twitch/%s" % user_id, bttv)]
    if user_id and platform in ("twitch", "kick"):
        found.append(("https://7tv.io/v3/users/%s/%s" % (platform, user_id), seventv))
    return found


def seventv(answer, animated):
    """7TV's emote set (a user's has it under `emote_set`): GIF where animated, else PNG (still WebP for an animated one
    while animation is off: 7TV has no PNG of those, and Kodi shows a WebP's first frame)."""
    emotes = {}
    found = (answer or {}).get("emote_set") or answer or {}
    for item in found.get("emotes") or []:
        data = item.get("data") or {}
        host = data.get("host") or {}
        files = {f.get("name"): f for f in host.get("files") or []}
        moving = bool(data.get("animated"))
        name = "2x.gif" if moving and animated else "2x.webp" if moving else "2x.png"
        chosen = files.get(name) or files.get("2x.webp")
        if not item.get("name") or not host.get("url") or not chosen:
            continue
        url = host["url"] if host["url"].startswith("http") else "https:" + host["url"]
        emotes[item["name"]] = Emote("%s/%s" % (url, chosen["name"]), chosen.get("width"), chosen.get("height"))
    return emotes


def bttv(answer, animated):
    """BetterTTV's global list, or a channel's (its own and those shared with it): `2x` is a GIF where animated."""
    listed = answer if isinstance(answer, list) else (answer or {}).get("channelEmotes", []) + \
        (answer or {}).get("sharedEmotes", [])
    emotes = {}
    for item in listed:
        if item.get("code") and item.get("id"):
            suffix = "" if item.get("animated") and animated else ".png"
            emotes[item["code"]] = Emote("https://cdn.betterttv.net/emote/%s/2x%s" % (quote(str(item["id"]), safe=""), suffix))
    return emotes


def ffz(answer, animated):
    """FrankerFaceZ's sets: still pictures (its animated ones are WebP, which Kodi doesn't play)."""
    emotes = {}
    for found in ((answer or {}).get("sets") or {}).values():
        for item in found.get("emoticons") or []:
            urls = item.get("urls") or {}
            url = urls.get("2") or urls.get("1")
            if item.get("name") and url:
                url = url if url.startswith("http") else "https:" + url
                emotes[item["name"]] = Emote(url, item.get("width"), item.get("height"))
    return emotes


def badge_pictures(answer):
    """The pictures of Twitch's badges by the name a message has for each, as Tapedeck tells them (`{"subscriber/12":
    {"url": …, "title": …}}`). ValueError for none: the channel isn't on Twitch, or Twitch couldn't be asked just now."""
    found = {name: Emote(badge["url"]) for name, badge in (answer or {}).items() if badge.get("url")}
    if not found:
        raise ValueError("no badges")
    return found


def twitch(emote_id, animated):
    return Emote(TWITCH % (quote(emote_id, safe=""), "default" if animated else "static"))


def pieces(message, named, animated):
    """The message's text in pieces: `(text, None)` for words and blanks, `(name, Emote)` for an emote; Twitch's own by
    the places its `emotes` tag gives ("id:0-4,6-10/id:…", in code points), YouTube's and Kick's by its `emoji`, others
    by `named` (a name's Emote)."""
    chars = list(message.get("text") or "")
    places = []
    for group in (message.get("emotes") or "").split("/"):
        emote_id, _, ranges = group.partition(":")
        for span in ranges.split(",") if emote_id else []:
            start, _, end = span.partition("-")
            if start.isdigit() and end.isdigit() and int(start) <= int(end) < len(chars):
                places.append((int(start), int(end), emote_id))
    places.sort()
    emoji = message.get("emoji") or {}
    found, at = [], 0

    def words(text):
        # Kodi's tags go while they are whole: word by word, one with a blank in it isn't known for one any more
        for word in WORDS.split(KODI_TAGS.sub("", text)):
            if not word:
                continue
            url = emoji.get(word) if isinstance(emoji, dict) else None
            emote = Emote(url) if isinstance(url, str) and url.startswith("http") else named.get(word)
            found.append((word, emote) if emote is not None else (word, None))

    for start, end, emote_id in places:
        if start < at:
            continue  # overlapping places: the first counts
        words("".join(chars[at:start]))
        found.append(("".join(chars[start:end + 1]), twitch(emote_id, animated)))
        at = end + 1
    words("".join(chars[at:]))
    return found


def picture_size(data):
    """`(width, height)` of a PNG, GIF, WebP or JPEG picture; None for another."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
        return struct.unpack("<HH", data[6:10])
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP" and len(data) >= 30:
        kind = data[12:16]
        if kind == b"VP8X":
            return (1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little"))
        if kind == b"VP8 ":
            width, height = struct.unpack("<HH", data[26:30])
            return width & 0x3FFF, height & 0x3FFF
        if kind == b"VP8L" and len(data) >= 25:
            bits = int.from_bytes(data[21:25], "little")
            return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if data[:2] == b"\xff\xd8":
        at = 2
        while at + 9 < len(data):
            if data[at] != 0xFF:
                return None
            if data[at + 1] == 0xFF:
                at += 1  # a marker may have any number of these before it
                continue
            marker, length = data[at + 1], struct.unpack(">H", data[at + 2:at + 4])[0]
            if marker in (0xC0, 0xC1, 0xC2):
                height, width = struct.unpack(">HH", data[at + 5:at + 9])
                return width, height
            at += 2 + length
    return None


def remember(known, key, value, most):
    """Keeps `value` in a dict of what was used last, `most` of them."""
    known.pop(key, None)
    known[key] = value
    while len(known) > most:
        del known[next(iter(known))]


def forget_old(folder):
    """Removes the pictures and lists nobody used for KEEP_FOR."""
    for place in (folder, os.path.join(folder, "lists")):
        tidy(place, KEEP_FOR)


class Emotes:
    """A recording's emotes and badges for the player's chat. `fetch_json(url)` and `fetch_bytes(url)` ask the network,
    `fetch_badges()` Tapedeck (and raise for what fails), `folder` keeps the pictures and lists. `named` is ready once
    `load_sets` ran, `twitch_badges` once `load_badges` did (`lists` counts both); a picture is ready once
    `load_pictures` has it (`generation` counts those, and the ones that failed).

    What was fetched once is kept on disk, so that another recording, or Kodi started anew, asks the services only
    for what it hasn't got: a picture for good (its address names its version), a channel's lists for SETS_FOR.
    What nobody used for KEEP_FOR goes (see forget_old)."""

    # for every player while Kodi runs, the one used last at the end (see remember)
    LISTS = {}  # (url, animated): (when, emotes, whether it came)
    PICTURES = {}  # url: (path, width, height)
    SHARED_LOCK = threading.Lock()

    def __init__(self, entry, which, animated, folder, fetch_json, fetch_bytes, fetch_badges, clock=time.time):
        self.which, self.animated, self.folder = which, animated, folder
        self.fetch_json, self.fetch_bytes, self.fetch_badges, self.clock = fetch_json, fetch_bytes, fetch_badges, clock
        self.login = entry.get("login") or ""
        self.platform = built_in(self.login)
        self.user_id = entry.get("user_id")
        self.named = {}
        self.twitch_badges = None  # "subscriber/12": Emote; None until Tapedeck was asked
        self.ready = {}  # url: (path, width, height)
        self.failed = set()
        self.wanted = []
        self.lock = threading.Lock()
        self.generation = 0  # counts the pictures that came, and those that won't
        self.lists = 0  # counts the times the lists came

    def load_badges(self):
        """The pictures of Twitch's badges, where the recording's chat has any: the channel's own and those all of Twitch
        has, which Tapedeck knows."""
        if self.which == OFF:
            return
        self.twitch_badges = self.listed("badges of %s" % self.login, lambda: badge_pictures(self.fetch_badges()))
        self.count_list()

    def load_sets(self):
        """The third-party emotes of the recording's channel, where wanted."""
        if self.which != ALL:
            return
        named = {}
        for url, reader in sources(self.platform, self.user_id):
            named.update(self.listed(url, lambda url=url, reader=reader: reader(self.fetch_json(url), self.animated)))
        self.named = named
        self.count_list()

    def count_list(self):
        with self.lock:  # badges and emotes come on two threads
            self.lists += 1

    def listed(self, name, ask):
        """The list of that name: from memory, else from disk, else what `ask()` gives, kept on both. One that fails is
        empty, and asked for again after FAILED_AGAIN."""
        key = (name, self.animated)
        with self.SHARED_LOCK:
            kept = self.LISTS.get(key)
        if not self.fresh(kept):
            kept = self.read_list(key)
        if not self.fresh(kept):
            try:
                kept = (self.clock(), ask(), True)
                self.write_list(key, kept)
            except Exception:  # a service that is down, or no such channel there: its names stay words
                kept = (self.clock(), {}, False)
        with self.SHARED_LOCK:
            remember(self.LISTS, key, kept, KEEP_LISTS)
        return kept[1]

    def fresh(self, kept):
        return kept is not None and self.clock() - kept[0] < (SETS_FOR if kept[2] else FAILED_AGAIN)

    def list_path(self, key):
        name, animated = key
        return os.path.join(self.folder, "lists", "%s-%s.json" % (file_name(name), "a" if animated else "s"))

    def read_list(self, key):
        try:
            with open(self.list_path(key), encoding="utf-8") as f:
                kept = json.load(f)
            return (float(kept["at"]), {name: Emote(*found) for name, found in kept["emotes"].items()}, True)
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def write_list(self, key, kept):
        path = self.list_path(key)
        try:
            write(path, json.dumps({
                "at": kept[0], "emotes": {name: [e.url, e.width, e.height] for name, e in kept[1].items()},
            }).encode("utf-8"))
        except OSError:
            pass  # kept in memory all the same

    def pieces(self, message):
        if self.which == OFF:
            return [(message.get("text") or "", None)]
        return pieces(message, self.named, self.animated)

    def badges(self, message):
        """The message's badges, `(name, Emote)`: Twitch's have a picture each, and a YouTube member's comes with the
        message. None for one without (Kick and Tapedeck's extensions only name theirs), or whose picture failed. Until
        Tapedeck was asked, each of Twitch's may have one: an Emote without an address."""
        found = []
        for badge in (message.get("badges") or "").split(","):
            name, emote = badge.split("/")[0], None
            if not name:
                continue
            if self.which != OFF and not message.get("src"):
                emote = Emote("") if self.twitch_badges is None else self.twitch_badges.get(badge)
            elif self.which != OFF and name == "member":
                own = message.get("badge")
                url = own.get("url") if isinstance(own, dict) else None
                emote = Emote(url) if isinstance(url, str) and url.startswith("http") else None
            found.append((name, None if emote is not None and emote.url in self.failed else emote))
        return found

    def picture(self, emote):
        """`(path, width, height)` of an emote's or a badge's picture once it is here, else None."""
        return self.ready.get(emote.url)

    def want(self, messages):
        """Notes the pictures the messages need that aren't here; whether there are any to fetch."""
        with self.lock:
            for message in messages:
                for _, emote in self.pieces(message) + self.badges(message):
                    if emote is not None and emote.url and emote.url not in self.ready \
                            and emote.url not in self.failed and emote.url not in self.wanted:
                        self.wanted.append(emote.url)
            return bool(self.wanted)

    def load_pictures(self):
        """Gets the pictures wanted, one after another, on as many threads as run this: one kept from before, else
        fetched; an emote whose picture fails stays a word."""
        while True:
            with self.lock:
                if not self.wanted:
                    return
                url = self.wanted.pop(0)
            try:
                found = self.kept_picture(url) or self.fetch_picture(url)
                with self.SHARED_LOCK:
                    remember(self.PICTURES, url, found, KEEP_PICTURES)
                with self.lock:
                    self.ready[url] = found
                    self.generation += 1
            except Exception:
                with self.lock:
                    self.failed.add(url)
                    self.generation += 1

    def kept_picture(self, url):
        """A picture this Kodi has: in memory, or on disk from before (whose time of use is noted, see tidy)."""
        with self.SHARED_LOCK:
            found = self.PICTURES.get(url)
            if found:
                remember(self.PICTURES, url, found, KEEP_PICTURES)
        if found and os.path.exists(found[0]):
            return found
        for suffix in EXTENSIONS.values():
            path = os.path.join(self.folder, file_name(url) + suffix)
            try:
                with open(path, "rb") as f:
                    size = picture_size(f.read(1 << 16))
            except OSError:
                continue
            if size and size[0] and size[1]:
                used(path)
                return path, size[0], size[1]
        return None

    def fetch_picture(self, url):
        data = self.fetch_bytes(url)
        size = picture_size(data)
        suffix = extension(data)
        if not size or not suffix or not size[0] or not size[1]:
            raise ValueError("not a picture")
        path = os.path.join(self.folder, file_name(url) + suffix)
        write(path, data)
        return path, size[0], size[1]
