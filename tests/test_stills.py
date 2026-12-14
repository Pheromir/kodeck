import io
import unittest

from . import kodi_stubs

kodi_stubs.install()

from kodeck import stills  # noqa: E402


def decoded(png):
    """Width, height, mode and the rows' pixels of a PNG."""
    from PIL import Image
    with Image.open(io.BytesIO(png)) as picture:
        width, height = picture.size
        pixels = picture.tobytes()
        return width, height, picture.mode, [pixels[y * width:(y + 1) * width] for y in range(height)]


class Stills(unittest.TestCase):
    def test_grey_as_people_see_brightness(self):
        # BGRA: pure blue, green, red, white
        self.assertEqual(stills.gray(bytes([255, 0, 0, 255, 0, 255, 0, 255, 0, 0, 255, 255, 255, 255, 255, 255])),
                         bytes([28, 149, 76, 255]))
        self.assertEqual(stills.gray(bytes([0, 0, 255, 255]), rgba=True), bytes([28]))

    def test_a_grey_png(self):
        frame = bytes([0, 0, 255, 255, 255, 255, 255, 255]) * 3  # a 2×3 picture: red, white in each row
        width, height, colour, rows = decoded(stills.gray_png(frame, 2, 3))
        self.assertEqual((width, height, colour), (2, 3, "L"))
        self.assertEqual(rows, [bytes([76, 255])] * 3)

    def test_black_or_short_is_no_picture(self):
        self.assertIsNone(stills.gray_png(bytes([3, 3, 3, 255]) * 4, 2, 2))
        self.assertIsNone(stills.gray_png(bytes(8), 2, 2))

    def test_without_pillow_too(self):
        self.addCleanup(setattr, stills, "Image", stills.Image)
        stills.Image = None
        frame = bytes([0, 0, 255, 255, 255, 255, 255, 255]) * 3
        self.assertEqual(decoded(stills.gray_png(frame, 2, 3))[3], [bytes([76, 255])] * 3)
        self.assertIsNone(stills.gray_png(bytes([3, 3, 3, 255]) * 4, 2, 2))

    def test_capture_writes_it_where_asked(self):
        state = kodi_stubs.reset()
        state.frame = (bytes([90, 90, 90, 255]), 2.0)
        path = stills.capture(state.temp, "held-7")
        self.assertEqual(state.captures, [(640, 320)])
        with open(path, "rb") as f:
            width, height, _, rows = decoded(f.read())
        self.assertEqual((width, height, rows[0][:2]), (640, 320, bytes([90, 90])))
        state.frame = None
        self.assertIsNone(stills.capture(state.temp, "held-7"))


if __name__ == "__main__":
    unittest.main()
