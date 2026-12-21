"""The chat in Kodeck's player: fetched around where the video plays, on the player's worker, and shown as lines, the
newest at the bottom, with its emotes (emotes.py fetches them, chatlines.py makes the lines).

Kodi can't put a picture into a label, nor place a list item's parts where its text leaves room: the chat is a group
of labels, one a line, with pictures over the blanks its emotes leave (`Board`). Every call from Python to Kodi waits
for the frame Kodi is drawing, which weak devices feel: new lines take a free label and pictures below the last line
and the group moves up by as much, and what was there before isn't touched."""

import json
import os
import time
from urllib.request import Request, urlopen

import xbmc

from . import api, chatlines, emotes, kodi, timeline
from . import layout as L
from .worker import Worker

SHOWN = 40  # messages looked at for what fits
RETRY = 30  # seconds before the chat is asked for again after Tapedeck didn't answer
LARGEST = 4 << 20  # bytes of an emote's picture or list, at most


def fetch(url, accept):
    """What another service answers (an emote list or picture); raises for what fails."""
    request = Request(url, headers={"User-Agent": kodi.USER_AGENT, "Accept": accept})
    with urlopen(request, timeout=10) as answer:
        return answer.read(LARGEST)


def fetch_json(url):
    return json.loads(fetch(url, "application/json").decode("utf-8"))


def fetch_picture(url):
    return fetch(url, "image/gif,image/png,image/webp;q=0.5,image/*;q=0.1")


class Board:
    """The chat's lines in a group that moves up as lines come (see the module's text). `control(id)` gives the
    player's controls; the group's lines start at `origin` (x, y), `rows` many of `height` pixels."""

    def __init__(self, control, origin, rows, height, emote_slots=L.CHAT_EMOTE_SLOTS):
        self.control, self.origin, self.height = control, origin, height
        self.labels = list(range(L.OSD_CHAT_LINES, L.OSD_CHAT_LINES + rows + 1))
        self.pictures = list(range(L.OSD_CHAT_EMOTES, L.OSD_CHAT_EMOTES + emote_slots))
        self.hidden = set()
        # where the window's XML puts them (see make_skin.osd_window): what is right already isn't set again
        self.rows = {label: i for i, label in enumerate(self.labels)}
        self.widths = dict.fromkeys(self.pictures, L.CHAT_EMOTE)
        self.shown = []  # [key, row, label, pictures, line], top to bottom
        self.top = 0  # the row at the group's top: rows count on while lines come, and start at 0 again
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
        top = kept[0][1] if kept else 0
        if top != self.top:
            # before the new rows, so that they are drawn where they stay, inside the panel
            self.control(L.OSD_CHAT).setPosition(self.origin[0], self.origin[1] - top * self.height)
            self.top = top
        for row, (key, line) in zip(kept, rows):
            row[0] = key
            if row[4] != line:
                self.place(row, line)
        number = kept[-1][1] + 1 if kept else 0
        for key, line in rows[len(kept):]:
            row = [key, number, self.labels.pop(0), [], None]
            if self.rows[row[2]] != number:
                self.control(row[2]).setPosition(0, number * self.height)
                self.rows[row[2]] = number
            self.place(row, line)
            kept.append(row)
            number += 1
        self.shown = kept

    def place(self, row, line):
        """Writes a row's text and puts its emotes' pictures, using the pictures it has first."""
        label, pictures, before = row[2], row[3], row[4]
        if before is None or before.label != line.label:
            self.control(label).setLabel(line.label)
        self.unhide(label)
        earlier = before.emotes if before is not None else []
        used = []
        for i, (x, width, height, path) in enumerate(line.emotes):
            if i < len(pictures):
                picture = pictures[i]
            elif self.pictures:
                picture = self.pictures.pop(0)
            else:
                if not self.short:
                    kodi.log("Chat: more emotes than pictures to show them", xbmc.LOGINFO)
                    self.short = True
                break
            if i >= len(earlier) or i >= len(pictures) or earlier[i] != (x, width, height, path):
                control = self.control(picture)
                control.setImage(path, False)
                if self.widths[picture] != width:
                    control.setWidth(width)
                    self.widths[picture] = width
                # the skin's picture is CHAT_EMOTE high and keeps a picture's shape: a smaller one (a badge) is
                # drawn in its middle, so the box, not the picture, is what centres on the line
                control.setPosition(x, row[1] * self.height + (self.height - L.CHAT_EMOTE) // 2)
            self.unhide(picture)
            used.append(picture)
        for picture in pictures[len(used):]:
            self.hide(picture)
            self.pictures.append(picture)
        row[3], row[4] = used, line

    def release(self, row):
        for control_id in [row[2]] + row[3]:
            self.hide(control_id)
        self.labels.append(row[2])
        self.pictures.extend(row[3])

    def hide(self, control_id):
        if control_id not in self.hidden:
            self.control(control_id).setVisible(False)
            self.hidden.add(control_id)

    def unhide(self, control_id):
        if control_id in self.hidden:
            self.control(control_id).setVisible(True)
            self.hidden.discard(control_id)


class Chat:
    """The player's `window` gives its `client`, `entry`, `frame`, `worker`, `getControl` and `set`, whether the
    recording still runs (`live`) and how far it goes so far (`recorded`)."""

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
                                    os.path.join(kodi.temp_dir(), "emotes"), fetch_json, fetch_picture)
        self.pictures = None
        if which != emotes.OFF:
            # their own thread: other services answering slowly don't hold up Tapedeck's answers
            self.pictures = Worker(lambda key, e: kodi.log("Emotes: %s" % e, xbmc.LOGWARNING))
            self.pictures.start()
            self.pictures.submit("sets", self.load_sets)

    def fetch(self, start, end, earlier):
        params = {"from": "%.1f" % start, "to": "%.1f" % end, "earlier": earlier or None}
        return self.window.client.get("/history/%d/chat" % self.window.entry["id"], **params) or []

    def stop(self):
        if self.pictures is not None:
            self.pictures.stop()

    def redraw(self):
        self.key = None

    def load_sets(self):
        """The channel's emotes, then the pictures of those the fetched messages have; on the emotes' thread."""
        self.emotes.load_sets()
        self.want(self.feed.shown(float("inf"), timeline.ChatFeed.LIMIT * 3))

    def want(self, messages):
        if self.pictures is not None and self.emotes.want(messages):
            self.pictures.submit("pictures", self.emotes.load_pictures)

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

            frame = self.window.frame
            made = chatlines.lines(message, self.emotes.pieces(message), picture, self.measure,
                                   frame.chat[2] - 50, L.CHAT_EMOTE, L.CHAT_BADGE)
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
            window.worker.submit("chat", lambda: self.load(position, until))
        if self.pictures is not None and self.emotes.wanted:
            # pictures wanted just as the last fetching ended
            self.pictures.submit("pictures", self.emotes.load_pictures)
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
            self.board = Board(window.getControl, (L.CHAT_LEFT, L.CHAT_TOP), window.frame.chat_lines, L.CHAT_LINE)
        if rows:
            window.set("kodeck.chatnote", "")  # before the lines: Kodi takes a frame for each step, and shows both
        self.board.show(rows)
        if not rows:
            # that there is none is known only once Tapedeck was asked
            note = 30518 if self.missing else 30530 if self.down else 30517 if asked else None
            window.set("kodeck.chatnote", kodi.t(note) if note else "")

    def load(self, position, until=None):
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
