import sys
import unittest
from pathlib import Path
from xml.etree import ElementTree

from . import kodi_stubs

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import make_skin  # noqa: E402


class Windows(unittest.TestCase):
    def test_the_files_are_what_it_writes(self):
        written = make_skin.windows()
        self.assertEqual(sorted(path.name for path in make_skin.OUT.glob("*.xml")), sorted(written))
        for name, xml in written.items():
            self.assertEqual((make_skin.OUT / name).read_text(encoding="utf-8"), xml, name)
            ElementTree.fromstring(xml.encode("utf-8"))

    def test_the_link_box_has_no_empty_square_while_the_code_is_on_its_way(self):
        def squares(**properties):
            drawn = kodi_stubs.Drawn("script-kodeck-link.xml", {"kodeck." + k: v for k, v in properties.items()})
            return [image[4] for image in drawn.images if image[2] == image[3]], [label[4] for label in drawn.labels]
        images, labels = squares()
        self.assertEqual((images, [text for text in labels if "30203" in text]), ([], []))
        images, labels = squares(qr="code.png")
        self.assertEqual((images[-1], len([text for text in labels if "30203" in text])), ("code.png", 1))

    def test_a_tiles_mark_is_clear_of_its_badges(self):
        """The state's goes along the top, as wide as its text; the length and how far it was watched are at the bottom."""
        tree = ElementTree.fromstring(make_skin.windows()["script-kodeck-main.xml"].encode("utf-8"))
        seen = 0

        def where(tile, *names):
            return [tuple(int(c.findtext(side)) for side in ("left", "top", "width", "height")) for c in tile.iter("control")
                    if any(name in "".join(c.itertext()) for name in names) and not c.findall("control")]
        for tile in [layout for tag in ("itemlayout", "focusedlayout") for layout in tree.iter(tag)]:
            others = where(tile, "Property(live)", "Property(statesize)", "Property(length)", "PercentPlayed")
            for left, top, width, height in where(tile, "Property(mark)") if others else ():
                seen += 1
                for x, y, w, h in others:
                    self.assertTrue(left + width <= x or x + w <= left or top + height <= y or y + h <= top, (left, top, x, y))
        self.assertEqual(seen, 2 * 2 * 4)  # a plate and the mark, focused or not, in Home's rows and the grid

    def test_a_text_is_no_xml(self):
        for part in (make_skin.label(0, 0, 1, 1, "you & <me>", "font10"), make_skin.image(0, 0, 1, 1, "a&b.png"),
                     make_skin.visible("1 < 2")):
            ElementTree.fromstring(part)


if __name__ == "__main__":
    unittest.main()
