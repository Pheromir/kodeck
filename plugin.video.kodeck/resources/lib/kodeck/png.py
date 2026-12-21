"""PNG pictures written without Pillow: the timeline, and a grey frame where Pillow is missing."""

import struct
import zlib

COLOR_TYPES = {1: 0, 4: 6}  # bytes a pixel has: grey, RGBA


def _chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def encode(pixels, width, height, channels):
    """The PNG of `pixels`, row by row, each of `channels` bytes (1: grey, 4: RGBA)."""
    row = width * channels
    rows = b"".join(b"\0" + bytes(pixels[y * row:(y + 1) * row]) for y in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, COLOR_TYPES[channels], 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header) + _chunk(b"IDAT", zlib.compress(rows, 6))
            + _chunk(b"IEND", b""))
