"""Draws the add-ons' icon and fanart and the window's textures and icons (needs Pillow). Run after changing them."""

import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugin.video.kodeck" / "resources" / "lib"))
from kodeck import layout  # noqa: E402

BACKGROUND = (17, 18, 21)  # the window's
RADIUS = 14
WHITE = (255, 255, 255, 255)
VIOLET = (124, 58, 237)  # Tapedeck's accent
DARK = (28, 29, 33)
SCALE = 4  # drawn larger, then scaled down for smooth edges


def logo(draw, cx, cy, unit, color, ring):
    """Tapedeck's mark: a ring and a dot, in a 64 unit grid around (cx, cy)."""
    r, w, dot = 17 * unit, 5 * unit, 6.5 * unit
    draw.ellipse((cx - r - w / 2, cy - r - w / 2, cx + r + w / 2, cy + r + w / 2), fill=ring)
    draw.ellipse((cx - r + w / 2, cy - r + w / 2, cx + r - w / 2, cy + r - w / 2), fill=color)
    draw.ellipse((cx - dot, cy - dot, cx + dot, cy + dot), fill=ring)


def icon(path, size=512):
    """Tapedeck's icon as its web app draws it: the mark on a violet square with rounded corners (rx 14 of 64)."""
    big = size * SCALE
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, big - 1, big - 1), big * 14 / 64, fill=VIOLET + (255,))
    logo(draw, big / 2, big / 2, big / 64, VIOLET + (255,), WHITE)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.resize((size, size), Image.LANCZOS).save(path, optimize=True)


def fanart(path, width=1920, height=1080):
    image = Image.new("RGB", (width * SCALE, height * SCALE), DARK)
    logo(ImageDraw.Draw(image), width * SCALE * 0.72, height * SCALE / 2, height * SCALE / 80, DARK, (44, 40, 60))
    image.resize((width, height), Image.LANCZOS).save(path, quality=90)


def white(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (8, 8), (255, 255, 255)).save(path)


def save(image, path, size):
    path.parent.mkdir(parents=True, exist_ok=True)
    image.resize(size, Image.LANCZOS).save(path, optimize=True)


def mask(path, width, height, radius=RADIUS):
    """White where a tile's picture shows (a diffuse texture: rounds its corners)."""
    image = Image.new("RGBA", (width * SCALE, height * SCALE), (255, 255, 255, 0))
    ImageDraw.Draw(image).rounded_rectangle((0, 0, width * SCALE - 1, height * SCALE - 1), radius * SCALE, fill=WHITE)
    save(image, path, (width, height))


def ring(path, width, height, radius=RADIUS, thickness=layout.RING):
    """The focus ring around a tile or a channel's picture: white (the skin tints it), clear inside and outside."""
    w, h, t = (width + 2 * thickness) * SCALE, (height + 2 * thickness) * SCALE, thickness * SCALE
    image = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, w - 1, h - 1), (radius + thickness) * SCALE, fill=WHITE)
    draw.rounded_rectangle((t, t, w - 1 - t, h - 1 - t), radius * SCALE, fill=(0, 0, 0, 0))
    save(image, path, (width + 2 * thickness, height + 2 * thickness))


def pill(path, width=96, height=40):
    image = Image.new("RGBA", (width * SCALE, height * SCALE), (0, 0, 0, 0))
    ImageDraw.Draw(image).rounded_rectangle((0, 0, width * SCALE - 1, height * SCALE - 1), height * SCALE / 2, fill=WHITE)
    save(image, path, (width, height))


def fade(path, width=1360, height=765):
    """Over the detail page's picture (top right): the background at its left and bottom edges, clear at the top right,
    so the picture runs into the page without an edge."""
    image = Image.new("RGBA", (width, height))
    pixels = image.load()

    def ease(t):
        t = max(0.0, min(1.0, t))
        return t * t * (3 - 2 * t)

    for x in range(width):
        left = ease(1 - x / (width * 0.5))
        for y in range(height):
            pixels[x, y] = BACKGROUND + (int(255 * max(left, ease((y / height - 0.45) / 0.55))),)
    image.save(path, optimize=True)


def line_icon(draw_shape):
    def draw_it(path, size=64):
        big = size * SCALE
        image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
        draw_shape(ImageDraw.Draw(image), big / 64)
        save(image, path, (size, size))
    return draw_it


def _width(u):
    return round(4.5 * u)


