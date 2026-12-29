"""The services' marks (Twitch's, or the one an extension brings) as pictures. Tapedeck has each as an SVG path in one
colour, on a grid of 24 by 24, which Kodi can't draw: it is drawn here, the first time it shows, and kept. Nothing here
imports Kodi."""

import math
import re

from . import files, png

GRID = 24
SIZE = 96  # pixels a picture is wide and high: enough for 4K, where the largest shows at 68
LINES = 5  # how many lines a pixel's height is looked at in
CURVE = 16  # lines a curve is drawn with, and
CIRCLE = 48  # a whole circle
FARTHEST = 1000  # what leads further than this from the grid's corner is no mark
MUTED = "#a1a1aa"  # Tapedeck's

# As Tapedeck's web app has them (icons.tsx, in its dark look): the platforms', a globe for other sites and a plug for a
# service without one. The last two are line drawings there, here the outlines of their lines
BUILT_IN = {
    "twitch": ("M4.3 2 3 5.5v14.2h4.9V22h2.7l2.3-2.3h3.6L21.4 15V2H4.3Zm15.3 12.1-3 3h-4.8L9.2 19.7v-2.6H5.1V3.8h14.5v10.3Z"
               "M16.5 7.4h-1.8v5.3h1.8V7.4Zm-4.9 0H9.8v5.3h1.8V7.4Z", "#a970ff"),
    "youtube": ("M21.6 7.2a2.5 2.5 0 0 0-1.8-1.8C18.2 5 12 5 12 5s-6.2 0-7.8.4a2.5 2.5 0 0 0-1.8 1.8C2 8.8 2 12 2 12s0 3.2.4 "
                "4.8a2.5 2.5 0 0 0 1.8 1.8c1.6.4 7.8.4 7.8.4s6.2 0 7.8-.4a2.5 2.5 0 0 0 1.8-1.8c.4-1.6.4-4.8.4-4.8s0-3.2-.4-"
                "4.8ZM10 15.1V8.9l5.2 3.1-5.2 3.1Z", "#f87171"),
    "kick": ("M4 3h5v5h2V6h2V4h2V3h5v6h-2v2h-2v2h2v2h2v6h-5v-1h-2v-2h-2v-2H9v5H4V3Z", "#53fc18"),
    "other": ("M2.125 12a9.875 9.875 0 1 0 19.75 0 9.875 9.875 0 1 0-19.75 0zM3.875 12a8.125 8.125 0 1 1 16.25 0 8.125 8.125 0 "
              "1 1-16.25 0zM6.625 12a5.375 9.875 0 1 0 10.75 0 5.375 9.875 0 1 0-10.75 0zM8.375 12a3.625 8.125 0 1 1 7.25 0 "
              "3.625 8.125 0 1 1-7.25 0zM3 11.125v1.75h18v-1.75z", MUTED),
}
PLUG = ("M5.125 6.625V12a5.875 5.875 0 0 0 5.875 5.875h2A5.875 5.875 0 0 0 18.875 12V6.625zM6.875 8.375h10.25V12A4.125 4.125 0 "
        "0 1 13 16.125h-2A4.125 4.125 0 0 1 6.875 12zM8.125 2.125v5h1.75v-5zM14.125 2.125v5h1.75v-5zM11.125 17v4.875h1.75V17z",
        MUTED)

COMMAND = re.compile(r"[\s,]*([MLHVCSQTAZ])", re.I)
NUMBER = re.compile(r"[\s,]*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)", re.ASCII)
FLAG = re.compile(r"[\s,]*([01])")  # an arc's two: what follows may stand right behind them
TAKES = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}


