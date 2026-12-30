"""Sizes and positions of Kodeck's window (1920×1080), shared by tools/make_skin.py and the window's code."""

SIDEBAR = 120  # the icon bar; it opens to SIDEBAR_OPEN with labels while it has focus
SIDEBAR_OPEN = 430
CONTENT_X = 168

# Home: rows of tiles whose focused tile stays at the left, as on streaming apps
ROW_TILE = (352, 198)
ROW_ITEM_WIDTH = 384
ROW_TEXT = 76  # title and details below a tile
ROW_HEADER = 50
ROW_GAP = 22
ROW_TOP = 44
ROW_HEIGHT = ROW_HEADER + ROW_TILE[1] + ROW_TEXT
ROW_GROUPS = (410, 420, 430)  # live, continue, latest; each holds its header and its list
ROW_LISTS = (401, 402, 403)
ROW_HEADERS = (411, 421, 431)

# The other pages: a grid of tiles under the page's title
GRID = 500
GRID_TILE = (400, 225)
GRID_ITEM = (432, 320)
GRID_TOP = 150
GRID_COLUMNS = 4

CHANNELS = 510

# Kodeck's own settings: a list of rows under the page's title, the focused row's help beside it
SETTINGS = 520
SETTINGS_ROW = (1080, 92)
SETTINGS_HELP = 60  # the gap between the list and the help beside it
SETTINGS_REDRAW = 521  # a clear cover over the settings, hidden for a frame to have them drawn again

# Kodeck's own dropdown (a choice in the settings) and keyboard (an address, a search)
CHOICE_WIDTH = 520
CHOICE_ROW = 72
CHOICE_PADDING = 8
CHOICE_MOST = 10  # options the dropdown's list has room for; Kodi doesn't lay a list out again for a new height
KEY = (96, 80)  # a key of the keyboard
KEYBOARD = (334, 187, 1252, 706)  # its panel: left, top, width, height
KEYBOARD_BUTTON_GAP = 14
# The dialogs' ids stay clear of the window's: Kodi answers the window's Control.HasFocus(id) for the dialog in front
CHOICE_LIST = 1210
KEYBOARD_HEADING, KEYBOARD_FIELD = 1111, 1112
KEYBOARD_KEYS = 1000  # the first key's button; the others follow, key by key (kodeck/entry.keys)
# the buttons under the keys: id, text (Space, Delete, Clear, Cancel, Done) and width; first the one for capitals and
# signs, whose text the window sets
KEYBOARD_BUTTONS = ((1106, None, 112), (1101, 30131, 194), (1102, 30132, 194), (1103, 30133, 194), (1104, 30209, 194),
                    (1105, 30134, 194))
# Kodeck's own box for a message or a question, and its list to choose from
MESSAGE = (920, 360)  # its panel: width and height, in the middle of the screen
MESSAGE_YES, MESSAGE_NO = 1311, 1312
CHOOSER_WIDTH = 900
CHOOSER_ROW = 68
CHOOSER_TOP = 104  # its heading's height, over the options
CHOOSER_PADDING = 20
CHOOSER_SHOWN = 9  # options shown at once; more scroll
CHOOSER_LIST = 1410
# A note for a few seconds, at the top of Kodeck's windows (see kodi.notify)
TOAST_TOP = 40
TOASTS = ((620, 76), (960, 92))  # width and height, for a short one and a long one
TOAST_SHORT = 40  # characters a short one has room for
# The dialog that links the device (see link.py)
LINK_CODE, LINK_ADDRESS, LINK_STATUS, LINK_NEW_CODE, LINK_CANCEL = 10, 11, 12, 30, 31
CHANNEL_PICTURE = 190
CHANNEL_ITEM = (288, 300)

TITLE = 201
EMPTY = 203
SIDEBAR_LIST = 100

# A focused tile's preview: a frame cut out of its sheet (see sheets.py), in a group that goes onto the tile
PREVIEW_ROW = 900
PREVIEW_GRID = 901
# The focused tile's state badge: the window draws it over the tile, as a list item's text that changes every second
# would restart the tile's scrolling title each time
BADGE_INSET = 14  # where a tile's badges sit in it
RING = 5  # the focus ring's width around a tile

# A service's mark (see marks.py) on a round plate, which is so wide: on a tile's picture at the upper right, on a channel's
# in Kodeck's window and beside its name
MARK = 34
MARK_GAP = 8  # between a tile's state badge, at the upper left, and the mark
CHANNEL_MARK = 52
AVATAR, AVATAR_MARK = 64, 28
MARK_DRAWN = 0.7  # how much of its plate's width a mark takes


def badge_room(width):
    """How wide the state badge of a tile that wide may be."""
    return width - 2 * BADGE_INSET - MARK - MARK_GAP


def on_edge(size, plate):
    """Where a plate goes in the box of a round picture, from its left and its top: its middle is on the circle's edge at
    the lower right, as in Tapedeck."""
    return int(round((size * (1 + 0.5 ** 0.5) - plate) / 2))


def row_y(index):
    return ROW_TOP + index * (ROW_HEIGHT + ROW_GAP)


def grid_position(column, row):
    return CONTENT_X + column * GRID_ITEM[0], GRID_TOP + row * GRID_ITEM[1]


