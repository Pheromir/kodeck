import glob
import os
import re
import sys
import threading
import time
import unittest

from . import kodi_stubs

kodi_stubs.install()

from kodeck import kodi  # noqa: E402

PLUGIN = kodi_stubs.PLUGIN


class Toasts(unittest.TestCase):
    """A note for a few seconds: Kodeck's own in its windows, Kodi's where none of them is there."""

    def setUp(self):
        self.kodi = kodi_stubs.reset()
        self.addCleanup(kodi.clear_toast)
        self.addCleanup(setattr, kodi, "own_toasts", False)
        self.addCleanup(setattr, kodi, "TOAST_FOR", kodi.TOAST_FOR)

    def shown(self):
        return self.kodi.window.get(kodi.TOAST, ""), self.kodi.window.get(kodi.TOAST + ".error", "")

    def test_kodis_without_a_window_of_kodecks(self):
        kodi.notify("Linked.")
        self.assertEqual((self.kodi.notifications, self.shown()), (["Linked."], ("", "")))

    def test_kodecks_own_in_its_windows(self):
        self.kodi.conditions[kodi.TOASTING] = True
        kodi.TOAST_FOR = 0.2
        kodi.notify("Tapedeck can't be reached", error=True)
        self.assertEqual((self.kodi.notifications, self.shown()), ([], ("Tapedeck can't be reached", "true")))
        time.sleep(0.4)
        self.assertEqual(self.shown()[0], "")

    def test_a_new_one_isnt_taken_away_with_the_one_before(self):
        self.kodi.conditions[kodi.TOASTING] = True
        kodi.TOAST_FOR = 0.3
        kodi.notify("one")
        time.sleep(0.2)
        kodi.notify("two")
        time.sleep(0.2)
        self.assertEqual(self.shown(), ("two", ""))

    def test_several_at_once_leave_one_timer(self):
        """The window's, the player's and the workers' threads tell something."""
        self.kodi.conditions[kodi.TOASTING] = True
        before, ready = threading.active_count(), threading.Barrier(12)
        interval = sys.getswitchinterval()
        self.addCleanup(sys.setswitchinterval, interval)
        sys.setswitchinterval(1e-6)

        def tell(number):
            ready.wait()
            for _ in range(20):
                kodi.notify("from %d" % number)
        threads = [threading.Thread(target=tell, args=(n,)) for n in range(12)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        until = time.monotonic() + 2
        while threading.active_count() > before + 1 and time.monotonic() < until:
            time.sleep(0.01)
        self.assertEqual(threading.active_count(), before + 1)

    def test_kodecks_own_while_its_window_is_about_to_open(self):
        kodi.own_toasts = True
        kodi.notify("Linked.")
        self.assertEqual((self.kodi.notifications, self.shown()[0]), ([], "Linked."))


class KodisInterface(unittest.TestCase):
    def test_kodis_dialogs_only_where_kodeck_has_no_window(self):
        found = {}
        for path in glob.glob(os.path.join(PLUGIN, "resources", "lib", "kodeck", "*.py")):
            with open(path, encoding="utf-8") as f:
                uses = re.findall(r"xbmcgui\.Dialog\w*\(\)\.(\w+)", f.read())
            if uses:
                found[os.path.basename(path)] = uses
        # a note without a window, and the search of Kodi's list view
        self.assertEqual(found, {"kodi.py": ["notification"], "router.py": ["input"]})


if __name__ == "__main__":
    unittest.main()
