import os
import tempfile
import threading
import time
import unittest
from unittest import mock

from . import kodi_stubs

kodi_stubs.install()

from kodeck import sheets  # noqa: E402
from kodeck.api import Client  # noqa: E402

from .stub_server import StubServer  # noqa: E402

ENTRY = {"id": 7, "previews_at": 99}


def cell_color(cell):
    return (cell * 2, 255 - cell * 2, (cell * 37) % 256)


def sheet_jpeg():
    """A sheet as Tapedeck makes them, 10×10 frames of 160×90, each frame one colour."""
    import io
    from PIL import Image, ImageDraw
    picture = Image.new("RGB", (1600, 900))
    draw = ImageDraw.Draw(picture)
    for cell in range(100):
        row, column = divmod(cell, 10)
        draw.rectangle((column * 160, row * 90, column * 160 + 159, row * 90 + 89), fill=cell_color(cell))
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=95)
    return out.getvalue()


class SheetsTest(unittest.TestCase):
    def setUp(self):
        kodi_stubs.reset()
        self.stub = StubServer({
            ("GET", "/api/history/7/previews/1"): (200, b"sheet one"),
            ("GET", "/api/history/7/previews/2"): (200, b"sheet two"),
            ("GET", "/api/history/7/previews/3"): (404, "Not found"),
            ("GET", "/api/history/7/previews/4"): (200, sheet_jpeg()),
        })
        self.addCleanup(self.stub.close)
        self.folder = os.path.join(tempfile.mkdtemp(prefix="kodeck-sheets-"), "previews")
        self.sheets = sheets.Sheets(self.folder)
        self.sheets.start()
        self.addCleanup(self.sheets.stop)
        self.client = Client(self.stub.base, token="tok", user_agent=None)

    def wait_for(self, *sheets):
        deadline = time.monotonic() + 5
        while not all(self.sheets.ready(ENTRY, n) for n in sheets) and time.monotonic() < deadline:
            time.sleep(0.02)

    def test_a_sheet_is_read_once_for_its_frames(self):
        self.sheets.want(self.client, ENTRY, [4])
        self.wait_for(4)
        read, original = [], sheets.Image.open
        self.addCleanup(setattr, sheets.Image, "open", original)
        sheets.Image.open = lambda path: read.append(path) or original(path)
        paths = [self.sheets.frame_path(ENTRY, frame) for frame in (300, 301, 345)]
        self.assertTrue(all(paths))
        self.assertEqual(len(read), 1)

    def test_one_that_ends_leaves_the_next_ones_sheets(self):
        after = sheets.Sheets(self.folder)  # the next player opens before the last one has ended
        after.start()
        self.addCleanup(after.stop)
        self.sheets.stop()
        after.want(self.client, ENTRY, [1])
        deadline = time.monotonic() + 3
        while not after.ready(ENTRY, 1) and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(after.ready(ENTRY, 1))

    def test_fetches_the_sheets_in_order_to_local_files(self):
        self.sheets.want(self.client, ENTRY, [2, 1])
        self.wait_for(1, 2)
        with open(self.sheets.path(ENTRY, 2), "rb") as f:
            self.assertEqual(f.read(), b"sheet two")
        paths = [r[1] for r in self.stub.requests]
        self.assertEqual(paths, ["/api/history/7/previews/2?v=99", "/api/history/7/previews/1?v=99"])
        self.assertEqual(self.stub.requests[0][2]["Authorization"], "Bearer tok")

    def test_a_sheet_it_has_is_not_fetched_again(self):
        self.sheets.want(self.client, ENTRY, [1])
        self.wait_for(1)
        self.sheets.want(self.client, ENTRY, [1, 2])
        self.wait_for(2)
        self.assertEqual(len(self.stub.requests), 2)

    def test_a_missing_sheet_is_left_out(self):
        self.sheets.want(self.client, ENTRY, [3, 1])
        self.wait_for(1)
        self.assertFalse(self.sheets.ready(ENTRY, 3))

    def test_only_the_sheets_used_last_are_kept(self):
        # a window may stay open for weeks, on a device that sleeps rather than goes off
        self.addCleanup(setattr, sheets, "KEEP_SHEETS", sheets.KEEP_SHEETS)
        sheets.KEEP_SHEETS = 2
        self.sheets.want(self.client, ENTRY, [4, 1])
        self.wait_for(4, 1)
        self.assertTrue(self.sheets.frame_path(ENTRY, 305))  # one of the fourth sheet's frames
        self.sheets.want(self.client, ENTRY, [2])
        self.wait_for(2)
        self.assertEqual([self.sheets.ready(ENTRY, n) for n in (1, 2, 4)], [False, True, True])

    def test_stop_removes_the_files(self):
        self.sheets.want(self.client, ENTRY, [1])
        self.wait_for(1)
        self.sheets.stop()
        self.assertFalse(os.path.exists(self.sheets.folder))

    def test_one_just_being_written_doesnt_bring_the_folder_back(self):
        write, writing = sheets.files.write, threading.Event()

        def slowly(path, data):
            writing.set()
            time.sleep(0.2)
            write(path, data)
        with mock.patch.object(sheets.files, "write", slowly):
            self.sheets.want(self.client, ENTRY, [1])
            self.assertTrue(writing.wait(5))
            self.sheets.stop()
            self.sheets.join(5)
        self.assertFalse(os.path.exists(self.sheets.folder))
        self.assertIsNone(self.sheets.frame_path(ENTRY, 5))

    def test_cuts_a_frame_out_of_its_sheet(self):
        from PIL import Image
        self.assertIsNone(self.sheets.frame_path(ENTRY, 345))  # its sheet isn't here yet
        self.sheets.want(self.client, ENTRY, [4])
        self.wait_for(4)
        path = self.sheets.frame_path(ENTRY, 345)  # sheet 4, row 4, column 5
        with Image.open(path) as frame:
            self.assertEqual(frame.size, (160, 90))
            pixel = frame.getpixel((80, 45))
        for got, wanted in zip(pixel, cell_color(45)):
            self.assertLess(abs(got - wanted), 12)
        self.assertEqual(self.sheets.frame_path(ENTRY, 345), path)  # cut once

    def test_a_sheet_that_isnt_a_picture_gives_no_frame(self):
        self.sheets.want(self.client, ENTRY, [1])
        self.wait_for(1)
        self.assertIsNone(self.sheets.frame_path(ENTRY, 5))

    def test_nor_does_one_too_large_to_be_a_sheet(self):
        from PIL import Image
        self.sheets.want(self.client, ENTRY, [4])
        self.wait_for(4)
        with mock.patch.object(Image, "MAX_IMAGE_PIXELS", 1000):
            self.assertIsNone(self.sheets.frame_path(ENTRY, 345))
        self.assertIsNone(self.sheets.frame_path(ENTRY, 346))  # it isn't tried again for each of its frames


if __name__ == "__main__":
    unittest.main()