@line_icon
def icon_home(d, u):
    d.line([(10 * u, 30 * u), (32 * u, 11 * u), (54 * u, 30 * u)], fill=WHITE, width=_width(u), joint="curve")
    d.rounded_rectangle((17 * u, 28 * u, 47 * u, 53 * u), 4 * u, outline=WHITE, width=_width(u))


@line_icon
def icon_live(d, u):
    d.ellipse((26 * u, 26 * u, 38 * u, 38 * u), fill=WHITE)
    for r, start in ((14, -50), (24, -50)):
        box = (32 * u - r * u, 32 * u - r * u, 32 * u + r * u, 32 * u + r * u)
        d.arc(box, start, start + 100, fill=WHITE, width=_width(u))
        d.arc(box, start + 180, start + 280, fill=WHITE, width=_width(u))


@line_icon
def icon_continue(d, u):
    d.ellipse((8 * u, 8 * u, 56 * u, 56 * u), outline=WHITE, width=_width(u))
    d.polygon([(26 * u, 21 * u), (26 * u, 43 * u), (44 * u, 32 * u)], fill=WHITE)


@line_icon
def icon_library(d, u):
    for x, y in ((10, 10), (35, 10), (10, 35), (35, 35)):
        d.rounded_rectangle((x * u, y * u, (x + 19) * u, (y + 19) * u), 4 * u, outline=WHITE, width=_width(u))


@line_icon
def icon_starred(d, u):
    points = []
    for i in range(10):
        r = 25 if i % 2 == 0 else 12.5
        a = math.radians(-90 + i * 36)
        points.append((32 * u + r * u * math.cos(a), 33 * u + r * u * math.sin(a)))
    d.polygon(points, outline=WHITE, width=round(3.5 * u))


@line_icon
def icon_channels(d, u):
    d.ellipse((21 * u, 8 * u, 43 * u, 30 * u), outline=WHITE, width=_width(u))
    d.arc((9 * u, 34 * u, 55 * u, 80 * u), 180, 360, fill=WHITE, width=_width(u))


@line_icon
def icon_search(d, u):
    d.ellipse((9 * u, 9 * u, 41 * u, 41 * u), outline=WHITE, width=_width(u))
    d.line([(38 * u, 38 * u), (54 * u, 54 * u)], fill=WHITE, width=round(6 * u))


@line_icon
def icon_settings(d, u):
    for i in range(8):
        a = math.radians(i * 45)
        x, y = 32 * u + 21 * u * math.cos(a), 32 * u + 21 * u * math.sin(a)
        d.ellipse((x - 6 * u, y - 6 * u, x + 6 * u, y + 6 * u), fill=WHITE)
    d.ellipse((13 * u, 13 * u, 51 * u, 51 * u), fill=WHITE)
    d.ellipse((24 * u, 24 * u, 40 * u, 40 * u), fill=(0, 0, 0, 0))


def shade(path, top, width=8, height=256, strongest=215):
    """Behind the player's controls, over the video: dark at the screen's edge, clear towards the middle."""
    image = Image.new("RGBA", (width, height))
    pixels = image.load()
    for y in range(height):
        t = (height - 1 - y) / (height - 1) if top else y / (height - 1)
        alpha = int(strongest * (t * t * (3 - 2 * t)))
        for x in range(width):
            pixels[x, y] = (0, 0, 0, alpha)
    image.save(path, optimize=True)


