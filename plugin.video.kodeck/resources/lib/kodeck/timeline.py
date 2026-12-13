"""What Kodeck's player shows, from Tapedeck's answers, without anything of Kodi: where things are in the video, the
timeline picture with the chat's activity and the markers, and the chat's lines.

Chapters, titles, highlights, bookmarks, paid messages, chat and the heatmap count in seconds of the video; gaps
(`from`, `to`) and viewer counts in seconds of the recording, which also has the stretches the video lacks."""

import bisect
import struct
import threading
import zlib

from .items import plain

ACCENT = (124, 58, 237)
LIVE = (229, 72, 77)
BOOKMARK = (250, 204, 21)
PAID = (43, 182, 115)
CUT = (12, 12, 14)  # between two chapters on the track: the OSD's shade
CHAT_COLORS = ("#FF4500", "#2E8B57", "#1E90FF", "#FF69B4", "#9ACD32", "#FF7F50", "#DAA520", "#5F9EA0", "#D2691E",
               "#8A2BE2", "#00FF7F", "#B22222")


def unfilled(gaps):
    return sorted((g for g in gaps or [] if not g.get("filled")), key=lambda g: g["from"])


def to_video(secs, gaps):
    """A second of the recording as a second of the video, which leaves out the gaps that weren't filled."""
    return secs - sum(max(0.0, min(g["to"], secs) - g["from"]) for g in unfilled(gaps))


def to_recording(secs, gaps):
    """A second of the video as a second of the recording."""
    for gap in unfilled(gaps):
        if gap["from"] <= secs:
            secs += gap["to"] - gap["from"]
    return secs


def span_at(spans, secs):
    """The chapter (or title) playing at `secs`, the last one started when they don't cover it."""
    found = None
    for span in spans or []:
        if span["start"] <= secs:
            found = span
    return found


def step_to(points, secs, direction):
    """The next point after `secs`, or the one before it; going back from just after a point goes to the one before,
    as a player's previous-chapter key does. None when there is none."""
    points = sorted(points)
    if direction > 0:
        later = [p for p in points if p > secs + 1]
        return later[0] if later else None
    earlier = [p for p in points if p < secs - 3]
    return earlier[-1] if earlier else (0.0 if points and secs > 3 else None)