def outline(path):
    """A path's shapes as polygons, its curves as short lines; ValueError for what is no path."""
    shapes, at, command = [], 0, ""
    here = first = control = (0.0, 0.0)
    while path[at:].strip(" ,\t\r\n"):
        found = COMMAND.match(path, at)
        if found:
            command, at = found.group(1), found.end()
        elif command in "Zz":  # also none at all
            raise ValueError("no command")
        else:
            command = {"M": "L", "m": "l"}.get(command, command)  # more numbers for the one before
        kind, numbers = command.upper(), []
        for index in range(TAKES[kind]):
            found = (FLAG if kind == "A" and index in (3, 4) else NUMBER).match(path, at)
            if not found or not abs(float(found.group(1))) <= FARTHEST:
                raise ValueError("no number")
            numbers.append(float(found.group(1)))
            at = found.end()
        if not shapes and kind != "M":
            raise ValueError("it doesn't begin with a place")
        x, y = here if command.islower() else (0.0, 0.0)
        before, control = control, None
        if kind == "Z":
            here = first
            shapes.append([here])  # what goes on without a new place goes on from there
            continue
        if kind == "H":
            points = [(x + numbers[0], here[1])]
        elif kind == "V":
            points = [(here[0], y + numbers[0])]
        elif kind == "A":
            points = arc(here, numbers, (x + numbers[5], y + numbers[6]))
        else:
            points = [(x + a, y + b) for a, b in zip(numbers[::2], numbers[1::2])]
        if kind in "ST":  # its first control point is the last one's mirror image
            mirrored = before[1] if before and before[0] in ("CS" if kind == "S" else "QT") else here
            points.insert(0, (2 * here[0] - mirrored[0], 2 * here[1] - mirrored[1]))
        if kind in "CSQT":
            control = kind, points[-2]
            points = curve([here] + points)
        here = points[-1]
        if kind == "M":
            first = here
            shapes.append([])
        shapes[-1] += points
    if not shapes or any(not abs(value) <= FARTHEST for shape in shapes for point in shape for value in point):
        raise ValueError("no shape")
    return shapes


def curve(points):
    """The points on a Bézier curve after its first."""
    found = []
    for step in range(1, CURVE + 1):
        t, left = step / CURVE, points
        while len(left) > 1:
            left = [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(left, left[1:])]
        found.append(left[0])
    return found


def arc(here, numbers, end):
    """The points on an ellipse's arc after its first, by its radii, turn and flags (SVG 1.1, F.6.5)."""
    rx, ry, turn, large, sweep = abs(numbers[0]), abs(numbers[1]), math.radians(numbers[2]), numbers[3], numbers[4]
    if not rx or not ry or here == end:
        return [end]
    cos, sin = math.cos(turn), math.sin(turn)
    dx, dy = (here[0] - end[0]) / 2, (here[1] - end[1]) / 2
    x, y = (cos * dx + sin * dy) / rx, (cos * dy - sin * dx) / ry  # as on a circle of radius 1
    distance = math.hypot(x, y)
    if distance > 1:  # too small to reach the end: as large as it has to be
        rx, ry, x, y, distance = rx * distance, ry * distance, x / distance, y / distance, 1.0
    off = math.sqrt(1 / distance ** 2 - 1) * (-1 if large == sweep else 1)
    cx, cy = off * y, -off * x
    begin = math.atan2(y - cy, x - cx)
    span = (math.atan2(-y - cy, -x - cx) - begin) % (2 * math.pi)
    if not sweep:
        span -= 2 * math.pi
    found, steps = [], max(1, math.ceil(abs(span) / (2 * math.pi) * CIRCLE))
    for step in range(1, steps):
        angle = begin + span * step / steps
        a, b = (cx + math.cos(angle)) * rx, (cy + math.sin(angle)) * ry
        found.append((cos * a - sin * b + (here[0] + end[0]) / 2, sin * a + cos * b + (here[1] + end[1]) / 2))
    return found + [end]


