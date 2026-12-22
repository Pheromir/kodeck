"""What the add-on must not call: the calls of a window's own controls that hold Python while they wait for Kodi (see
layout.spot). Kodi hangs for good when its own thread needs Python just then."""

import glob
import os
import re
import unittest

from . import kodi_stubs

SOURCES = glob.glob(os.path.join(kodi_stubs.PLUGIN, "resources", "lib", "kodeck", "*.py"))
HOLDING = ("setPosition", "setImage", "setVisible", "setWidth", "setHeight", "setEnabled", "getSelectedPosition",
           "getSelectedItem", "setColorDiffuse", "setAnimations", "setVisibleCondition", "setEnableCondition", "isVisible")
ALLOWED = [("detail.py", "setHeight")]  # once a page, and for some skins only


class Calls(unittest.TestCase):
    def test_no_call_waits_for_kodi_while_it_holds_python(self):
        found = []
        for path in SOURCES:
            with open(path, encoding="utf-8") as f:
                found += [(os.path.basename(path), name) for name in re.findall(r"\.(\w+)\(", f.read()) if name in HOLDING]
        self.assertGreater(len(SOURCES), 20)
        self.assertEqual(found, ALLOWED)


if __name__ == "__main__":
    unittest.main()
