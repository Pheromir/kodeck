"""The picture the player shows while a running recording waits for its stream (see live.py): the frame on screen,
in grey. Kodi hands out what it renders (xbmc.RenderCapture) as BGRA; Pillow, which Kodi brings, makes it grey, and
where it is missing the grey PNG is written here."""

import io
import os
import time

import xbmc

from . import files, png

try:
    from PIL import Image
except ImportError:  # pragma: no cover - Kodi brings it
    Image = None

WIDTH = 640  # what is taken of the frame: it is shown dimmed, behind a message
DARKEST = 8  # a frame no brighter than this anywhere is no picture: the capture failed, or the screen is black


def gray(bgra, rgba=False):
    """The grey of each BGRA (or RGBA) pixel, as people see brightness (ITU-R BT.601)."""
    blue, red = (bgra[2::4], bgra[0::4]) if rgba else (bgra[0::4], bgra[2::4])
    return bytes((29 * b + 150 * g + 77 * r) >> 8 for b, g, r in zip(blue, bgra[1::4], red))


def gray_png(bgra, width, height, rgba=False):
    """A grey PNG of a BGRA (or RGBA) picture; None when it is no picture (all but black, see DARKEST)."""
    if len(bgra) < width * height * 4:
        return None
    if Image is not None:
        picture = Image.frombuffer("RGBA", (width, height), bytes(bgra[:width * height * 4]), "raw",
                                   "RGBA" if rgba else "BGRA", 0, 1).convert("L")
        if picture.getextrema()[1] <= DARKEST:
            return None
        out = io.BytesIO()
        picture.save(out, "PNG")
        return out.getvalue()
    return written_png(gray(bgra[:width * height * 4], rgba), width, height)


def written_png(pixels, width, height):
    """A grey PNG of grey pixels, without Pillow; None when it is no picture."""
    if max(pixels) <= DARKEST:
        return None
    return png.encode(pixels, width, height, 1)


def capture(folder, name):
    """The frame on screen as a grey PNG in `folder`, named after `name` and the time (Kodi keeps a picture by its
    name); its path, or None where Kodi gives no frame."""
    capturer = xbmc.RenderCapture()
    aspect = capturer.getAspectRatio() or 16 / 9.0
    height = max(2, int(round(WIDTH / aspect / 2)) * 2)
    capturer.capture(WIDTH, height)
    data = capturer.getImage(2000)
    # Kodi's before 19 could hand out RGBA, and said so
    rgba = getattr(capturer, "getImageFormat", lambda: "BGRA")() == "RGBA"
    picture = gray_png(bytes(data or b""), WIDTH, height, rgba)
    if picture is None:
        return None
    path = os.path.join(folder, "%s-%d.png" % (name, int(time.time() * 1000)))
    files.write(path, picture)
    return path
