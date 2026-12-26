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

    def test_a_text_is_no_xml(self):
        for part in (make_skin.label(0, 0, 1, 1, "you & <me>", "font10"), make_skin.image(0, 0, 1, 1, "a&b.png"),
                     make_skin.visible("1 < 2")):
            ElementTree.fromstring(part)


if __name__ == "__main__":
    unittest.main()
