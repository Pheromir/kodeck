"""Draws the add-ons' icon and fanart and the dialog's plain texture (needs Pillow). Run once after changing them."""

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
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
    big = size * SCALE
    image = Image.new("RGB", (big, big), VIOLET)
    logo(ImageDraw.Draw(image), big / 2, big / 2, big / 64, VIOLET, (255, 255, 255))
    path.parent.mkdir(parents=True, exist_ok=True)
    image.resize((size, size), Image.LANCZOS).save(path, optimize=True)


def fanart(path, width=1920, height=1080):
    image = Image.new("RGB", (width * SCALE, height * SCALE), DARK)
    logo(ImageDraw.Draw(image), width * SCALE * 0.72, height * SCALE / 2, height * SCALE / 80, DARK, (44, 40, 60))
    image.resize((width, height), Image.LANCZOS).save(path, quality=90)


def white(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (8, 8), (255, 255, 255)).save(path)


if __name__ == "__main__":
    plugin = ROOT / "plugin.video.kodideck"
    icon(plugin / "icon.png")
    fanart(plugin / "fanart.jpg")
    white(plugin / "resources" / "skins" / "default" / "media" / "white.png")
    icon(ROOT / "repository.kodideck" / "icon.png")
