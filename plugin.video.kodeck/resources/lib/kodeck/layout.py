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
CHANNEL_PICTURE = 190
CHANNEL_ITEM = (288, 300)

TITLE = 201
EMPTY = 203
SIDEBAR_LIST = 100

# A focused tile's preview: one sheet of 10×10 frames, shifted under a clip the size of a tile
PREVIEW_ROW = 900
PREVIEW_GRID = 901
SHEET = 10
RING = 5  # the focus ring's width around a tile


def row_y(index):
    return ROW_TOP + index * (ROW_HEIGHT + ROW_GAP)


def grid_position(column, row):
    return CONTENT_X + column * GRID_ITEM[0], GRID_TOP + row * GRID_ITEM[1]
