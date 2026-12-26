import threading
import unittest
from pathlib import Path
from xml.etree import ElementTree

from . import kodi_stubs

kodi_stubs.install()

from kodeck import gui, kodi, pickers, po, settings_page  # noqa: E402
from kodeck import layout as L  # noqa: E402

RESOURCES = Path(__file__).resolve().parent.parent / "plugin.video.kodeck" / "resources"
TEXTS = {30123: "General", 30124: "Language", 30126: "Kodi's language", 30127: "English", 30128: "Deutsch",
         30129: "On", 30130: "Off", 30117: "Show the chat while playing"}


def t(string_id):
    return TEXTS.get(string_id, "#%d" % string_id)


class Room(unittest.TestCase):
    """Kodi cuts off what doesn't fit its place."""

    WIDE = 15  # a character of these texts, on average, in font13 (Kodi's own font, 30 high)

    @staticmethod
    def room(xml, control_id):
        """How wide the text on a list's rows may be."""
        tree = ElementTree.parse(RESOURCES / "skins" / "default" / "1080i" / xml)
        shown = next(control for control in tree.iter("control") if control.get("id") == str(control_id))
        return next(int(control.findtext("width")) for control in shown.find("itemlayout").iter("control")
                    if control.findtext("font") == "font13")

    def test_every_setting_and_choice_fits_in_both_languages(self):
        row, choice = self.room("script-kodeck-main.xml", L.SETTINGS), self.room("script-kodeck-choice.xml", L.CHOICE_LIST)
        for name in ("resource.language.en_gb", "resource.language.de_de"):
            texts = po.read(RESOURCES / "language" / name / "strings.po")
            for entry in settings_page.entries():
                with self.subTest(name, entry=entry["id"]):
                    self.assertLessEqual(len(texts[entry["label"]]) * self.WIDE, row, texts[entry["label"]])
                    for value, label in entry.get("options", ()):
                        text = settings_page.option_text(label, value, texts.get)
                        self.assertLessEqual(len(text) * self.WIDE, choice, text)


class Rows(unittest.TestCase):
    def test_every_setting_once_under_its_group(self):
        rows = settings_page.rows({}, t)
        self.assertEqual(rows[0]["id"], "language")  # the first setting, with no heading over it
        self.assertEqual(rows[1], {"kind": "heading", "id": "", "label": "#30100", "value": "", "help": "",
                                   "on": False, "off": False})
        ids = [r["id"] for r in rows if r["kind"] != "heading"]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("server_url", ids)
        self.assertNotIn("token", ids)

    def test_values_read_as_the_page_shows_them(self):
        rows = {r["id"]: r for r in settings_page.rows(
            {"language": "de", "page_size": "75", "verify_tls": "true", "server_url": "https://nas", "own_player": "false",
             "osd_chat": "true"}, t)}
        self.assertEqual(rows["language"]["value"], "Deutsch")
        self.assertEqual(rows["page_size"]["value"], "75")
        self.assertEqual((rows["verify_tls"]["value"], rows["verify_tls"]["on"]), ("On", True))
        self.assertEqual(rows["server_url"]["value"], "https://nas")
        self.assertTrue(rows["osd_chat"]["off"])  # Kodeck's player is off: the chat has no effect

    def test_every_setting_of_kodis_dialog_is_on_the_page(self):
        import re
        xml = (RESOURCES / "settings.xml").read_text(encoding="utf-8")
        listed = {e["id"] for e in settings_page.entries()}
        self.assertEqual(set(re.findall(r'<setting id="([^"]+)"', xml)) - listed, {"token", "token_server", "keys_on_screen"})

    def test_animated_emotes_need_emotes_and_kodecks_player(self):
        def off(**values):
            return {r["id"]: r for r in settings_page.rows(values, t)}["chat_emotes_animated"]["off"]
        self.assertFalse(off(own_player="true", chat_emotes="all"))
        self.assertFalse(off(own_player="true", chat_emotes="platform"))
        self.assertTrue(off(own_player="true", chat_emotes="off"))
        self.assertTrue(off(own_player="false", chat_emotes="all"))

    def test_a_switch_is_a_picture_by_its_state(self):
        rows = {r["id"]: r for r in settings_page.rows({"own_player": "true", "osd_chat": "true"}, t)}
        self.assertEqual(settings_page.switch_picture(rows["osd_chat"]), "kodeck-switch-on.png")
        self.assertEqual(settings_page.switch_picture(rows["verify_tls"]), "kodeck-switch-off.png")
        self.assertEqual(settings_page.switch_picture(rows["language"]), "")

    def test_the_focus_passes_headings(self):
        rows = settings_page.rows({}, t)
        self.assertEqual(settings_page.step_past_headings(rows, 0, -1), 0)  # up from the first setting: stays
        server = next(i for i, r in enumerate(rows) if r["kind"] == "heading" and i > 0)
        self.assertEqual(settings_page.step_past_headings(rows, server, 1), server + 1)
        self.assertEqual(settings_page.step_past_headings(rows, server, -1), server - 1)


