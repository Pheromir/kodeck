"""What a list entry shows, from Tapedeck's answers, without anything of Kodi."""

import re
import time
import unicodedata

LIVE_THUMB_SECS = 60  # Tapedeck renews a running recording's thumbnail every 30 s; Kodi caches by address


# What Kodi's labels take as formatting; a title, a name or a chat message with one would restyle the text around it
KODI_TAGS = re.compile(r"\[/?(?:B|I|LIGHT|UPPERCASE|LOWERCASE|CAPITALIZE|CR|COLOR(?: [^\]]*)?|TABS(?: [^\]]*)?)\]", re.I)


# What Kodi fills in itself in a label's text ("$INFO[Network.IPAddress]"): without its "$" it is a text like others
PLACEHOLDERS = re.compile(r"\$(?=[A-Z]+\[)")
# A tag of Kodi's with a blank in it, cut there: a chat message is put together from its words
OPEN_TAG = re.compile(r"\[(?=/?(?:COLOR|TABS)$)", re.I)

# Without the skin's font to ask: what fonts for text usually lack. Emoji and pictographs, their flags and modifiers, and
# the bold, script and other letters of mathematics
PICTURES = re.compile("[\u2600-\u27bf\u2b00-\u2bff\U0001d400-\U0001d7ff\U0001f000-\U0001faff]")
# What joins or styles the characters beside it and shows as a box on its own: joiners, variation selectors, skin tones
INVISIBLE = re.compile("[\u200b-\u200d\u2060\ufe00-\ufe0f\U0001f3fb-\U0001f3ff\U000e0020-\U000e007f]")
# The ordinary letter in the name of one in another shape: on black, a small capital, with an accent, a stroke or a hook.
# Not in that of one written above another: it is no letter of the text
LETTER = re.compile(r"(?<!COMBINING )LATIN (?:(SMALL) |CAPITAL )?LETTER (?:[A-Z]{2,} )*([A-Z])(?: WITH .+)?$")
# Signs and words in another shape, which Unicode has no ordinary ones noted for
SIGNS = {"❗": "!", "❕": "!", "❓": "?", "❔": "?", "❛": "'", "❜": "'", "❝": '"', "❞": '"', "➕": "+", "➖": "-",
         "⁄": "/", "〜": "~", "🆎": "AB", "🆑": "CL", "🆒": "COOL", "🆓": "FREE", "🆔": "ID", "🆕": "NEW", "🆖": "NG",
         "🆗": "OK", "🆘": "SOS", "🆙": "UP!", "🆚": "VS"}
KINDS = {"Pd": "-", "Ps": "[", "Pe": "]", "Pi": '"', "Pf": '"'}  # for any other dash, bracket or quotation mark
showable = None  # whether the skin's fonts have a character (by code point); set by kodi.py, which can read them


def ordinary(character):
    """The ordinary letters, digits or signs a character is another shape of, as titles are decorated with them ("𝓐",
    "Ａ", "🅰", "➊", "❗"), "" for one that is none."""
    letters = unicodedata.normalize("NFKC", character)
    if letters != character:
        return " " + letters if "⁄" in letters else letters  # one and a half isn't eleven halves
    letter = LETTER.search(unicodedata.name(character, ""))
    if letter:
        return letter.group(2).lower() if letter.group(1) else letter.group(2)
    kind = unicodedata.category(character)
    if kind in ("Nd", "No"):  # a Chinese word may have a number too, but isn't written as one
        number = unicodedata.numeric(character)
        if number == int(number):
            return "%d" % number
    return SIGNS.get(character) or KINDS.get(kind, "")


def drawn(character):
    """What the skin's font can draw of a character: itself, else what it is another shape of, else nothing."""
    if character < "\u0080" or showable(ord(character)):
        return character
    shown = [drawn(c) for c in ordinary(character)]  # "ᶸ" is a raised "ᴜ", and that a small "U"
    return "".join(shown) if all(shown) else ""


def plain(text):
    """A text someone else wrote (a streamer's title, a channel's name, a chat message) for one of Kodi's labels:
    on one line, without the characters the skin's font lacks, which Kodi draws as empty boxes (emoji, mostly; letters,
    digits and signs of another shape become ordinary ones), and without Kodi's formatting tags and what it would fill
    in (other brackets stay, as in "[EN] Speedruns"). Nothing where the font has none of its letters."""
    text = (text or "").replace("\r", " ").replace("\n", " ")
    shown = INVISIBLE.sub("", text)
    if showable is not None:
        shown = "".join(map(drawn, shown))
    else:
        shown = PICTURES.sub(lambda found: ordinary(found.group()), shown)
    if any(map(str.isalnum, text)) and not any(map(str.isalnum, shown)):
        return ""  # what stood around its letters says nothing without them
    # last, as what went may have stood in the middle of one; again, as "[[B]B]" would leave a tag behind
    previous = None
    while previous != shown:
        previous, shown = shown, PLACEHOLDERS.sub("", KODI_TAGS.sub("", shown))
    if shown != text:
        shown = re.sub(" {2,}", " ", shown)  # where something between two blanks went
    return shown


