"""A chat message as the lines of the player's chat, with its badges and emotes: the text stays Kodi's, in a label per
line, and where a picture goes the line has blanks as wide as it, over which the player puts it. That needs the text's
width as Kodi draws it, which `measure(text, bold)` gives in the window's pixels from the skin's own font (see
fonts.py). Nothing here imports Kodi."""

import math

from . import layout as L
from .items import plain, words
from .timeline import PAID, chat_color

GAP = 2  # pixels kept free beside an emote's picture
# Kodeck's own icons (tools/make_art.py), for the badges Tapedeck has its own for: those of Kick and its extensions, which
# only name them, YouTube's apart from a member's, and Twitch's where their pictures can't be had
BADGES = {"broadcaster": "broadcaster", "moderator": "moderator", "vip": "vip", "subscriber": "subscriber",
          "founder": "subscriber", "member": "member", "verified": "verified", "partner": "verified", "sub_gifter": "gift"}
BADGE = "kodeck-badge-%s.png"
COLON = "FFA1A1AA"  # Tapedeck's muted, as its chat writes the ": " after a name


class Line:
    """A line's label (with Kodi's tags), its emotes, `(x, width, picture)` with x from the label's left, and the badges
    it begins with: the picture of each, None for one on its way."""

    __slots__ = ("label", "emotes", "badges")

    def __init__(self, label, emotes=(), badges=()):
        self.label, self.emotes, self.badges = label, list(emotes), list(badges)

    def __eq__(self, other):
        return isinstance(other, Line) and \
            (self.label, self.emotes, self.badges) == (other.label, other.emotes, other.badges)

    def __repr__(self):
        return "Line(%r, %r, %r)" % (self.label, self.emotes, self.badges)


def icons(badges, picture):
    """What stands before a name for its author's `badges` (see emotes.Emotes.badges), as many as there are places: a
    badge's picture, None while it is on its way, which keeps its room, and Kodeck's own icon for one without."""
    found = []
    for name, emote in badges:
        if emote is not None:
            icon = (picture(emote) or (None,))[0]
        elif name in BADGES:
            icon = BADGE % BADGES[name]
        else:
            continue
        if icon is None or icon not in found:
            found.append(icon)
    return found[:L.CHAT_BADGES]


def lines(message, pieces, picture, measure, width, size, badges=(), max_lines=6):
    """The message's lines, `width` pixels wide: its author's badges (see icons), their name in their colour (and what a
    paid one paid) and a ":" start the first, as in Tapedeck's chat. `pieces` are its text's (see emotes.pieces),
    `picture(emote)` an emote's `(path, width, height)` once it is here (else it stays a word), `size` an emote's
    height. A message longer than `max_lines` ends with an ellipsis."""
    user, amount = plain(message.get("user")).strip(), plain(message.get("amount")).strip()
    space = measure(" ") or 1.0
    blanks = int(math.ceil(len(badges) * L.CHAT_BADGE_STEP / space))
    head = " " * blanks + "[COLOR %s][B]%s[/B][/COLOR]" % (chat_color(message), user)
    used = blanks * space + measure(user, True)
    if amount:
        head += " [COLOR FF%02X%02X%02X][B]%s[/B][/COLOR]" % (PAID + (amount,))
        used += measure(" ") + measure(amount, True)
    if plain(message.get("text")).strip():
        head += "[COLOR %s]:[/COLOR] " % COLON
        used += measure(": ")
    done, prefix = [], head
    text, emotes, x = "", [], used
    if used > width * 0.7:
        # a name too long to leave room: the text starts on the next line
        done.append(Line(head, badges=badges))
        prefix, x = "", 0.0

    def finish():
        nonlocal text, emotes, x
        done.append(Line(text, emotes) if done else Line(prefix + text, emotes, badges))
        text, emotes, x = "", [], 0.0

    for token, emote in tokens(pieces, picture):
        blank = space if text else 0.0
        if emote is None:
            wide = measure(token)
            if x > 0 and x + blank + wide > width and wide <= width:
                # on the next line, unless it is longer than any line: then it is cut from here on
                finish()
                blank = 0.0
            elif x > 0 and x + blank + measure(token[:1]) > width:
                # a longer one, and no room left for a character of it
                finish()
                blank = 0.0
            while wide > width - x - blank and len(token) > 1:
                # a word longer than a line: cut where the line ends
                cut = len(token)
                while cut > 1 and measure(token[:cut]) > width - x - blank:
                    cut -= 1
                text += (" " if blank else "") + token[:cut]
                finish()
                token, blank = token[cut:], 0.0
                wide = measure(token)
            text += (" " if blank else "") + token
            x += blank + wide
            continue
        path, picture_width, picture_height = emote
        shown = max(1, int(round(picture_width * size / float(picture_height))))
        blanks = max(1, int(math.ceil((shown + 2 * GAP) / space)))
        if x > 0 and x + blank + blanks * space > width:
            finish()
            blank = 0.0
        start = x + blank
        emotes.append((int(round(start + (blanks * space - shown) / 2.0)), shown, path))
        text += (" " if blank else "") + " " * blanks
        x = start + blanks * space
    if text or emotes or not done:
        finish()
    if len(done) > max_lines:
        done = done[:max_lines]
        last = done[-1]
        done[-1] = Line(last.label.rstrip() + "…", [e for e in last.emotes if e[0] + e[1] <= width - measure("…")])
    return done


def tokens(pieces, picture):
    """The words and emotes of a message's pieces, blanks between them left out: `(word, None)`, or `(name, picture)`
    for an emote whose picture is here (one that isn't yet stays its name, as a word)."""
    for text, emote in pieces:
        found = picture(emote) if emote is not None else None
        if found is not None:
            yield text, found
            continue
        for word in words(text):
            yield word, None
