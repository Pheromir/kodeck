"""The chat in Kodeck's player: fetched around where the video plays, on the player's worker, and shown as lines, the
newest at the bottom, with its badges and emotes (emotes.py fetches them, chatlines.py makes the lines).

Kodi can't put a picture into a label, nor place a list item's parts where its text leaves room: the chat is a group
of labels, one a line, with places for a message's badges at its left, and pictures over the blanks its emotes leave
(`Board`). Every call from Python to Kodi waits for the frame Kodi is drawing, which weak devices feel: new lines take a
free label and pictures below the last line and the group moves up by as much, and what was there before isn't touched.
All of it goes to the window's XML as properties (see layout.spot)."""

import json
import os
import time

import xbmc

from . import api, chatlines, emotes, kodi, public, timeline
from . import layout as L
from .worker import Worker, side_by_side

SHOWN = 40  # messages looked at for what fits
RETRY = 30  # seconds before the chat is asked for again after Tapedeck didn't answer
AT_ONCE = 4  # pictures fetched at a time: a lively chat's first page needs some forty for its badges alone


def fetch_json(url):
    return json.loads(public.fetch(url, "application/json", public.LIST, public.EMOTES).decode("utf-8"))


def fetch_picture(url):
    return public.fetch(url, "image/gif,image/png,image/webp;q=0.5,image/*;q=0.1", public.PICTURE, public.EMOTES)


class Board:
    """The chat's lines in a group that moves up as lines come (see the module's text). `put(name, value)` sets a
    property of the player's window; it shows `rows` lines. Lines are counted on as they come, and line `n` has label
    `n % ring`: one label more than there are lines, so that a new one is free. How the XML makes places of the counts
    is in layout.chat_scrolled and layout.chat_emote."""

    def __init__(self, put, rows, emote_slots=None):
        self.put, self.ring = put, rows + 1
        self.free = list(range(rows * L.CHAT_EMOTES_A_LINE if emote_slots is None else emote_slots))
        self.shown = []  # [key, its count, pictures, line], top to bottom
        self.short = False  # whether pictures ran out (logged once)

    def show(self, rows):
        """Shows `rows` (`(key, chatlines.Line)`, top to bottom). The rows that went off the top free their label
        and pictures, the group moves up as many and new rows come below. A row that changed in place (an emote's
        picture that came) gets its new text and pictures where it is; when nothing stays (a jump in the video), the
        rows are written over where they are: nothing is hidden and shown again, which would flicker."""
        keys = [key for key, _ in rows]
        old = self.shown
        gone, best = 0, -1
        for n in range(len(old) + 1):
            same = sum(1 for i, row in enumerate(old[n:n + len(keys)]) if row[0] == keys[i])
            if same > best:
                gone, best = n, same
        for row in old[:gone] + old[gone + len(rows):]:
            self.release(row)
        kept = old[gone:gone + len(rows)]
        # before the new rows, so that they are drawn where they stay, inside the panel
        self.put("kodeck.chat.at", L.chat_scrolled(kept[0][1] if kept else 0, self.ring))
        for row, (key, line) in zip(kept, rows):
            row[0] = key
            if row[3] != line:
                self.place(row, line)
        count = kept[-1][1] + 1 if kept else 0
        for key, line in rows[len(kept):]:
            row = [key, count, [], None]
            self.place(row, line)
            kept.append(row)
            count += 1
        self.shown = kept

    def place(self, row, line):
        """Writes a row's badges and text and puts its emotes' pictures, using the pictures it has first. The badges show
        with a text only: a new line comes with them at once, and one that went off the top takes them along."""
        count, pictures = row[1], row[2]
        label, badges = count % self.ring, line.badges + [None] * L.CHAT_BADGES
        for n in range(L.CHAT_BADGES):
            self.put("kodeck.chat.badge%d.%d" % (label, n), badges[n] or "")
        self.put("kodeck.chat.line%d" % label, line.label)
        used = []
        for x, _, path in line.emotes:
            if pictures:
                picture = pictures.pop(0)
            elif self.free:
                picture = self.free.pop(0)
            else:
                if not self.short:
                    kodi.log("Chat: more emotes than pictures to show them", xbmc.LOGINFO)
                    self.short = True
                break
            self.put("kodeck.chat.emote%d.at" % picture, L.chat_emote(x, count, self.ring))
            self.put("kodeck.chat.emote%d" % picture, path)
            used.append(picture)
        self.hide(pictures)
        row[2], row[3] = used, line

    def release(self, row):
        self.put("kodeck.chat.line%d" % (row[1] % self.ring), "")
        self.hide(row[2])

    def hide(self, pictures):
        for picture in pictures:
            self.put("kodeck.chat.emote%d" % picture, "")
        self.free += pictures


