"""Emotes in the player's chat, as Tapedeck's web app shows them: the platforms' own (Twitch's by their place in a
message, YouTube's custom emoji by name) and, where wanted, the third-party ones a channel has on 7TV, BetterTTV and
FrankerFaceZ (Twitch; 7TV for Kick too), by name. Their pictures are fetched once and kept in a folder: GIFs for
animated ones, since Kodi plays animated GIFs but neither animated WebP nor APNG, and still pictures where animation
is off. Nothing here imports Kodi: fetching is handed in."""

import hashlib
import os
import re
import struct
import threading
import time

ALL, PLATFORM, OFF = "all", "platform", "off"  # the setting chat_emotes: which emotes are pictures
SETS_FOR = 6 * 3600  # seconds a channel's third-party emotes are kept before they are asked for again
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


def platform_of(login):
    """The recording's platform by its login, as Tapedeck tells them apart."""
    for prefix, platform in (("yt:", "youtube"), ("cb:", "chaturbate"), ("kick:", "kick"), ("web:", "other")):
        if (login or "").startswith(prefix):
            return platform
    return "twitch"


def sources(platform, user_id):
    """`(url, reader)` of the third-party lists for a channel, the global ones first: a channel's own come later and
    win a name both have, 7TV's last."""
    found = [("https://api.frankerfacez.com/v1/set/global", ffz), ("https://api.betterttv.net/3/cached/emotes/global", bttv),
             ("https://7tv.io/v3/emote-sets/global", seventv)]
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
            emotes[item["code"]] = Emote("https://cdn.betterttv.net/emote/%s/2x%s" % (item["id"], suffix))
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


def twitch(emote_id, animated):
    return Emote(TWITCH % (emote_id, "default" if animated else "static"))


def pieces(message, named, animated):
    """The message's text in pieces: `(text, None)` for words and blanks, `(name, Emote)` for an emote; Twitch's own by
    the places its `emotes` tag gives ("id:0-4,6-10/id:…", in code points), YouTube's by its `emoji`, others by
    `named` (a name's Emote)."""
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
        for word in WORDS.split(text):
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
            marker, length = data[at + 1], struct.unpack(">H", data[at + 2:at + 4])[0]
            if marker in (0xC0, 0xC1, 0xC2):
                height, width = struct.unpack(">HH", data[at + 5:at + 9])
                return width, height
            at += 2 + length
    return None


EXTENSIONS = {b"\x89PNG": ".png", b"GIF8": ".gif", b"RIFF": ".webp", b"\xff\xd8\xff": ".jpg"}


class Emotes:
    """A recording's emotes for the player's chat. `fetch_json(url)` and `fetch_bytes(url)` ask the network (and
    raise for what fails), `folder` keeps the pictures. `named` is ready once `load_sets` ran (`lists` counts that);
    a picture is ready once `load_pictures` fetched it (`generation` counts those)."""

    LISTS = {}  # (url, animated): (when, emotes), for every player while Kodi runs
    LISTS_LOCK = threading.Lock()

    def __init__(self, entry, which, animated, folder, fetch_json, fetch_bytes, clock=time.time):
        self.which, self.animated, self.folder = which, animated, folder
        self.fetch_json, self.fetch_bytes, self.clock = fetch_json, fetch_bytes, clock
        self.platform = platform_of(entry.get("login"))
        self.user_id = entry.get("user_id")
        self.named = {}
        self.ready = {}  # url: (path, width, height)
        self.failed = set()
        self.wanted = []
        self.lock = threading.Lock()
        self.generation = 0  # counts the pictures that came
        self.lists = 0  # counts the times the lists came

    def load_sets(self):
        """The third-party emotes of the recording's channel, where wanted; a list that fails is left out."""
        if self.which != ALL:
            return
        named = {}
        for url, reader in sources(self.platform, self.user_id):
            key = (url, self.animated)
            with self.LISTS_LOCK:
                kept = self.LISTS.get(key)
            if kept is None or self.clock() - kept[0] > SETS_FOR:
                try:
                    kept = (self.clock(), reader(self.fetch_json(url), self.animated))
                except Exception:  # a service that is down, or no such channel there: its names stay words
                    kept = (self.clock(), {})
                with self.LISTS_LOCK:
                    self.LISTS[key] = kept
            named.update(kept[1])
        self.named = named
        self.lists += 1

    def pieces(self, message):
        if self.which == OFF:
            return [(message.get("text") or "", None)]
        return pieces(message, self.named, self.animated)

    def picture(self, emote):
        """`(path, width, height)` of an emote's picture once it is here, else None."""
        return self.ready.get(emote.url)

    def want(self, messages):
        """Notes the pictures the messages need that aren't here; whether there are any to fetch."""
        with self.lock:
            for message in messages:
                for _, emote in self.pieces(message):
                    if emote is not None and emote.url not in self.ready and emote.url not in self.failed \
                            and emote.url not in self.wanted:
                        self.wanted.append(emote.url)
            return bool(self.wanted)

    def load_pictures(self):
        """Fetches the pictures wanted, one after another; one that fails stays a word."""
        while True:
            with self.lock:
                if not self.wanted:
                    return
                url = self.wanted.pop(0)
            try:
                data = self.fetch_bytes(url)
                size = picture_size(data)
                extension = next((e for magic, e in EXTENSIONS.items() if data.startswith(magic)), None)
                if not size or not extension or not size[0] or not size[1]:
                    raise ValueError("not a picture")
                os.makedirs(self.folder, exist_ok=True)
                path = os.path.join(self.folder, hashlib.sha1(url.encode()).hexdigest()[:20] + extension)
                with open(path, "wb") as f:
                    f.write(data)
                with self.lock:
                    self.ready[url] = (path, size[0], size[1])
                    self.generation += 1
            except Exception:
                with self.lock:
                    self.failed.add(url)
