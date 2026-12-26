import re
import unittest
from pathlib import Path

from . import kodi_stubs

kodi_stubs.install()

from kodeck import kodi, po  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SKINS = ROOT / "plugin.video.kodeck" / "resources" / "skins" / "default" / "1080i"


class Po(unittest.TestCase):
    def test_a_translation_or_else_the_english_source(self):
        text = ('msgctxt "#30010"\nmsgid "Now"\nmsgstr "Jetzt"\n\n'
                'msgctxt "#30011"\nmsgid "Continue watching"\nmsgstr ""\n\n'
                'msgctxt "#30012"\nmsgid "Say \\"hi\\""\nmsgstr ""\n')
        self.assertEqual(po.parse(text), {30010: "Jetzt", 30011: "Continue watching", 30012: 'Say "hi"'})

    def test_both_languages_have_every_string(self):
        folder = ROOT / "plugin.video.kodeck" / "resources" / "language"
        english = po.read(folder / "resource.language.en_gb" / "strings.po")
        german = po.read(folder / "resource.language.de_de" / "strings.po")
        self.assertEqual(sorted(english), sorted(german))
        self.assertEqual((english[30021], german[30021]), ("Now", "Jetzt"))

    def test_whose_emotes_the_platforms_own_are_is_told(self):
        """The setting says who gets to see this device's address."""
        for name in ("resource.language.en_gb", "resource.language.de_de"):
            texts = po.read(ROOT / "plugin.video.kodeck" / "resources" / "language" / name / "strings.po")
            for string_id in (30136, 30138):
                for platform in ("Twitch", "YouTube", "Kick"):
                    self.assertIn(platform, texts[string_id])

    def test_a_translation_is_of_the_text_there_is(self):
        """Kodi compares the sources in its own settings dialog, and shows the English one where they differ; and a
        placeholder too few or too many is an error as the text is filled in."""
        english, german = ({int(i): (source, text) for i, source, text in po.ENTRY.findall(
            (ROOT / "plugin.video.kodeck" / "resources" / "language" / name / "strings.po").read_text(encoding="utf-8"))}
            for name in ("resource.language.en_gb", "resource.language.de_de"))
        for string_id, (source, text) in german.items():
            self.assertEqual(source, english[string_id][0], string_id)
            self.assertTrue(text, string_id)
            self.assertEqual(re.findall(r"%[a-z]", text), re.findall(r"%[a-z]", source), string_id)


class Language(unittest.TestCase):
    def setUp(self):
        self.kodi = kodi_stubs.reset()

    def text(self, setting, kodi_language="en"):
        self.kodi.settings["language"] = setting
        self.kodi.kodi_language = kodi_language
        kodi.texts(force=True)
        return kodi.t(30021)

    def test_the_setting_wins_over_kodis_language(self):
        self.assertEqual(self.text("de", kodi_language="en"), "Jetzt")
        self.assertEqual(self.text("en", kodi_language="de"), "Now")

    def test_left_to_kodi_it_follows_kodi_and_falls_back_to_english(self):
        self.assertEqual(self.text("system", kodi_language="de"), "Jetzt")
        self.assertEqual(self.text("system", kodi_language="fr"), "Now")
        self.assertEqual(self.text("", kodi_language="de"), "Jetzt")

    def test_the_windows_get_the_texts_on_the_home_window(self):
        self.text("de")
        self.assertEqual(self.kodi.window["kodeck.t30400"], "LIVE")
        self.assertEqual(self.kodi.window["kodeck.t30034"], "Kapitel")

    def test_no_window_asks_kodi_for_a_text(self):
        for xml in SKINS.glob("*.xml"):
            self.assertNotIn("$ADDON[", xml.read_text(encoding="utf-8"), xml.name)
        used = set()
        for xml in SKINS.glob("*.xml"):
            used |= {int(n) for n in re.findall(r"Window\(Home\)\.Property\(kodeck\.t(\d+)\)", xml.read_text(encoding="utf-8"))}
        self.text("de")
        self.assertEqual(sorted(n for n in used if "kodeck.t%d" % n not in self.kodi.window), [])


if __name__ == "__main__":
    unittest.main()