def switch(path, on, dim, width=68, height=36, knob=28):
    """A settings row's switch, whole: a list's layout shows a property's picture anew when it changes, but not a
    control whose visibility depends on one (see make_skin.settings_page)."""
    big_w, big_h, inset = width * SCALE, height * SCALE, (height - knob) // 2 * SCALE
    image = Image.new("RGBA", (big_w, big_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    alpha = 110 if dim else 255
    draw.rounded_rectangle((0, 0, big_w - 1, big_h - 1), big_h / 2,
                           fill=(VIOLET if on else (58, 59, 66)) + (alpha,))
    left = big_w - inset - knob * SCALE if on else inset
    draw.ellipse((left, inset, left + knob * SCALE, inset + knob * SCALE),
                 fill=((255, 255, 255) if on else (154, 156, 163)) + (alpha,))
    save(image, path, (width, height))


def dot(path, size=80):
    image = Image.new("RGBA", (size * SCALE, size * SCALE), (0, 0, 0, 0))
    ImageDraw.Draw(image).ellipse((0, 0, size * SCALE - 1, size * SCALE - 1), fill=WHITE)
    save(image, path, (size, size))


def _triangle(d, u, left, right, flip=False):
    points = [(left * u, 16 * u), (left * u, 48 * u), (right * u, 32 * u)]
    if flip:
        points = [(64 * u - x, y) for x, y in points]
    d.polygon(points, fill=WHITE)


@line_icon
def osd_play(d, u):
    _triangle(d, u, 20, 50)


@line_icon
def osd_pause(d, u):
    d.rounded_rectangle((17 * u, 14 * u, 27 * u, 50 * u), 2 * u, fill=WHITE)
    d.rounded_rectangle((37 * u, 14 * u, 47 * u, 50 * u), 2 * u, fill=WHITE)


@line_icon
def osd_back(d, u):
    _triangle(d, u, 8, 32, flip=True)
    _triangle(d, u, 32, 56, flip=True)


@line_icon
def osd_forward(d, u):
    _triangle(d, u, 8, 32)
    _triangle(d, u, 32, 56)


@line_icon
def osd_previous(d, u):
    d.rectangle((12 * u, 16 * u, 18 * u, 48 * u), fill=WHITE)
    _triangle(d, u, 14, 46, flip=True)


@line_icon
def osd_next(d, u):
    d.rectangle((46 * u, 16 * u, 52 * u, 48 * u), fill=WHITE)
    _triangle(d, u, 14, 46)


@line_icon
def osd_highlight(d, u):
    d.polygon([(36 * u, 6 * u), (14 * u, 36 * u), (30 * u, 36 * u), (26 * u, 58 * u), (50 * u, 26 * u),
               (34 * u, 26 * u)], fill=WHITE)


@line_icon
def osd_moments(d, u):
    for y in (17, 32, 47):
        d.ellipse((9 * u, (y - 4) * u, 17 * u, (y + 4) * u), fill=WHITE)
        d.line([(24 * u, y * u), (55 * u, y * u)], fill=WHITE, width=_width(u))


@line_icon
def osd_bookmark(d, u):
    d.line([(18 * u, 56 * u), (18 * u, 10 * u), (46 * u, 10 * u), (46 * u, 56 * u), (32 * u, 43 * u), (18 * u, 56 * u)],
           fill=WHITE, width=_width(u), joint="curve")


@line_icon
def osd_chat(d, u):
    d.rounded_rectangle((8 * u, 10 * u, 56 * u, 44 * u), 8 * u, outline=WHITE, width=_width(u))
    d.polygon([(18 * u, 42 * u), (18 * u, 56 * u), (32 * u, 42 * u)], fill=WHITE)


@line_icon
def osd_subtitles(d, u):
    d.rounded_rectangle((6 * u, 12 * u, 58 * u, 52 * u), 7 * u, outline=WHITE, width=_width(u))
    d.line([(16 * u, 32 * u), (40 * u, 32 * u)], fill=WHITE, width=_width(u))
    d.line([(16 * u, 42 * u), (30 * u, 42 * u)], fill=WHITE, width=_width(u))
    d.line([(36 * u, 42 * u), (48 * u, 42 * u)], fill=WHITE, width=_width(u))


@line_icon
def osd_theater(d, u):
    d.rounded_rectangle((5 * u, 12 * u, 59 * u, 52 * u), 5 * u, outline=WHITE, width=_width(u))
    d.rectangle((8 * u, 15 * u, 41 * u, 34 * u), fill=WHITE)
    d.line([(44 * u, 14 * u), (44 * u, 50 * u)], fill=WHITE, width=round(3 * u))
    for y in (22, 30, 38):
        d.line([(48 * u, y * u), (55 * u, y * u)], fill=WHITE, width=round(3 * u))


@line_icon
def osd_stop(d, u):
    d.rounded_rectangle((16 * u, 16 * u, 48 * u, 48 * u), 4 * u, fill=WHITE)


def badge(path, color, glyph, size=66):
    """A chat badge's icon (kodeck/chatlines.py): a white sign on a rounded square of its colour, in a 64 unit grid;
    drawn three times the size it shows at, for 4K."""
    big = size * SCALE
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, big - 1, big - 1), big * 12 / 64, fill=color + (255,))
    glyph(draw, big / 64)
    save(image, path, (size, size))


def badge_camera(d, u):
    d.rounded_rectangle((12 * u, 20 * u, 40 * u, 44 * u), 4 * u, fill=WHITE)
    d.polygon([(42 * u, 32 * u), (54 * u, 22 * u), (54 * u, 42 * u)], fill=WHITE)