class Page(unittest.TestCase):
    def setUp(self):
        self.kodi = kodi_stubs.reset()
        self.kodi.settings.update(language="en", own_player="true", osd_chat="false", page_size="50",
                                  server_url="https://old.example")
        self.window = gui.Window("script-kodeck-main.xml", "", "default", "1080i")
        self.window.client = kodi.client()
        self.window.loading = threading.RLock()
        self.window.entries, self.window.live_pictures, self.window.selected = {}, {}, {}
        self.window.page = "settings"
        self.window.load_settings()
        self.list = self.window.getControl(L.SETTINGS)
        # Kodeck's own dropdown and keyboard, answered as Kodi's dialogs are in kodi_stubs
        self.asked = []
        self.chosen = []
        self.patched = (pickers.ask, pickers.choose)
        pickers.ask = lambda heading, text="": self.asked.append(text) or (
            self.kodi.inputs.pop(0) if self.kodi.inputs else None)
        pickers.choose = lambda labels, current, anchor: self.chosen.append((labels, current, anchor)) or (
            self.kodi.choices.pop(0) if self.kodi.choices else -1)

    def tearDown(self):
        pickers.ask, pickers.choose = self.patched

    def row(self, setting_id):
        return next(i for i, r in enumerate(self.window.entries[L.SETTINGS]) if r["id"] == setting_id)

    def test_a_switch_flips_in_place_and_the_focus_stays(self):
        self.window.setFocusId(L.SETTINGS)
        self.list.selectItem(self.row("osd_chat"))
        before = self.list.getListItem(self.row("osd_chat"))
        self.window.change_setting(self.row("osd_chat"))
        self.assertEqual(self.kodi.settings["osd_chat"], "true")
        item = self.list.getListItem(self.row("osd_chat"))
        self.assertIs(item, before)
        self.assertEqual((item.getProperty("switch"), item.label2), ("kodeck-switch-on.png", "On"))
        self.assertEqual((self.window.position(L.SETTINGS), self.window.getFocusId()), (self.row("osd_chat"), L.SETTINGS))
        self.assertEqual(self.window.getProperty("kodeck.redraw"), "")  # hidden for a frame only

    def test_a_setting_that_has_no_effect_does_not_change(self):
        self.kodi.settings["own_player"] = "false"
        self.window.show_settings()
        self.window.change_setting(self.row("theater"))
        self.assertNotEqual(self.kodi.settings.get("theater"), "true")
        theater = self.list.getListItem(self.row("theater"))
        self.assertEqual(theater.getProperty("switch"), "kodeck-switch-off-dim.png")
        self.assertTrue(theater.label.startswith("[COLOR "))

    def test_a_choice_asks_with_the_current_one_chosen(self):
        self.kodi.choices.append(3)
        self.window.change_setting(self.row("page_size"))
        labels, preselect, anchor = self.chosen[-1]
        self.assertEqual((labels[preselect], labels[3]), ("50", "100"))
        self.assertEqual(anchor, (L.CONTENT_X + 1080 - 28 - L.CHOICE_WIDTH, L.GRID_TOP + 6, 80))
        self.assertEqual(self.kodi.settings["page_size"], "100")
        self.assertEqual(self.list.getListItem(self.row("page_size")).label2, "100")

    def test_the_address_is_cleaned_and_kept(self):
        self.kodi.inputs.append("nas.example:8080/link")
        self.window.change_setting(self.row("server_url"))
        self.assertEqual(self.kodi.settings["server_url"], "http://nas.example:8080")
        self.assertEqual(self.window.client.base, "http://nas.example:8080")
        self.assertEqual(self.asked, ["https://old.example"])
        self.kodi.inputs.append("")
        self.window.change_setting(self.row("server_url"))
        self.assertEqual(self.kodi.settings["server_url"], "http://nas.example:8080")

    def test_another_server_doesnt_get_the_token(self):
        self.kodi.settings["token"] = "tok"
        self.window.live_pictures[7] = "/old.jpg"  # the old server's recording 7
        self.kodi.inputs.append("nas.example:8080")
        self.window.change_setting(self.row("server_url"))
        self.assertIsNone(self.window.client.token)
        self.assertEqual(self.window.live_pictures, {})

    def test_a_new_language_shows_at_once(self):
        shown = []
        self.window.show_language = lambda: shown.append(kodi.language())
        self.kodi.choices.append(2)
        self.window.change_setting(self.row("language"))
        self.assertEqual((self.kodi.settings["language"], shown), ("de", ["de"]))

    def test_unlink_forgets_the_token(self):
        self.kodi.settings["token"] = "tok"
        self.window.change_setting(self.row("unlink"))
        self.assertEqual(self.kodi.settings["token"], "")


if __name__ == "__main__":
    unittest.main()