def usual_step(viewers):
    steps = sorted(b[0] - a[0] for a, b in zip(viewers, viewers[1:]))
    return steps[len(steps) // 2] if steps else 0


def viewers_at(viewers, gaps, secs):
    """The viewer count at `secs` of the video: the latest count before it, unless that is far behind."""
    if not viewers:
        return None
    at = to_recording(secs, gaps)
    index = bisect.bisect_right([v[0] for v in viewers], at) - 1
    if index < 0:
        return None
    step = usual_step(viewers) or 300
    return viewers[index][1] if at - viewers[index][0] <= 3 * step else None


def chat_rate(heat, secs):
    """Chat messages a minute around `secs`, from the heatmap."""
    if not heat or not heat.get("counts") or not heat.get("bucket"):
        return None
    index = int(secs // heat["bucket"])
    if not 0 <= index < len(heat["counts"]):
        return None
    return int(round(heat["counts"][index] * 60.0 / heat["bucket"]))


SEEK_STEPS = ((4, 10), (12, 30), (24, 60), (None, 300))


def seek_step(presses):
    """How far one press moves the seek cursor: further the longer the key is held or pressed in a row."""
    for limit, secs in SEEK_STEPS:
        if limit is None or presses < limit:
            return secs
    return SEEK_STEPS[-1][1]


def moments(entry, heat, bookmarks):
    """Chapters, highlights and bookmarks to jump to, by time: `(secs, kind, text)`."""
    found = [(float(c["start"]), "chapter", c.get("title") or "") for c in entry.get("chapters") or []]
    found += [(float(h["at"]), "highlight", h.get("strength") or 0) for h in (heat or {}).get("highlights") or []]
    found += [(float(b["at"]), "bookmark", b.get("note") or "") for b in bookmarks or []]
    return sorted(found, key=lambda m: m[0])


# -- the timeline picture


class Canvas:
    def __init__(self, width, height):
        self.width, self.height = width, height
        self.pixels = bytearray(width * height * 4)

    def rect(self, x0, y0, x1, y1, rgba):
        x0, x1 = max(0, int(x0)), min(self.width, int(x1))
        y0, y1 = max(0, int(y0)), min(self.height, int(y1))
        if x1 <= x0:
            return
        run = bytes(rgba) * (x1 - x0)
        for y in range(y0, y1):
            start = (y * self.width + x0) * 4
            self.pixels[start:start + len(run)] = run

    def png(self):
        rows = b"".join(b"\x00" + bytes(self.pixels[y * self.width * 4:(y + 1) * self.width * 4])
                        for y in range(self.height))

        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

        header = struct.pack(">IIBBBBB", self.width, self.height, 8, 6, 0, 0, 0)
        return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b"")


def timeline_png(width, heat_height, track_height, marks_height, length, entry, heat, bookmarks):
    """The picture over and around the player's track: the chat's activity as a graph above it (its highlights in the
    accent), cuts between chapters and the places of gaps on it, and highlights, bookmarks and paid messages below it.
    The track itself is left clear: Kodi's progress control under the picture shows how far it played."""
    canvas = Canvas(width, heat_height + track_height + marks_height)
    if length <= 0:
        return canvas.png()

    def x(secs):
        return max(0, min(width - 1, int(secs * width / length)))

    track = heat_height
    counts = (heat or {}).get("counts") or []
    bucket = (heat or {}).get("bucket") or 30
    peak = max(counts) if counts else 0
    if peak:
        lit = [(x(h["from"]), x(h["to"]) + 1) for h in heat.get("highlights") or []]
        for column in range(width):
            first = int(column * length / width // bucket)
            last = max(first, int((column + 1) * length / width // bucket))
            value = max(counts[first:last + 1] or [0])
            if not value:
                continue
            # a square root, so the usual chat shows beside its busiest moments
            top = track - 2 - max(2, int((heat_height - 6) * (value / peak) ** 0.5))
            color = ACCENT + (230,) if any(a <= column < b for a, b in lit) else (255, 255, 255, 110)
            canvas.rect(column, top, column + 1, track - 2, color)
    for chapter in (entry.get("chapters") or [])[1:]:
        cut = x(chapter["start"])
        canvas.rect(cut - 1, track, cut + 2, track + track_height, CUT + (255,))
    for gap in unfilled(entry.get("gaps")):
        if gap["to"] - gap["from"] >= 10:
            at = x(gap.get("at", to_video(gap["from"], entry.get("gaps"))))
            canvas.rect(at - 1, track - 4, at + 1, track + track_height + 4, LIVE + (255,))
    below = track + track_height + 3
    for secs, _ in (heat or {}).get("paid") or []:
        at = x(secs)
        canvas.rect(at - 1, below, at + 2, below + 5, PAID + (255,))
    for highlight in (heat or {}).get("highlights") or []:
        at = x(highlight["at"])
        for row in range(marks_height - 4):  # a triangle pointing up at the track
            half = (row + 1) // 2
            canvas.rect(at - half, below + row, at + half + 1, below + row + 1, ACCENT + (255,))
    for bookmark in bookmarks or []:
        at = x(bookmark["at"])
        canvas.rect(at - 2, below, at + 2, below + marks_height - 3, BOOKMARK + (255,))
    return canvas.png()


# -- the chat


def chat_color(message):
    """The author's colour as Kodi writes it (AARRGGBB); Twitch's own or one picked by name, lightened when too dark
    to read on the chat's dark panel."""
    color = (message.get("color") or "").lstrip("#")
    if len(color) != 6:
        name = message.get("user") or ""
        color = CHAT_COLORS[sum(map(ord, name)) % len(CHAT_COLORS)].lstrip("#")
    try:
        r, g, b = (int(color[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        r, g, b = 200, 200, 200
    if 0.299 * r + 0.587 * g + 0.114 * b < 110:
        r, g, b = (int(c + (255 - c) * 0.45) for c in (r, g, b))
    return "FF%02X%02X%02X" % (r, g, b)


NARROW = set("ijlI.,;:'!|`")
SLIM = set("frt()[]{}/\\-\"* ")
WIDE = set("mwMW@%")
BOLD = 1.06


def text_width(text):
    """About how wide a text is in the chat's font, in ems; a character Kodi's fonts may not have counts as wide."""
    width = 0.0
    for c in text:
        if c in NARROW:
            width += 0.25
        elif c in SLIM:
            width += 0.33
        elif c in WIDE:
            width += 0.85
        elif c.isupper():
            width += 0.66
        elif c.isdigit():
            width += 0.56
        elif ord(c) < 0x250:
            width += 0.53
        else:
            width += 1.0
    return width


def wrap(text, first, width):
    """The text's lines, the first `first` ems wide and the others `width`; a word longer than a line is cut."""
    lines, line, room = [], "", first
    for word in text.split():
        candidate = (line + " " + word) if line else word
        if text_width(candidate) <= room:
            line = candidate
            continue
        if line:
            lines.append(line)
            line, room = "", width
        while text_width(word) > room:
            cut = len(word)
            while cut > 1 and text_width(word[:cut]) > room:
                cut -= 1
            lines.append(word[:cut])
            word, room = word[cut:], width
        line = word
    if line or not lines:
        lines.append(line)
    return lines


def clock(secs):
    hours, rest = divmod(max(0, int(secs)), 3600)
    return "%d:%02d:%02d" % (hours, rest // 60, rest % 60) if hours else "%d:%02d" % divmod(rest, 60)


def chat_lines(message, width, max_lines=6):
    """The message as lines of a list, `width` ems wide: where it was written in the video, its author in their colour
    (and what a paid one paid) start the first, as in Tapedeck's chat; Kodi's lists draw every item the same height,
    so a long message takes several items."""
    user = plain(message.get("user"))
    text = plain(message.get("text"))
    amount = plain(message.get("amount"))
    stamp = clock(message.get("at") or 0)
    head = "[COLOR FF6E7079]%s[/COLOR]  [COLOR %s][B]%s[/B][/COLOR]  " % (stamp, chat_color(message), user)
    used = text_width(stamp + "  ") + text_width(user) * BOLD + text_width("  ")
    if amount:
        head += "[COLOR FF%02X%02X%02X][B]%s[/B][/COLOR] " % (PAID + (amount,))
        used += text_width(amount) * BOLD + text_width(" ")
    if used > width * 0.7:
        # a name too long to leave room: the text starts on the next line
        lines = [""] + wrap(text, width, width)
    else:
        lines = wrap(text, width - used, width)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip() + "…"
    lines[0] = head + lines[0]
    return lines


class ChatFeed:
    """The chat around where the video plays, fetched a stretch ahead; a jump fetches anew, with some of what came
    before it. `fetch(start, end, earlier)` returns the messages between two seconds of the video (Tapedeck's
    `/history/{id}/chat`, at most 1000)."""

    AHEAD = 90
    EARLIER = 40
    LIMIT = 1000

    def __init__(self, fetch):
        self.fetch = fetch
        self.messages = []
        self.start = self.end = None
        self.lock = threading.Lock()  # the player fetches on its worker and shows from its ticker

    def needs(self, secs):
        """Whether `update` would fetch for `secs`."""
        with self.lock:
            return self.start is None or not self.start <= secs <= self.end - 20

    def update(self, secs):
        """Fetches what `secs` needs; True when the messages changed."""
        with self.lock:
            start, end, messages = self.start, self.end, self.messages
        if start is not None and start <= secs <= end - 20:
            return False
        if start is not None and start <= secs <= end:
            found = self.fetch(end, secs + self.AHEAD, 0)
            seen = {(m["at"], m.get("user"), m.get("text")) for m in messages if m["at"] >= end - 1}
            messages = (messages + [m for m in found if (m["at"], m.get("user"), m.get("text")) not in seen])
            messages = messages[-3 * self.LIMIT:]
            # what was cut off the front is no longer here to show
            start = max(start, messages[0]["at"]) if len(messages) == 3 * self.LIMIT else start
        else:
            found = self.fetch(max(0, secs), secs + self.AHEAD, self.EARLIER)
            messages = list(found)
            start = min([secs] + [m["at"] for m in found])
        end = secs + self.AHEAD
        if len(found) >= self.LIMIT:
            # more than a fetch gives: go on from the last one there is
            end = max(secs + 1, found[-1]["at"])
        with self.lock:
            self.start, self.end, self.messages = start, end, messages
        return True

    def shown(self, secs, count):
        """The last `count` messages up to `secs`."""
        with self.lock:
            messages = self.messages
        index = bisect.bisect_right([m["at"] for m in messages], secs)
        return messages[max(0, index - count):index]