class Chat:
    """The player's `window` gives its `client`, `entry`, `frame`, `worker` and `set`, whether the recording still
    runs (`live`) and how far it goes so far (`recorded`)."""

    def __init__(self, window):
        self.window = window
        self.feed = timeline.ChatFeed(self.fetch)
        self.missing = self.down = False  # Tapedeck has none for the recording; it didn't answer just now
        self.retry_at = 0.0
        self.key = None  # what the lines show
        self.board = None
        # a message's identity: ((lines, their number), the emotes' lists and pictures they were made with, whether a
        # picture was missing)
        self.laid = {}
        self.made = 0  # counts the messages laid out anew, so that their rows are new
        which = kodi.setting("chat_emotes") or emotes.ALL
        self.measure = kodi.TEXT.measure("font10")
        if self.measure is None:
            # without the skin's font, where an emote goes isn't known: words only, measured as timeline guesses
            which, em = emotes.OFF, L.CHAT_EM
            self.measure = lambda text, bold=False: timeline.text_width(text) * em * (timeline.BOLD if bold else 1)
        self.emotes = emotes.Emotes(window.entry, which, kodi.setting("chat_emotes_animated") != "false",
                                    os.path.join(kodi.temp_dir(), "emotes"), fetch_json, fetch_picture, self.fetch_badges)
        self.pictures = None
        if which != emotes.OFF:
            # off the player's worker: services that answer slowly don't hold up Tapedeck's answers. The channel's emotes,
            # which three others tell, on a thread for them alone: they don't hold up everybody's pictures either
            self.pictures = self.thread("badges", self.emotes.load_badges)
            self.thread("sets", self.emotes.load_sets).stop()

    def fetch(self, start, end, earlier):
        # A full page may end between tenths. Round down so the next page cannot skip a message.
        params = {"from": "%.1f" % (int(start * 10) / 10), "to": "%.1f" % end, "earlier": earlier or None}
        return self.window.client.get("/history/%d/chat" % self.window.entry["id"], **params) or []

    def fetch_badges(self):
        return self.window.client.get("/history/%d/chat/badges" % self.window.entry["id"])

    def stop(self):
        if self.pictures is not None:
            self.pictures.stop()

    def redraw(self):
        self.key = None

    def thread(self, key, known):
        """A thread that asks for the channel's badges or emotes, and then for the pictures the fetched messages need."""
        def load():
            known()
            self.want(self.feed.shown(float("inf"), timeline.ChatFeed.LIMIT * 3))
        worker = Worker(lambda key, e: kodi.log("Emotes: %s" % e, xbmc.LOGWARNING))
        worker.start()
        worker.submit(key, load)
        return worker

    def want(self, messages):
        if self.pictures is not None and self.emotes.want(messages):
            self.fetch_pictures()

    def fetch_pictures(self):
        self.pictures.submit("pictures", lambda: side_by_side(
            [self.emotes.load_pictures] * min(AT_ONCE, len(self.emotes.wanted))))

    def lines_of(self, message):
        """The message's lines and its rows' identity: made again once a picture it lacked is here."""
        identity = (message["at"], message.get("user"), message.get("text"))
        generation = (self.emotes.lists, self.emotes.generation)
        laid = self.laid.get(identity)
        if laid is None or laid[1][0] != generation[0] or (laid[2] and laid[1] != generation):
            missing = []

            def picture(emote):
                found = self.emotes.picture(emote)
                if found is None:
                    missing.append(emote)
                return found

            made = chatlines.lines(message, self.emotes.pieces(message), picture, self.measure,
                                   self.window.frame.chat[2] - 50, L.CHAT_EMOTE,
                                   chatlines.icons(self.emotes.badges(message), picture))
            if laid is not None and laid[0][0] == made:
                laid = (laid[0], generation, bool(missing))
            else:
                self.made += 1
                laid = ((made, self.made), generation, bool(missing))
            self.laid[identity] = laid
        made, number = laid[0]
        return [((identity, number, i), line) for i, line in enumerate(made)]

    def until(self):
        """How far a running recording goes so far; None for one that is finished."""
        return self.window.recorded() if self.window.live else None

    def show(self, position):
        """Shows the chat up to `position`; called with every tick, so it asks the worker for more and returns."""
        window, until = self.window, self.until()
        if not self.missing and time.monotonic() >= self.retry_at and self.feed.needs(position, until):
            window.worker.submit("chat", lambda: self.load_messages(position, until))
        if self.pictures is not None and self.emotes.wanted:
            self.fetch_pictures()  # wanted just as the last fetching ended
        shown = self.feed.shown(position, SHOWN)
        asked = self.feed.start is not None
        key = (len(shown), asked, self.missing, self.down, self.emotes.lists, self.emotes.generation) + \
            tuple((m["at"], m.get("user")) for m in shown[-1:] + shown[:1])
        if key == self.key:
            return
        self.key = key
        if len(self.laid) > 4 * timeline.ChatFeed.LIMIT:
            self.laid = {}  # long gone messages
        # whole messages only, the newest at the bottom, as many as fit
        rows = []
        for message in reversed(shown):
            more = self.lines_of(message)
            if rows and len(rows) + len(more) > window.frame.chat_lines:
                break
            rows = more + rows
        rows = rows[-window.frame.chat_lines:]
        if self.board is None:
            self.board = Board(window.set, window.frame.chat_lines)
        if rows:
            window.set("kodeck.chatnote", "")  # before the lines: Kodi takes a frame for each step, and shows both
        self.board.show(rows)
        if not rows:
            # that there is none is known only once Tapedeck was asked
            note = 30518 if self.missing else 30530 if self.down else 30517 if asked else None
            window.set("kodeck.chatnote", kodi.t(note) if note else "")

    def load_messages(self, position, until=None):
        """Fetches the chat around `position`, on the worker. Tapedeck not answering is no reason to give the chat
        up: it is asked again after a while."""
        try:
            self.want(self.feed.update(position, until))
            self.down = False
        except (api.ApiError, api.Unreachable) as e:
            kodi.log("No chat for %d: %s" % (self.window.entry["id"], e), xbmc.LOGWARNING)
            if getattr(e, "status", None) == 404:
                self.missing = True
            else:
                self.down = True
                self.retry_at = time.monotonic() + RETRY
