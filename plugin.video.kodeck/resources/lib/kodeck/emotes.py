"""Emotes in the player's chat, as Tapedeck's web app shows them: the platforms' own (Twitch's by their place in a
message, YouTube's custom emoji by name) and, where wanted, the third-party ones a channel has on 7TV, BetterTTV and
FrankerFaceZ (Twitch; 7TV for Kick too), by name. Their pictures are fetched once and kept in a folder: GIFs for
animated ones, since Kodi plays animated GIFs but neither animated WebP nor APNG, and still pictures where animation
is off. Nothing here imports Kodi: fetching is handed in."""

import hashlib
import json
import os
import re
import struct
import threading
import time

ALL, PLATFORM, OFF = "all", "platform", "off"  # the setting chat_emotes: which emotes are pictures
SETS_FOR = 6 * 3600  # seconds a channel's third-party emotes are kept before they are asked for again
FAILED_AGAIN = 600  # seconds before a list that failed (a service down) is asked for again
KEEP_FOR = 30 * 86400  # seconds a picture or list nobody used is kept on disk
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


def file_name(url):
    return hashlib.sha1(url.encode()).hexdigest()[:20]


class Emotes:
    """A recording's emotes for the player's chat. `fetch_json(url)` and `fetch_bytes(url)` ask the network (and
    raise for what fails), `folder` keeps the pictures and lists. `named` is ready once `load_sets` ran (`lists`
    counts that); a picture is ready once `load_pictures` has it (`generation` counts those).

    What was fetched once is kept on disk, so that another recording, or Kodi started anew, asks the services only
    for what it hasn't got: a picture for good (its address names its version), a channel's lists for SETS_FOR.
    What nobody used for KEEP_FOR goes."""

    LISTS = {}  # (url, animated): (when, emotes, whether it came), for every player while Kodi runs
    PICTURES = {}  # url: (path, width, height), the same
    SHARED_LOCK = threading.Lock()
    tidied = False  # once while Kodi runs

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
        """The third-party emotes of the recording's channel, where wanted: from memory, else from disk, else asked
        for and kept on both. A list that fails is left out, and asked for again after FAILED_AGAIN."""
        self.tidy()
        if self.which != ALL:
            return
        named = {}
        for url, reader in sources(self.platform, self.user_id):
            key = (url, self.animated)
            with self.SHARED_LOCK:
                kept = self.LISTS.get(key)
            if not self.fresh(kept):
                kept = self.read_list(key)
            if not self.fresh(kept):
                try:
                    kept = (self.clock(), reader(self.fetch_json(url), self.animated), True)
                    self.write_list(key, kept)
                except Exception:  # a service that is down, or no such channel there: its names stay words
                    kept = (self.clock(), {}, False)
            with self.SHARED_LOCK:
                self.LISTS[key] = kept
            named.update(kept[1])
        self.named = named
        self.lists += 1

    def fresh(self, kept):
        return kept is not None and self.clock() - kept[0] < (SETS_FOR if kept[2] else FAILED_AGAIN)

    def list_path(self, key):
        url, animated = key
        return os.path.join(self.folder, "lists", "%s-%s.json" % (file_name(url), "a" if animated else "s"))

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
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".part", "w", encoding="utf-8") as f:
                json.dump({"at": kept[0], "emotes": {name: [e.url, e.width, e.height] for name, e in kept[1].items()}},
                          f)
            os.replace(path + ".part", path)
        except OSError:
            pass  # kept in memory all the same

    def tidy(self):
        """Removes the pictures and lists nobody used for KEEP_FOR; once while Kodi runs."""
        with self.SHARED_LOCK:
            if Emotes.tidied:
                return
            Emotes.tidied = True
        for folder in (self.folder, os.path.join(self.folder, "lists")):
            try:
                names = os.listdir(folder)
            except OSError:
                continue
            for name in names:
                path = os.path.join(folder, name)
                try:
                    if os.path.isfile(path) and time.time() - os.path.getmtime(path) > KEEP_FOR:
                        os.remove(path)
                except OSError:
                    pass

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
        """Gets the pictures wanted, one after another: one kept from before, else fetched; one that fails stays a
        word."""
        while True:
            with self.lock:
                if not self.wanted:
                    return
                url = self.wanted.pop(0)
            try:
                found = self.kept_picture(url) or self.fetch_picture(url)
                with self.SHARED_LOCK:
                    self.PICTURES[url] = found
                with self.lock:
                    self.ready[url] = found
                    self.generation += 1
            except Exception:
                with self.lock:
                    self.failed.add(url)

    def kept_picture(self, url):
        """A picture this Kodi has: in memory, or on disk from before (whose time of use is noted, see tidy)."""
        with self.SHARED_LOCK:
            found = self.PICTURES.get(url)
        if found and os.path.exists(found[0]):
            return found
        for extension in EXTENSIONS.values():
            path = os.path.join(self.folder, file_name(url) + extension)
            try:
                with open(path, "rb") as f:
                    size = picture_size(f.read(1 << 16))
            except OSError:
                continue
            if size and size[0] and size[1]:
                try:
                    os.utime(path)
                except OSError:
                    pass
                return path, size[0], size[1]
        return None

    def fetch_picture(self, url):
        data = self.fetch_bytes(url)
        size = picture_size(data)
        extension = next((e for magic, e in EXTENSIONS.items() if data.startswith(magic)), None)
        if not size or not extension or not size[0] or not size[1]:
            raise ValueError("not a picture")
        os.makedirs(self.folder, exist_ok=True)
        path = os.path.join(self.folder, file_name(url) + extension)
        with open(path + ".part", "wb") as f:
            f.write(data)
        os.replace(path + ".part", path)
        return path, size[0], size[1]
