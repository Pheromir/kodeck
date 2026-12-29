import time
import unittest
from unittest.mock import Mock, patch

from . import kodi_stubs

kodi_stubs.install()

from kodeck import items, previews  # noqa: E402

TILE = {"clip": 401, "entry": {"id": 7}, "x": 0, "y": 0}


class Sheets:
    """A sheet is always here, a frame a picture of its own."""

    def __init__(self, folder):
        pass

    def start(self):
        pass

    def stop(self):
        pass

    def cancel(self):
        pass

    def want(self, client, entry, sheets):
        pass

    def ready(self, entry, sheet):
        return True

    def frame_path(self, entry, frame):
        return "/frame-%d.jpg" % frame


class Window:
    client = None

    def __init__(self):
        self.tile = TILE
        self.shown = []
        self.properties = {}

    def left_behind(self):
        return False

    def focused_tile(self):
        return self.tile

    def setProperty(self, key, value):
        self.properties[key] = value

    def show_frame(self, tile, path):
        self.shown.append(path)


def wait_for(condition, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.02)
    return False


class PreviewTest(unittest.TestCase):
    def setUp(self):
        self.kodi = kodi_stubs.reset()
        for name, value in (("PREVIEW_DELAY", 0.05), ("FRAME_SECS", 0.05), ("Sheets", Sheets)):
            self.addCleanup(setattr, previews, name, getattr(previews, name))
            setattr(previews, name, value)
        for name, value in (("preview_frames", lambda entry, now: [0, 1]), ("sheet_order", lambda frames: [0]),
                            ("frame_cell", lambda frame: (0, 0, frame))):
            self.addCleanup(setattr, items, name, getattr(items, name))
            setattr(items, name, value)
        self.window = Window()
        self.preview = previews.Preview(self.window)
        self.addCleanup(self.end)

    def end(self):
        self.preview.stopped.set()
        if self.preview.ident:
            self.preview.join(3)  # what it logs yet would be the next test's

    def test_only_a_settled_tile_fetches_and_a_missing_sheet_does_not_block_it(self):
        sheets = Mock()
        sheets.ready.return_value = False
        items.preview_frames = lambda entry, now: [0, 100, 200]
        items.frame_cell = lambda frame: (frame // 100 + 1, 0, 0)
        items.sheet_order = lambda frames: [items.frame_cell(f)[0] for f in frames]
        state = (None, [], 0, 0.0)
        with patch.object(previews.time, "monotonic", return_value=100) as clock:
            for x in range(10):
                tile = dict(TILE, x=x)
                state = self.preview.step(sheets, tile, *state)
            sheets.want.assert_not_called()
            clock.return_value += previews.PREVIEW_DELAY
            state = self.preview.step(sheets, tile, *state)
            sheets.want.assert_called_once_with(None, tile["entry"], [1, 2])
            clock.return_value += previews.SHEET_WAIT
            state = self.preview.step(sheets, tile, *state)
            sheets.ready.return_value = True
            state = self.preview.step(sheets, tile, *state)
            sheets.frame_path.assert_called_once_with(tile["entry"], 100)
            self.preview.step(sheets, None, *state)
            sheets.cancel.assert_called_once()

    def test_after_playback_with_no_tile_focused_it_goes_on(self):
        self.preview.start()
        self.assertTrue(wait_for(lambda: len(self.window.shown) >= 2))
        # a recording plays, and once it ends no tile has focus
        self.kodi.conditions["Player.HasVideo"] = True
        time.sleep(0.3)
        self.window.tile = None
        self.kodi.conditions["Player.HasVideo"] = False
        time.sleep(1.3)  # the player's wait, and some looks at no tile
        self.assertTrue(self.preview.is_alive())
        self.assertFalse([line for line in self.kodi.log if "Preview:" in line[1]])
        # a tile again: its preview
        shown = len(self.window.shown)
        self.window.tile = dict(TILE, x=300)
        self.assertTrue(wait_for(lambda: len(self.window.shown) > shown))

    def test_a_tile_that_fails_doesnt_end_the_previews(self):
        def broken(entry, now):
            raise KeyError("started_at")
        items.preview_frames = broken
        self.preview.start()
        self.assertTrue(wait_for(lambda: any("Preview:" in line[1] for line in self.kodi.log)))
        self.assertTrue(self.preview.is_alive())


if __name__ == "__main__":
    unittest.main()
