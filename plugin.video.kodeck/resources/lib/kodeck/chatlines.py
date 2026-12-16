"""A chat message as the lines of the player's chat, with its emotes: the text stays Kodi's, in a label per line, and
where an emote goes the line has blanks as wide as it, over which the player puts its picture. That needs the text's
width as Kodi draws it, which `measure(text, bold)` gives in the window's pixels from the skin's own font (see
fonts.py). Nothing here imports Kodi."""

import math

from .items import plain
from .timeline import PAID, chat_color, clock

GAP = 2  # pixels kept free beside an emote's picture


class Line:
    """A line's label (with Kodi's tags) and its emotes: `(x, width, height, picture)`, x from the label's left."""

    __slots__ = ("label", "emotes")

    def __init__(self, label, emotes=()):
        self.label, self.emotes = label, list(emotes)

    def __eq__(self, other):
        return isinstance(other, Line) and (self.label, self.emotes) == (other.label, other.emotes)

    def __repr__(self):
        return "Line(%r, %r)" % (self.label, self.emotes)


def lines(message, pieces, picture, measure, width, size, max_lines=6):
    """The message's lines, `width` pixels wide: where it was written in the video, its author in their colour (and
    what a paid one paid) start the first, as in Tapedeck's chat. `pieces` are its text's (see emotes.pieces),
    `picture(emote)` an emote's `(path, width, height)` once it is here (else it stays a word), `size` an emote's
    height. A message longer than `max_lines` ends with an ellipsis."""
    user, amount = plain(message.get("user")), plain(message.get("amount"))
    stamp = clock(message.get("at") or 0)
    head = "[COLOR FF6E7079]%s[/COLOR]  [COLOR %s][B]%s[/B][/COLOR]  " % (stamp, chat_color(message), user)
    used = measure(stamp + "  ") + measure(user, True) + measure("  ")
    if amount:
        head += "[COLOR FF%02X%02X%02X][B]%s[/B][/COLOR] " % (PAID + (amount,))
        used += measure(amount, True) + measure(" ")
    space = measure(" ") or 1.0
    done, prefix = [], head
    text, emotes, x = "", [], used
    if used > width * 0.7:
        # a name too long to leave room: the text starts on the next line
        done.append(Line(head))
        prefix, x = "", 0.0

    def finish():
        nonlocal text, emotes, x
        done.append(Line((prefix if not done else "") + text, emotes))
        text, emotes, x = "", [], 0.0

    for token, emote in tokens(pieces, picture):
        blank = space if text else 0.0
        if emote is None:
            wide = measure(token)
            if x > 0 and x + blank + wide > width:
                finish()
                blank = 0.0
            while wide > width - x and len(token) > 1:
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
        emotes.append((int(round(start + (blanks * space - shown) / 2.0)), shown, size, path))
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
        for word in plain(text).split():
            yield word, None
