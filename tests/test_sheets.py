import os
import tempfile
import time
import unittest

from . import kodi_stubs

kodi_stubs.install()

from kodeck import gui  # noqa: E402
from kodeck.api import Client  # noqa: E402

from .stub_server import StubServer  # noqa: E402

ENTRY = {"id": 7, "previews_at": 99}


class SheetsTest(unittest.TestCase):
    def setUp(self):
        kodi_stubs.reset()
        self.stub = StubServer({
            ("GET", "/api/history/7/previews/1"): (200, b"sheet one"),
            ("GET", "/api/history/7/previews/2"): (200, b"sheet two"),
            ("GET", "/api/history/7/previews/3"): (404, "Not found"),
        })
        self.addCleanup(self.stub.close)
        self.folder = os.path.join(tempfile.mkdtemp(prefix="kodeck-sheets-"), "previews")
        self.sheets = gui.Sheets(self.folder)
        self.sheets.start()
        self.addCleanup(self.sheets.stop)
        self.client = Client(self.stub.base, token="tok", user_agent=None)

    def wait_for(self, *sheets):
        deadline = time.monotonic() + 5
        while not all(self.sheets.ready(ENTRY, n) for n in sheets) and time.monotonic() < deadline:
            time.sleep(0.02)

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

    def test_stop_removes_the_files(self):
        self.sheets.want(self.client, ENTRY, [1])
        self.wait_for(1)
        self.sheets.stop()
        self.assertFalse(os.path.exists(self.folder))


if __name__ == "__main__":
    unittest.main()
