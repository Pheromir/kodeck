"""What a TrueType or OpenType font can show, and how tall its lines are, read from the font's file.

Kodi draws its labels with the active skin's fonts only, and a character a font lacks as an empty box: an add-on can't
bring a font of its own for them. So Kodeck reads the skin's font to leave out what would be a box (emoji in a
stream's title, say), and to make a text box exactly as high as whole lines. Nothing here imports Kodi."""

import bisect
import struct
import xml.etree.ElementTree as ET


class Font:
    """`line` is a line's height for a font size of 1; `has(codepoint)` whether the font has a glyph for it."""

    def __init__(self, data):
        start = struct.unpack(">I", data[12:16])[0] if data[:4] == b"ttcf" else 0  # a collection: its first font
        count = struct.unpack(">H", data[start + 4:start + 6])[0]
        tables = {}
        for i in range(count):
            tag, _, offset, length = struct.unpack(">4sIII", data[start + 12 + 16 * i:start + 28 + 16 * i])
            tables[tag] = data[offset:offset + length]
        units = struct.unpack(">H", tables[b"head"][18:20])[0]
        ascender, descender, gap = struct.unpack(">hhh", tables[b"hhea"][4:10])
        self.line = (ascender - descender + gap) / units
        self.starts, self.ends = self._merged(self._ranges(tables[b"cmap"]))

    def has(self, codepoint):
        index = bisect.bisect_right(self.starts, codepoint) - 1
        return index >= 0 and codepoint <= self.ends[index]

    @staticmethod
    def _merged(ranges):
        starts, ends = [], []
        for first, last in sorted(ranges):
            if ends and first <= ends[-1] + 1:
                ends[-1] = max(ends[-1], last)
            else:
                starts.append(first)
                ends.append(last)
        return starts, ends

    @staticmethod
    def _ranges(cmap):
        """The code points the font maps to a glyph, as `(first, last)`, from its best Unicode table."""
        best = None
        for i in range(struct.unpack(">H", cmap[2:4])[0]):
            platform, encoding, offset = struct.unpack(">HHI", cmap[4 + 8 * i:12 + 8 * i])
            table_format = struct.unpack(">H", cmap[offset:offset + 2])[0]
            if (platform, encoding) in ((3, 10), (0, 4), (0, 6)) and table_format == 12:
                rank = 2  # all of Unicode
            elif (platform == 3 and encoding == 1 or platform == 0) and table_format == 4:
                rank = 1  # its first 65536 characters
            else:
                continue
            if best is None or rank > best[0]:
                best = (rank, offset)
        if best is None:
            raise ValueError("no Unicode table")
        rank, offset = best
        if rank == 2:
            groups = struct.unpack(">I", cmap[offset + 12:offset + 16])[0]
            return [struct.unpack(">II", cmap[offset + 16 + 12 * g:offset + 24 + 12 * g]) for g in range(groups)]
        segments = struct.unpack(">H", cmap[offset + 6:offset + 8])[0] // 2
        at = offset + 14
        ends = struct.unpack(">%dH" % segments, cmap[at:at + 2 * segments])
        at += 2 * segments + 2
        starts = struct.unpack(">%dH" % segments, cmap[at:at + 2 * segments])
        at += 2 * segments
        deltas = struct.unpack(">%dH" % segments, cmap[at:at + 2 * segments])
        at += 2 * segments
        offsets = struct.unpack(">%dH" % segments, cmap[at:at + 2 * segments])
        ranges = []
        for i in range(segments):
            if starts[i] == 0xFFFF:
                continue
            if offsets[i] == 0:
                ranges.append((starts[i], ends[i]))
                continue
            # glyphs listed one by one: a 0 among them is a character the font lacks after all
            for code in range(starts[i], ends[i] + 1):
                where = at + 2 * i + offsets[i] + 2 * (code - starts[i])
                glyph = struct.unpack(">H", cmap[where:where + 2])[0] if where + 2 <= len(cmap) else 0
                if glyph and (glyph + deltas[i]) & 0xFFFF:
                    ranges.append((code, code))
        return ranges


def fontset(xml_text, wanted):
    """`{font name: (file name, size, line spacing)}` of a skin's Font.xml: its fontset `wanted`, else its first, as
    Kodi takes it."""
    sets = ET.fromstring(xml_text).findall("fontset")
    chosen = next((s for s in sets if s.get("id") == wanted), sets[0] if sets else None)
    found = {}
    for font in chosen.findall("font") if chosen is not None else []:
        name, filename = (font.findtext("name") or "").strip(), (font.findtext("filename") or "").strip()
        if not name or not filename or name in found:
            continue
        try:
            found[name] = (filename, float(font.findtext("size") or 20), float(font.findtext("linespacing") or 1.0))
        except ValueError:
            continue
    return found
