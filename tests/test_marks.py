import math
import os
import tempfile
import unittest
import zlib

from kodeck import marks

# the mark of Tapedeck's example extension (docs/extensions.md): numbers without blanks, an arc's written once for two
DEMO = "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zM9.5 7.5l7 4.5-7 4.5z"


def covered(path, size=24):
    return marks.coverage(marks.outline(path), size)


def area(path, size=96):
    """In units of the marks' grid."""
    return sum(covered(path, size)) / 255 * (24 / size) ** 2


class Shapes(unittest.TestCase):
    def test_what_a_shape_covers_of_a_pixel(self):
        alpha = covered("M6 6h12v12H6z")
        self.assertEqual(sum(alpha), 144 * 255)
        self.assertEqual([alpha[6 * 24 + x] for x in (5, 6, 17, 18)], [0, 255, 255, 0])
        alpha = covered("M6.5 6h1v1h-1z")
        self.assertEqual([round(alpha[6 * 24 + x] / 255, 1) for x in (5, 6, 7, 8)], [0, 0.5, 0.5, 0])
        self.assertEqual(round(covered("M6 6.4h1v.4h-1z")[6 * 24 + 6] / 255, 1), 0.4)

    def test_a_hole_is_drawn_the_other_way_round(self):
        self.assertEqual(round(area("M2 2h20v20H2zM8 8v8h8V8z")), 400 - 64)
        self.assertEqual(round(area("M2 2h20v20H2zM8 8h8v8H8z")), 400)
        self.assertAlmostEqual(area(DEMO), math.pi * 100 - 31.5, delta=1)

    def test_curves_and_arcs(self):
        self.assertAlmostEqual(area("M12 3a9 9 0 0 1 0 18a9 9 0 0 1 0-18z"), math.pi * 81, delta=1)
        self.assertAlmostEqual(area("M12 6a10 6 0 1 1 0 12a10 6 0 1 1 0-12z"), math.pi * 60, delta=1)
        self.assertAlmostEqual(area("M12 2a10 6 90 0 1 0 20a10 6 90 0 1 0-20z"), math.pi * 60, delta=1)  # turned
        # one curve, written as the smooth ones, and as the cubic a quadratic is
        self.assertEqual(covered("M2 12Q7 2 12 12T22 12z"), covered("M2 12Q7 2 12 12Q17 22 22 12z"))
        self.assertEqual(covered("M2 12c0-6 6-6 10 0s10 6 10 0z"), covered("M2 12C2 6 8 6 12 12C16 18 22 18 22 12z"))
        self.assertAlmostEqual(area("M2 12Q12 0 22 12z"), area("M2 12C8.6667 4 15.3333 4 22 12z"), delta=0.2)

    def test_numbers_as_short_as_they_can_be(self):
        self.assertEqual(covered("M3 12a9 9 0 1018 0A9 9 0 103 12z"), covered("M3 12a9 9 0 1 0 18 0A9 9 0 1 0 3 12z"))
        self.assertEqual(covered("M6.5.5l1.5-.25.5 9z"), covered("M 6.5 0.5 L 8 0.25 L 8.5 9.25 Z"))
        self.assertEqual(covered("m2,2 5 0 0,5-5 0z"), covered("M2 2L7 2L7 7L2 7Z"))
        self.assertEqual(covered("M1e1 2h.2e1v2H10z"), covered("M10 2h2v2h-2z"))

    def test_what_is_no_path(self):
        for path in ("", "hello", "5 5", "M1", "M1 1L", "M1 1h", "M0 0h1e999v5z", "M1 1a5 5 0 2 0 5 5z", "M1 1x5", "M1 1l5 5?"):
            with self.assertRaises(ValueError, msg=path):
                marks.outline(path)

    def test_what_lies_outside_is_cut_off(self):
        self.assertEqual(sum(covered("M-50-50h100v100h-100z")), 24 * 24 * 255)
        self.assertEqual(sum(covered("M30 2h10v10H30z")), 0)


class Marks(unittest.TestCase):
    def test_colours_are_tapedecks(self):
        """As its web app has them in its dark look (inBothThemes): lighter where they couldn't be seen."""
        for color, seen in (("#9146ff", "#a16fff"), ("#ec1845", "#ff455c"), ("#f97316", "#f97316"), ("#05B0FA", "#05b0fa"),
                            ("#008000", "#37a132"), ("#c22934", "#f1585a"), ("#000000", "#8c8c8c"), ("#0000ff", "#5287ff")):
            self.assertEqual(marks.seen(color), seen, color)
        for none in (None, "", "red", "#12345", "#12345g", 5):
            self.assertEqual(marks.seen(none), marks.MUTED)

    def test_those_built_in_are_drawn(self):
        for name, (path, _) in dict(marks.BUILT_IN, plug=marks.PLUG).items():
            self.assertTrue(60 < area(path) < 300, name)
        # their holes: Twitch's bubble, YouTube's triangle, the globe between its lines, the plug's body
        for (path, _), x, y in ((marks.BUILT_IN["twitch"], 12.8, 10), (marks.BUILT_IN["youtube"], 11.5, 12),
                                (marks.BUILT_IN["other"], 10, 8), (marks.PLUG, 12, 12)):
            self.assertEqual(covered(path, 96)[int(y * 4) * 96 + int(x * 4)], 0, path[:20])

    def test_a_picture_of_one(self):
        folder = tempfile.mkdtemp(prefix="kodeck-test-")
        self.addCleanup(lambda: [os.remove(os.path.join(folder, n)) for n in os.listdir(folder)] and os.rmdir(folder))
        path = marks.picture(folder, (DEMO, "#f97316"))
        with open(path, "rb") as f:
            data = f.read()
        self.assertEqual((data[:8], data[16:24]), (b"\x89PNG\r\n\x1a\n", bytes([0, 0, 0, marks.SIZE] * 2)))
        rows = zlib.decompress(data[data.index(b"IDAT") + 4:data.index(b"IEND") - 8])
        # left of its hole; where nothing is drawn its colour stays too: scaled, its edge would darken else
        beside = marks.SIZE // 2 * (4 * marks.SIZE + 1) + 1 + 4 * (marks.SIZE // 6)
        self.assertEqual((rows[beside:beside + 4], rows[1:5]), (b"\xf9\x73\x16\xff", b"\xf9\x73\x16\x00"))
        # it is kept, one for each colour; what can't be drawn is the plug
        self.assertEqual(marks.picture(folder, (DEMO, "#f97316")), path)
        self.assertNotEqual(marks.picture(folder, (DEMO, "#05b0fa")), path)
        self.assertEqual(marks.picture(folder, ("nonsense", "#05b0fa")), marks.picture(folder, marks.PLUG))
        self.assertEqual(len(os.listdir(folder)), 3)


if __name__ == "__main__":
    unittest.main()