def badge_sword(d, u):
    d.line([(20 * u, 44 * u), (50 * u, 14 * u)], fill=WHITE, width=round(7 * u))
    d.polygon([(46 * u, 12 * u), (54 * u, 10 * u), (52 * u, 18 * u)], fill=WHITE)
    d.line([(14 * u, 36 * u), (28 * u, 50 * u)], fill=WHITE, width=round(6 * u))
    d.line([(20 * u, 44 * u), (11 * u, 53 * u)], fill=WHITE, width=round(6 * u))


def badge_diamond(d, u):
    d.polygon([(20 * u, 16 * u), (44 * u, 16 * u), (54 * u, 28 * u), (32 * u, 52 * u), (10 * u, 28 * u)], fill=WHITE)


def badge_star(d, u):
    points = []
    for i in range(10):
        r = (22 if i % 2 == 0 else 9.5) * u
        angle = math.pi / 2 + i * math.pi / 5
        points.append((32 * u + r * math.cos(angle), 34 * u - r * math.sin(angle)))
    d.polygon(points, fill=WHITE)


def badge_check(d, u):
    d.line([(15 * u, 33 * u), (27 * u, 45 * u), (50 * u, 20 * u)], fill=WHITE, width=round(8 * u), joint="curve")


def badge_gift(d, u):
    d.rectangle((14 * u, 32 * u, 50 * u, 52 * u), fill=WHITE)
    d.rectangle((11 * u, 21 * u, 53 * u, 29 * u), fill=WHITE)
    for side in (-1, 1):  # the ribbon's two loops, tied in the middle
        d.line([(32 * u, 20 * u), ((32 + side * 10) * u, 9 * u), ((32 + side * 14) * u, 17 * u), (32 * u, 20 * u)],
               fill=WHITE, width=round(4 * u), joint="curve")


# a badge's icon: its colour (as Twitch's and YouTube's) and its sign
BADGES = {"broadcaster": ((233, 25, 22), badge_camera), "moderator": ((0, 173, 3), badge_sword),
          "vip": ((224, 5, 185), badge_diamond), "subscriber": ((130, 5, 180), badge_star),
          "member": ((43, 166, 64), badge_star), "verified": ((145, 70, 255), badge_check),
          "gift": ((124, 58, 237), badge_gift)}


def player_art(media):
    shade(media / "kodeck-shade-top.png", True)
    shade(media / "kodeck-shade-bottom.png", False)
    dot(media / "kodeck-dot.png")
    for on in (True, False):
        for dim in (False, True):
            switch(media / ("kodeck-switch-%s%s.png" % ("on" if on else "off", "-dim" if dim else "")), on, dim)
    icons = {"play": osd_play, "pause": osd_pause, "back": osd_back, "forward": osd_forward, "previous": osd_previous,
             "next": osd_next, "highlight": osd_highlight, "moments": osd_moments, "bookmark": osd_bookmark,
             "chat": osd_chat, "theater": osd_theater, "subtitles": osd_subtitles, "stop": osd_stop}
    for name, draw_it in icons.items():
        draw_it(media / ("kodeck-osd-%s.png" % name))
    for name, (color, glyph) in BADGES.items():
        badge(media / ("kodeck-badge-%s.png" % name), color, glyph)


if __name__ == "__main__":
    plugin = ROOT / "plugin.video.kodeck"
    media = plugin / "resources" / "skins" / "default" / "media"
    icon(plugin / "icon.png")
    fanart(plugin / "fanart.jpg")
    white(media / "kodeck-white.png")
    icon(media / "kodeck-logo.png", 120)
    icon(ROOT / "repository.kodeck" / "icon.png")
    for name, size in (("row", layout.ROW_TILE), ("grid", layout.GRID_TILE)):
        mask(media / ("kodeck-mask-%s.png" % name), *size)
        # a new name for the clear-cornered ring: Kodi kept drawing the old one, whose corners were filled, by its name
        ring(media / ("kodeck-focus-%s.png" % name), *size)
    mask(media / "kodeck-mask-channel.png", layout.CHANNEL_PICTURE, layout.CHANNEL_PICTURE, layout.CHANNEL_PICTURE // 2)
    ring(media / "kodeck-focus-channel.png", layout.CHANNEL_PICTURE, layout.CHANNEL_PICTURE, layout.CHANNEL_PICTURE // 2)
    pill(media / "kodeck-pill.png")
    fade(media / "kodeck-fade.png")
    icons = {"home": icon_home, "live": icon_live, "continue": icon_continue, "library": icon_library,
             "starred": icon_starred, "channels": icon_channels, "search": icon_search, "settings": icon_settings}
    for name, draw_it in icons.items():
        draw_it(media / ("kodeck-icon-%s.png" % name))
    player_art(media)
