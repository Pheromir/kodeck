"""What a TrueType or OpenType font can show, and how tall its lines are, read from the font's file.

Kodi draws its labels with the active skin's fonts only, and a character a font lacks as an empty box: an add-on can't
bring a font of its own for them. So Kodeck reads the skin's font to leave out what would be a box (emoji in a
stream's title, say), and to make a text box exactly as high as whole lines. Nothing here imports Kodi."""

import bisect
import struct
import xml.etree.ElementTree as ET


class Font:
    """`line` is a line's height for a font size of 1; `has(codepoint)` whether the font has a glyph for it, and
    `width(text)` how far a text advances, for a font size of 1 (without kerning, which Kodi adds: a pixel or two in a
    line)."""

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
        self.units = units
        self.cmap, self.table = tables[b"cmap"], self._best(tables[b"cmap"])
        metrics = struct.unpack(">H", tables[b"hhea"][34:36])[0]
        hmtx = tables.get(b"hmtx", b"")
        self.advances = [struct.unpack(">H", hmtx[4 * g:4 * g + 2])[0] for g in range(min(metrics, len(hmtx) // 4))]
        self.widths = {}  # codepoint: its advance, for a font size of 1

    def width(self, text):
        total = 0.0
        for c in text:
            code = ord(c)
            advance = self.widths.get(code)
            if advance is None:
                glyph = self.glyph(code)
                units = self.advances[min(glyph, len(self.advances) - 1)] if self.advances else self.units // 2
                advance = self.widths[code] = units / self.units
            total += advance
        return total

    def glyph(self, codepoint):
        """The glyph a character is drawn with; 0 (the font's box) for one it lacks."""
        cmap, (rank, offset) = self.cmap, self.table
        if rank == 2:
            groups = struct.unpack(">I", cmap[offset + 12:offset + 16])[0]
            low, high = 0, groups - 1
            while low <= high:
                middle = (low + high) // 2
                first, last, glyph = struct.unpack(">III", cmap[offset + 16 + 12 * middle:offset + 28 + 12 * middle])
                if codepoint < first:
                    high = middle - 1
                elif codepoint > last:
                    low = middle + 1
                else:
                    return glyph + codepoint - first
            return 0
        if codepoint > 0xFFFF:
            return 0
        segments = struct.unpack(">H", cmap[offset + 6:offset + 8])[0] // 2
        ends_at = offset + 14
        starts_at = ends_at + 2 * segments + 2
        deltas_at, offsets_at = starts_at + 2 * segments, starts_at + 4 * segments
        ends = struct.unpack(">%dH" % segments, cmap[ends_at:ends_at + 2 * segments])
        i = bisect.bisect_left(ends, codepoint)
        if i >= segments:
            return 0
        start, delta, range_offset = (struct.unpack(">H", cmap[at + 2 * i:at + 2 * i + 2])[0]
                                      for at in (starts_at, deltas_at, offsets_at))
        if codepoint < start:
            return 0
        if range_offset == 0:
            return (codepoint + delta) & 0xFFFF
        where = offsets_at + 2 * i + range_offset + 2 * (codepoint - start)
        glyph = struct.unpack(">H", cmap[where:where + 2])[0] if where + 2 <= len(cmap) else 0
        return (glyph + delta) & 0xFFFF if glyph else 0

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
    def _best(cmap):
        """`(rank, offset)` of the font's best Unicode table: 2 for one of all of Unicode, 1 for its first 65536."""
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
        return best

    @classmethod
    def _ranges(cls, cmap):
        """The code points the font maps to a glyph, as `(first, last)`, from its best Unicode table."""
        rank, offset = cls._best(cmap)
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