# The player's own controls: over the video, or in theater mode under a smaller video with the chat beside it
OSD_HEAT = 56  # the chat's activity, over the track
OSD_TRACK = 8
OSD_MARKS = 16  # highlights, bookmarks and paid messages, under the track
OSD_TIMELINE_HEIGHT = OSD_HEAT + OSD_TRACK + OSD_MARKS
OSD_BUTTON = (104, 96)
OSD_PREVIEW = (320, 180)  # a frame while seeking: a sheet's 160×90, twice as large
OSD_KNOB_SIZE = 22
CHAT_LINE = 35
CHAT_TOP = 70  # the chat's lines below its panel's top
CHAT_EM = 22.5  # the chat's font size in pixels, measured in Kodi, for its line breaks
CHAT_LEFT = 20  # the chat's lines from its panel's left
CHAT_EMOTE = 28  # an emote's height in the chat's lines
CHAT_EMOTES_A_LINE = 3  # pictures for emotes, a line: real chats' busiest minutes need more once or twice in a hundred looks
CHAT_BADGE = 22  # a badge before a name, square
CHAT_BADGE_STEP = 26  # from one badge to the next, and at least as much from the last one to the name
CHAT_BADGES = 4  # badges a message has places for; Twitch's have three at most


# Where the windows put what moves, as window properties that the XML's animations read (see make_skin.slides). The
# controls' own setPosition, setImage, setVisible, setWidth, getSelectedPosition and getSelectedItem are not used:
# those of a window's XML don't know which Python called them, and wait for Kodi's frame without letting go of it. While
# one waits no add-on's Python runs, and Kodi hangs for good if its own thread needs Python just then, as it does with
# LibreELEC's settings as the device wakes up. A window's properties let go of Python.
SPOT_BITS = 11  # places up to 2047


def spot(x=0, y=0):
    """A place, as what it is made of: "x0x3y1" is 1 + 8 to the right and 2 down."""
    return "".join("%s%x" % (axis, bit) for axis, value in (("x", x), ("y", y)) for bit in range(SPOT_BITS)
                   if int(value) >> bit & 1)


DIGITS = "0123456789abcdefghijklmnopqrstuv"


def chat_scrolled(top, ring):
    """Where the chat's lines are once line number `top` is the first one shown. There are `ring` labels, each for
    every `ring`th line, and what goes off the top comes below: `a`: how many lines the labels moved up; `w`: those
    below the others by then; `b`: how many the emotes moved, which count to twice as many (see chat_emote), and `z`
    where that is their second half."""
    labels, emotes = top % ring, top % (2 * ring)
    return ("".join("a%x" % bit for bit in range(6) if labels >> bit & 1) + "".join("w" + DIGITS[i] for i in range(labels))
            + "".join("b%x" % bit for bit in range(6) if emotes >> bit & 1) + ("z" if emotes >= ring else ""))


def chat_emote(x, number, ring):
    """Where an emote is: `x` in line `number`, `r` which of twice `ring` lines that is, `h` where it is one of the
    first half, which are below the second once that has moved up."""
    line = number % (2 * ring)
    return spot(x) + "".join("r%x" % bit for bit in range(6) if line >> bit & 1) + ("h" if line < ring else "")


class Frame:
    """Where one of the player's two looks puts its parts."""

    def __init__(self, x, width, timeline_y, buttons_y, chat, video=None):
        self.x, self.width = x, width
        self.timeline_y = timeline_y
        self.track_y = timeline_y + OSD_HEAT
        self.times_y = self.track_y + OSD_TRACK + OSD_MARKS + 2
        self.buttons_y = buttons_y
        self.preview_y = timeline_y - OSD_PREVIEW[1] - 92
        self.chat = chat  # x, y, width, height of its panel
        self.chat_lines = (chat[3] - CHAT_TOP - 16) // CHAT_LINE
        self.video = video  # theater mode's picture: x, y, width, height

    def at(self, fraction):
        """The x of a point on the track."""
        return self.x + int(round(max(0.0, min(1.0, fraction)) * self.width))


OVERLAY = Frame(120, 1680, 812, 958, (1436, 172, 444, 612), video=(0, 0, 1920, 1080))
# the video at the left, as large as the room beside the chat's column lets it be; the controls over it when shown
THEATER_CHAT = 400
THEATER = Frame(60, 1920 - THEATER_CHAT - 120, 812, 958, (1920 - THEATER_CHAT, 0, THEATER_CHAT, 1080),
                video=(0, 0, 1920 - THEATER_CHAT, 1080))

# The player's buttons in their order, with their names' string ids
OSD_BUTTON_LIST = (
    ("playpause", 30501), ("live", 30524), ("back", 30502), ("forward", 30503), ("previous", 30504), ("next", 30505),
    ("highlight", 30507), ("moments", 30512), ("bookmark", 30508), ("chat", 30509), ("theater", 30523),
    ("subtitles", 30510), ("settings", 30526), ("stop", 30511),
)


def osd_buttons(theater, live=True):
    """Theater mode always has the chat; only a running recording has a live point to go to."""
    return [b for b in OSD_BUTTON_LIST if not (theater and b[0] == "chat") and (live or b[0] != "live")]


OSD_SEEKBAR = 300  # a button over the track that has focus while the track does
OSD_PROGRESS = 301
OSD_KNOB_RING_SIZE = 38  # around the knob while the track has focus
OSD_BUTTONS = 310
