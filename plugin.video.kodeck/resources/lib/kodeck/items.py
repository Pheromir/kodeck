"""What a list entry shows, from Tapedeck's answers, without anything of Kodi."""

import re
import time

from .api import with_kodi_headers

LIVE_THUMB_SECS = 60  # Tapedeck renews a running recording's thumbnail every 30 s; Kodi caches by address


# What Kodi's labels take as formatting; a title, a name or a chat message with one would restyle the text around it
KODI_TAGS = re.compile(r"\[/?(?:B|I|LIGHT|UPPERCASE|LOWERCASE|CAPITALIZE|CR|COLOR(?: [^\]]*)?|TABS(?: [^\]]*)?)\]", re.I)


# Without the skin's font to ask: what fonts for text usually lack. Emoji and pictographs, their flags and modifiers
PICTURES = re.compile("[\u2600-\u27bf\u2b00-\u2bff\U0001f000-\U0001faff]")
# What joins or styles the characters beside it and shows as a box on its own: joiners, variation selectors, skin tones
INVISIBLE = re.compile("[\u200b-\u200d\u2060\ufe00-\ufe0f\U0001f3fb-\U0001f3ff\U000e0020-\U000e007f]")
showable = None  # whether the skin's fonts have a character (by code point); set by kodi.py, which can read them


def plain(text):
    """A text someone else wrote (a streamer's title, a channel's name, a chat message) for one of Kodi's labels:
    on one line, without Kodi's formatting tags (other brackets stay, as in "[EN] Speedruns"), and without the
    characters the skin's font lacks, which Kodi draws as empty boxes: emoji, mostly."""
    text = (text or "").replace("\r", " ").replace("\n", " ")
    previous = None
    while previous != text:  # "[[B]B]" would leave a tag behind
        previous, text = text, KODI_TAGS.sub("", text)
    shown = INVISIBLE.sub("", text)
    if showable is not None:
        shown = "".join(c for c in shown if c < "\u0080" or showable(ord(c)))
    else:
        shown = PICTURES.sub("", shown)
    if shown != text:
        shown = re.sub(" {2,}", " ", shown)  # where something between two blanks went
    return shown


def plain_lines(text):
    """`plain` for a text of several lines, which keeps them."""
    return "\n".join(plain(line) for line in (text or "").splitlines())


def channel_name(entry):
    return plain(entry.get("display_name") or entry.get("login") or "")