def words(text):
    """The words of `plain`, for a text put together again from them: none begins a tag that another would end."""
    return [OPEN_TAG.sub("", word) for word in plain(text).split()]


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
    come back): nothing is recorded after it, and until the next part begins Tapedeck's `missing` doesn't count that
    stretch."""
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


def started(entry):
    """Whether the viewer started or watched the recording: what the detail page offers to undo."""
    return bool(entry.get("position")) or bool(entry.get("watched_at"))


def watched(entry):
    return bool(entry.get("watched_at"))


def marked(entry, watched, now):
    """`entry` as it is once marked watched (where the viewer stands is its end, which Tapedeck counts as watched) or
    not (no position at all, which isn't started either); and the position that says so to Tapedeck."""
    position = float(video_seconds(entry, now)) if watched else 0.0
    return dict(entry, position=position, watched_at=now if watched else None), position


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
    """The thumbnail's path below `/api`, and a version that changes when the picture does: Tapedeck's
    `thumbnail_at` once it made one again (a trim, a split, HQ previews switched), else when the recording ended."""
    if is_live(entry):
        version = now // LIVE_THUMB_SECS
    else:
        version = entry.get("thumbnail_at") or entry.get("ended_at") or entry["started_at"]
    return "/history/%d/thumbnail" % entry["id"], version


def picture(client, url):
    """The address of a channel's picture (see pictures.py): Tapedeck's own (`/api/…`) or the platform's."""
    if not url:
        return None
    return client.base + url if url.startswith("/") else url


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


# Why a stream is on but can't be recorded, where its service has no words of its own for it (see services.held): before
# 0.2.0 Tapedeck had Chaturbate built in, and these for its rooms
HELD = {"private": 30415, "hidden": 30416, "group": 30417, "away": 30418, "password protected": 30419}
# The state badge's widths: Kodi gives a label no background that grows with it, so the badge picks the narrowest
# that holds its text
STATE_WIDTHS = (100, 140, 180, 220, 260, 300, 340)
STATE_CHAR = 9.5  # a character of the badge's font (18 px, bold), a little on the wide side
STATE_PADDING = 28


def live_state(entry):
    """A running recording's state: a `/history` entry's `live`, or a `/recordings` entry itself."""
    if isinstance(entry.get("live"), dict):
        return entry["live"]
    return entry if "capturing" in entry else None


def state_text(entry, now, t, held=lambda login, reason: ""):
    """What a running recording's badge says in place of LIVE, as Tapedeck's web app has it: nothing is captured
    right now but the recording goes on, or a word in its title is about to pause it. None while it records.
    `held(login, reason)` is what the channel's service calls a reason why its stream can't be recorded."""
    live = live_state(entry) if is_live(entry) else None
    if not live or (live.get("capturing", True) and live.get("held") is None and live.get("pause_at") is None):
        return None
    if live.get("pause_at") is not None:
        left = live["pause_at"] - now
        return t(30413) % length_text(left) if left > 0 else t(30412)
    if live.get("pause_word") is not None:
        return t(30414)
    if live.get("held") is not None:  # "" where it gives none
        return held(entry.get("login"), live["held"]) or t(HELD.get(live["held"], 30420))
    if live.get("disk_full"):
        return t(30421)
    if live.get("limited"):
        return t(30422)
    left = (live.get("saved_at") or 0) - now
    return t(30411) % length_text(left) if live.get("saved_at") and left > 0 else t(30410)


def counts_down(entry):
    """Whether the badge's text changes with time."""
    live = live_state(entry) if is_live(entry) else None
    return bool(live) and (live.get("pause_at") is not None or live.get("saved_at") is not None)


def state_width(text):
    """Which of STATE_WIDTHS the badge for `text` takes."""
    wanted = len(text) * STATE_CHAR + STATE_PADDING
    for index, width in enumerate(STATE_WIDTHS):
        if width >= wanted:
            return index
    return len(STATE_WIDTHS) - 1


def update_live(entry, recording):
    """Takes a fresh `/recordings` entry's state into `entry`, as `live_state` reads it."""
    fresh = {key: recording.get(key) for key in
             ("capturing", "held", "idle_since", "saved_at", "limited", "disk_full", "pause_word", "pause_at")}
    if isinstance(entry.get("live"), dict):
        entry["live"] = fresh
    else:
        entry.update(fresh)
