import hashlib
import importlib.util
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("build", ROOT / "tools" / "build.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


class Build(unittest.TestCase):
    def setUp(self):
        self.dist = self.temp_dir() / "dist"
        self.zips = build.build(self.dist)

    def temp_dir(self):
        folder = tempfile.TemporaryDirectory(prefix="kodideck-dist-")
        self.addCleanup(folder.cleanup)
        return Path(folder.name)

    def test_each_addon_zips_into_its_own_folder(self):
        plugin_id, version = build.addon_info(ROOT / "plugin.video.kodideck")
        with zipfile.ZipFile(self.dist / self.zips[plugin_id]) as archive:
            names = archive.namelist()
        self.assertTrue(all(n.startswith(plugin_id + "/") for n in names))
        for needed in ("addon.xml", "default.py", "service.py", "icon.png", "resources/settings.xml",
                       "resources/lib/segno/LICENSE", "resources/skins/default/1080i/script-kodideck-link.xml",
                       "resources/language/resource.language.de_de/strings.po"):
            self.assertIn("%s/%s" % (plugin_id, needed), names)
        self.assertFalse([n for n in names if "__pycache__" in n or n.endswith((".pyc", ".pyi"))])
        self.assertEqual(self.zips[plugin_id], "%s/%s-%s.zip" % (plugin_id, plugin_id, version))

    def test_the_index_lists_both_and_matches_its_checksum(self):
        index = (self.dist / "addons.xml").read_bytes()
        ids = [a.get("id") for a in ET.fromstring(index).findall("addon")]
        self.assertEqual(ids, ["plugin.video.kodideck", "repository.kodideck"])
        self.assertEqual((self.dist / "addons.xml.md5").read_text(), hashlib.md5(index).hexdigest())

    def test_the_same_files_make_the_same_zip(self):
        again = self.temp_dir() / "dist"
        build.build(again)
        for path in self.zips.values():
            self.assertEqual((self.dist / path).read_bytes(), (again / path).read_bytes())

    def test_every_string_the_code_uses_is_translated(self):
        plugin = ROOT / "plugin.video.kodideck"
        used = set()
        for path in list(plugin.rglob("*.py")) + list(plugin.rglob("*.xml")):
            if "segno" not in path.parts:
                used |= set(int(n) for n in re.findall(r"\b(30[0-4]\d\d)\b", path.read_text(encoding="utf-8")))
        for language in ("resource.language.en_gb", "resource.language.de_de"):
            po = (plugin / "resources" / "language" / language / "strings.po").read_text(encoding="utf-8")
            missing = sorted(n for n in used if '"#%d"' % n not in po)
            self.assertEqual(missing, [], language)
        de = (plugin / "resources" / "language" / "resource.language.de_de" / "strings.po").read_text(encoding="utf-8")
        self.assertNotIn('msgstr ""\n\nmsgctxt', de.split("Language: de_DE")[1])


if __name__ == "__main__":
    unittest.main()