def coverage(shapes, size):
    """How much of each pixel the shapes cover, 0 to 255, row by row; filled as SVG does, wherever their outlines go round
    more often one way than the other."""
    scale, crossings = size / GRID, [[] for _ in range(size * LINES)]
    for shape in shapes:
        for (x0, y0), (x1, y1) in zip(shape, shape[1:] + shape[:1]):
            top, bottom = (y * scale * LINES - 0.5 for y in sorted((y0, y1)))
            for line in range(max(0, math.ceil(top)), min(len(crossings), math.ceil(bottom))):
                y = (line + 0.5) / LINES / scale
                crossings[line].append(((x0 + (y - y0) * (x1 - x0) / (y1 - y0)) * scale, 1 if y1 > y0 else -1))
    covered = bytearray()
    for y in range(size):
        row = [0.0] * (size + 1)
        for line in crossings[y * LINES:(y + 1) * LINES]:
            rounds, begin = 0, 0.0
            for x, turn in sorted(line):
                if rounds:
                    cover(row, max(0.0, begin), min(float(size), x))
                rounds, begin = rounds + turn, x
        covered += bytes(min(255, int(255 * part / LINES + 0.5)) for part in row[:size])
    return covered


def cover(row, begin, end):
    if begin >= end:
        return
    first, last = int(begin), int(end)
    if first == last:
        row[first] += end - begin
        return
    row[first] += first + 1 - begin
    for x in range(first + 1, last):
        row[x] += 1
    row[last] += end - last


def seen(color):
    """A mark's colour (`#rrggbb`) as Tapedeck's dark look has it, and here as well: as it is where it can be seen, else
    lighter in the same hue. For none Tapedeck's muted."""
    if not isinstance(color, str) or not re.fullmatch("#[0-9a-fA-F]{6}", color):
        return MUTED
    color = color.lower()
    light, chroma, hue = to_lch(color)
    while contrast(color) < 4.5 and light <= 1:
        color = from_lch(light, chroma, hue)
        light += 0.005
    return color


def linear(color):
    values = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in values]


def luminance(color):
    r, g, b = linear(color)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(color, background="#0c2a22"):
    """With the lightest of Tapedeck's dark backgrounds."""
    return (luminance(color) + 0.05) / (luminance(background) + 0.05)


def to_lch(color):
    """Lightness, chroma and hue in Björn Ottosson's OKLab."""
    r, g, b = linear(color)
    x, y, z = (value ** (1 / 3) for value in (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b,
                                              0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b,
                                              0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b))
    a = 1.9779984951 * x - 2.428592205 * y + 0.4505937099 * z
    b = 0.0259040371 * x + 0.7827717662 * y - 0.808675766 * z
    return 0.2104542553 * x + 0.793617785 * y - 0.0040720468 * z, math.hypot(a, b), math.atan2(b, a)


def from_lch(light, chroma, hue):
    """The colour, with as much of the chroma as a screen has."""
    def channels(c):
        a, b = c * math.cos(hue), c * math.sin(hue)
        x, y, z = ((light + of_a * a + of_b * b) ** 3 for of_a, of_b in (
            (0.3963377774, 0.2158037573), (-0.1055613458, -0.0638541728), (-0.0894841775, -1.291485548)))
        return (4.0767416621 * x - 3.3077115913 * y + 0.2309699292 * z,
                -1.2684380046 * x + 2.6097574011 * y - 0.3413193965 * z,
                -0.0041960863 * x - 0.7034186147 * y + 1.707614701 * z)

    def shown(c):
        return all(-1e-4 <= value <= 1 + 1e-4 for value in channels(c))
    low, high = (chroma, chroma) if shown(chroma) else (0.0, chroma)
    for _ in range(20):
        middle = (low + high) / 2
        low, high = (middle, high) if shown(middle) else (low, middle)
    values = (max(0.0, min(1.0, value)) for value in channels(low))
    return "#%02x%02x%02x" % tuple(int(255 * (12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055) + 0.5)
                                   for v in values)


def picture(folder, mark):
    """The file with a mark's picture, `mark` being `(path, colour)`; the plug's for one that can't be drawn."""
    path, color = mark
    address = "mark %d %s %s" % (SIZE, color, path)
    kept = files.kept(folder, address)
    if kept:
        return kept
    try:
        covered = coverage(outline(path), SIZE)
    except ValueError:
        return picture(folder, PLUG)
    pixels = b"".join(bytes.fromhex(color[1:]) + bytes([alpha]) for alpha in covered)
    return files.keep(folder, address, png.encode(pixels, SIZE, SIZE, 4))