def date_text(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


def length_text(seconds):
    hours, rest = divmod(max(0, int(seconds)), 3600)
    return "%d:%02d:%02d" % (hours, rest // 60, rest % 60) if hours else "%d:%02d" % divmod(rest, 60)


def is_live(entry):
    return entry.get("status") == "recording"


def from_recording(recording):
    """A running recording of `/recordings` in the shape of a `/history` entry."""
    entry = dict(recording, id=recording["history_id"], status="recording")
    entry.setdefault("ended_at", None)
    return entry


def idle_since(entry):
    """When a running recording's last part ended while no capture runs (its stream away, Tapedeck waiting for it to
    come back), as Tapedeck is to tell (Mindus1/tapedeck#459): nothing is recorded after it, and until the next part
    begins Tapedeck's `missing` doesn't count that stretch."""
    return entry.get("idle_since") or (entry.get("live") or {}).get("idle_since")


def video_seconds(entry, now):
    end = entry.get("ended_at") or idle_since(entry) or now
    return max(0, int(end - entry["started_at"] - (entry.get("missing") or 0)))


def label(entry):
    title = plain(entry.get("title")).strip() or date_text(entry["started_at"])
    return "%s – %s" % (channel_name(entry), title)


def plot(entry, t):
    lines = [plain(entry.get("title")).strip()]
    lines.append(t(30401) % channel_name(entry))
    lines.append(t(30402) % date_text(entry["started_at"]))
    if entry.get("game_name"):
        lines.append(t(30405) % plain(entry["game_name"]))
    if entry.get("resolution"):
        lines.append(t(30403) % entry["resolution"])
    if (entry.get("missing") or 0) >= 60:
        lines.append(t(30404) % length_text(entry["missing"]))
    return "\n".join(line for line in lines if line)


def resume(entry, now):
    """`(position, total)` where the viewer stopped, unless they watched it to the end or it is still recording."""
    position = entry.get("position")
    if not position or entry.get("watched_at") or is_live(entry):
        return None
    total = video_seconds(entry, now)
    return (float(position), float(max(total, position)))


def describe(entry, t, now):
    started = time.localtime(entry["started_at"])
    return {
        "id": entry["id"],
        "label": label(entry),
        "title": plain(entry.get("title")).strip() or label(entry),
        "channel": channel_name(entry),
        "plot": plot(entry, t),
        "duration": video_seconds(entry, now),
        "date_added": time.strftime("%Y-%m-%d %H:%M:%S", started),
        "premiered": time.strftime("%Y-%m-%d", started),
        "live": is_live(entry),
        "watched": bool(entry.get("watched_at")),
        "resume": resume(entry, now),
        "transcript": bool(entry.get("transcript")),
    }


def thumbnail_path(entry, now):
    """The thumbnail's path below `/api`, and a version that changes when the picture does."""
    version = now // LIVE_THUMB_SECS if is_live(entry) else (entry.get("ended_at") or entry["started_at"])
    return "/history/%d/thumbnail" % entry["id"], version


def picture(client, url):
    """A channel's picture: Tapedeck's own (`/api/…`, which needs the token) or the platform's."""
    if not url:
        return None
    if url.startswith("/"):
        return with_kodi_headers(client.base + url, client.headers(), client.verify, client.user_agent)
    return url


def channels(scheduled, unscheduled):
    """Each channel once: `/channels` has one row per schedule, `/unscheduled` the channels with only recordings."""
    found = {}
    for row in list(scheduled) + list(unscheduled):
        login = row["login"]
        if login in found:
            continue
        found[login] = {
            "login": login,
            "name": channel_name(row),
            "picture": row.get("profile_image_url"),
            "recordings": row.get("recordings") or 0,
        }
    return sorted(found.values(), key=lambda c: c["name"].casefold())


def next_before(entries, limit):
    """The `before` of the next page, when this page was full."""
    return entries[-1]["id"] if entries and len(entries) >= limit else None


SHEET_SIDE = 10
SHEET_FRAMES = SHEET_SIDE * SHEET_SIDE  # a preview sheet: 10×10 frames
FRAME_SECS = 10  # one frame every 10 s of video
PREVIEW_STEPS = 24  # how many frames a focused tile shows before it starts over


def preview_frames(entry, now, steps=PREVIEW_STEPS):
    """The frames a focused tile goes through: spread over the whole video, the first (often black) left out."""
    sheets = entry.get("previews") or 0
    if not sheets or is_live(entry):
        return []
    total = min(sheets * SHEET_FRAMES, video_seconds(entry, now) // FRAME_SECS + 1)
    step = max(1, total // (steps + 1))
    return list(range(step, total, step))[:steps]


def sheet_order(frames):
    """The sheets these frames are on, each once, in the order the frames come."""
    order = []
    for frame in frames:
        sheet = frame_cell(frame)[0]
        if sheet not in order:
            order.append(sheet)
    return order


def frame_cell(frame):
    """`(sheet, row, column)` of a frame: sheets count from 1, rows and columns from 0."""
    sheet, cell = divmod(frame, SHEET_FRAMES)
    return sheet + 1, cell // 10, cell % 10


def tile_details(entry):
    return "%s · %s" % (channel_name(entry), date_text(entry["started_at"]))


def meta_line(entry, now):
    """The detail page's line under the title: when, how long, in what resolution, and what the video lacks."""
    parts = [date_text(entry["started_at"])]
    if not is_live(entry):
        parts.append(length_text(video_seconds(entry, now)))
    if entry.get("resolution"):
        parts.append(entry["resolution"])
    return " · ".join(parts)
