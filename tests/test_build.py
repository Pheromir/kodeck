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
        folder = tempfile.TemporaryDirectory(prefix="kodeck-dist-")
        self.addCleanup(folder.cleanup)
        return Path(folder.name)

    def test_each_addon_zips_into_its_own_folder(self):
        plugin_id, version = build.addon_info(ROOT / "plugin.video.kodeck")
        with zipfile.ZipFile(self.dist / self.zips[plugin_id]) as archive:
            names = archive.namelist()
        self.assertTrue(all(n.startswith(plugin_id + "/") for n in names))
        for needed in ("addon.xml", "default.py", "service.py", "icon.png", "resources/settings.xml",
                       "resources/lib/segno/LICENSE", "resources/skins/default/1080i/script-kodeck-link.xml",
                       "resources/language/resource.language.de_de/strings.po"):
            self.assertIn("%s/%s" % (plugin_id, needed), names)
        self.assertFalse([n for n in names if "__pycache__" in n or n.endswith((".pyc", ".pyi"))])
        self.assertEqual(self.zips[plugin_id], "%s/%s-%s.zip" % (plugin_id, plugin_id, version))

    def test_the_index_lists_both_and_matches_its_checksum(self):
        index = (self.dist / "addons.xml").read_bytes()
        ids = [a.get("id") for a in ET.fromstring(index).findall("addon")]
        self.assertEqual(ids, ["plugin.video.kodeck", "repository.kodeck"])
        self.assertEqual((self.dist / "addons.xml.md5").read_text(), hashlib.md5(index).hexdigest())

    def test_each_zip_has_its_hash_beside_it(self):
        # the repository asks Kodi to check what it downloads (<hashes>sha256</hashes>)
        repository = ET.parse(ROOT / "repository.kodeck" / "addon.xml").getroot()
        self.assertEqual(repository.find(".//hashes").text, "sha256")
        for path in self.zips.values():
            archive = self.dist / path
            text = (archive.parent / (archive.name + ".sha256")).read_text()
            self.assertEqual(text.split(" ")[0], hashlib.sha256(archive.read_bytes()).hexdigest())

    def test_each_page_lists_its_whole_folder_as_kodi_reads_it(self):
        # Kodi keeps links whose text is their address, and after listing a folder takes a file it didn't see for
        # one that doesn't exist: a repository browsed in the file manager first must still find its checksum
        for folder in [self.dist] + [p for p in self.dist.rglob("*") if p.is_dir()]:
            page = (folder / "index.html").read_text(encoding="utf-8")
            listed = [h for h, t in re.findall(r'<a href="([^"]*)"[^>]*>\s*(.*?)\s*</a>', page) if h == t]
            present = [p.name + ("/" if p.is_dir() else "") for p in folder.iterdir()
                       if p.name not in ("index.html", ".nojekyll")]
            self.assertEqual(sorted(listed), sorted(present), folder)
        root = (self.dist / "index.html").read_text(encoding="utf-8")
        for name in ["addons.xml", "addons.xml.md5"] + [Path(p).name for p in self.zips.values()]:
            self.assertIn('<a href="%s">%s</a>' % (name, name), root)
        for path in self.zips.values():
            self.assertEqual((self.dist / Path(path).name).read_bytes(), (self.dist / path).read_bytes())

    def test_the_same_files_make_the_same_zip(self):
        again = self.temp_dir() / "dist"
        build.build(again)
        for path in self.zips.values():
            self.assertEqual((self.dist / path).read_bytes(), (again / path).read_bytes())

    def test_every_string_the_code_uses_is_translated(self):
        plugin = ROOT / "plugin.video.kodeck"
        used = set()
        for path in list(plugin.rglob("*.py")) + list(plugin.rglob("*.xml")):
            if "segno" not in path.parts:
                used |= set(int(n) for n in re.findall(r"\b(30[0-5]\d\d)\b", path.read_text(encoding="utf-8")))
        for language in ("resource.language.en_gb", "resource.language.de_de"):
            po = (plugin / "resources" / "language" / language / "strings.po").read_text(encoding="utf-8")
            missing = sorted(n for n in used if '"#%d"' % n not in po)
            self.assertEqual(missing, [], language)
        de = (plugin / "resources" / "language" / "resource.language.de_de" / "strings.po").read_text(encoding="utf-8")
        self.assertNotIn('msgstr ""\n\nmsgctxt', de.split("Language: de_DE")[1])


if __name__ == "__main__":
    unittest.main()
