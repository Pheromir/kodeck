import os
import struct
import unittest
from unittest import mock

from . import kodi_stubs

kodi_stubs.install()

from kodeck import emotes  # noqa: E402
from kodeck.emotes import Emote  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\0\0\0\rIHDR" + struct.pack(">II", 56, 28) + b"\x08\x06\0\0\0"
GIF = b"GIF89a" + struct.pack("<HH", 64, 32) + b"\0" * 10

SEVEN = {"emote_set": {"emotes": [
    {"name": "baseg", "data": {"animated": False, "host": {"url": "//cdn.7tv.app/emote/A", "files": [
        {"name": "2x.png", "width": 64, "height": 64}, {"name": "2x.webp", "width": 64, "height": 64}]}}},
    {"name": "SteerR", "data": {"animated": True, "host": {"url": "//cdn.7tv.app/emote/B", "files": [
        {"name": "2x.gif", "width": 128, "height": 64}, {"name": "2x.webp", "width": 128, "height": 64}]}}},
]}}
BTTV = {"channelEmotes": [{"id": "c1", "code": "Woweee", "animated": True}],
        "sharedEmotes": [{"id": "s1", "code": "Clap", "animated": False}]}
FFZ = {"sets": {"3": {"emoticons": [{"name": "LilZ", "width": 28, "height": 28, "urls": {"1": "//cdn.ffz/1", "2": "https://cdn.ffz/2"}}]}}}

BADGES = {"moderator/1": {"url": "https://static-cdn.jtvnw.net/badges/v1/m/2", "title": "Moderator"},
          "subscriber/12": {"url": "https://static-cdn.jtvnw.net/badges/v1/s/2", "title": "1-Year Subscriber"}}


class Lists(unittest.TestCase):
    def test_the_lists_of_a_channel(self):
        urls = [url for url, _ in emotes.sources("twitch", "981")]
        self.assertEqual(urls[-1], "https://7tv.io/v3/users/twitch/981")  # the channel's 7TV last: it wins a name
        self.assertIn("https://api.betterttv.net/3/cached/users/twitch/981", urls)
        kick = [url for url, _ in emotes.sources("kick", "55")]
        # each where it is at home, as in Tapedeck: a word of Kick's chat is none of BetterTTV's emotes
        self.assertEqual(kick, ["https://7tv.io/v3/emote-sets/global", "https://7tv.io/v3/users/kick/55"])
        self.assertEqual([url for url, _ in emotes.sources("youtube", None)],
                         ["https://api.betterttv.net/3/cached/emotes/global", "https://7tv.io/v3/emote-sets/global"])
        self.assertEqual((emotes.sources(None, "981"), emotes.sources("other", "981")), ([], []))

    def test_an_id_stays_an_id_in_an_address(self):
        self.assertIn("https://7tv.io/v3/users/twitch/7%2F..%3Fa%23", [url for url, _ in emotes.sources("twitch", "7/..?a#")])
        self.assertEqual(emotes.twitch("../x?", False).url, "https://static-cdn.jtvnw.net/emoticons/v2/..%2Fx%3F/static/dark/2.0")
        self.assertEqual(emotes.bttv([{"code": "x", "id": "a/b"}], False)["x"].url, "https://cdn.betterttv.net/emote/a%2Fb/2x.png")

    def test_7tv_gif_when_animated_else_still(self):
        found = emotes.seventv(SEVEN, True)
        self.assertEqual(found["baseg"], Emote("https://cdn.7tv.app/emote/A/2x.png"))
        self.assertEqual((found["SteerR"].url, found["SteerR"].width), ("https://cdn.7tv.app/emote/B/2x.gif", 128))
        # still: a WebP, whose first frame Kodi shows
        self.assertEqual(emotes.seventv(SEVEN, False)["SteerR"].url, "https://cdn.7tv.app/emote/B/2x.webp")
        self.assertEqual(emotes.seventv(SEVEN["emote_set"], True).keys(), found.keys())  # the global set as it is

    def test_bttv_and_ffz(self):
        found = emotes.bttv(BTTV, True)
        self.assertEqual(found["Woweee"].url, "https://cdn.betterttv.net/emote/c1/2x")
        self.assertEqual(found["Clap"].url, "https://cdn.betterttv.net/emote/s1/2x.png")
        self.assertEqual(emotes.bttv(BTTV, False)["Woweee"].url, "https://cdn.betterttv.net/emote/c1/2x.png")
        self.assertEqual(list(emotes.bttv([{"id": "g", "code": ":tf:"}], True)), [":tf:"])
        self.assertEqual(emotes.ffz(FFZ, True)["LilZ"], Emote("https://cdn.ffz/2"))


class Pieces(unittest.TestCase):
    def test_twitchs_by_place_others_by_name(self):
        message = {"text": "Kappa hi baseg yo Kappa", "emotes": "25:0-4,18-22"}
        found = emotes.pieces(message, {"baseg": Emote("x")}, True)
        self.assertEqual([(t, e.url if e else None) for t, e in found], [
            ("Kappa", emotes.TWITCH % ("25", "default")), (" ", None), ("hi", None), (" ", None), ("baseg", "x"),
            (" ", None), ("yo", None), (" ", None), ("Kappa", emotes.TWITCH % ("25", "default"))])
        self.assertEqual(emotes.pieces(message, {}, False)[0][1].url, emotes.TWITCH % ("25", "static"))

    def test_places_count_code_points(self):
        found = emotes.pieces({"text": "🔥 Kappa", "emotes": "25:2-6"}, {}, True)
        self.assertEqual([t for t, e in found if e], ["Kappa"])

    def test_a_bad_tag_is_left_alone(self):
        found = emotes.pieces({"text": "hi", "emotes": "25:0-9/:x"}, {}, True)
        self.assertEqual(found, [("hi", None)])

    def test_youtubes_emoji(self):
        message = {"text": "nice:yt::wave:", "emoji": {":yt:": "https://yt/a.png", ":wave:": "https://yt/b.png"}}
        found = emotes.pieces(message, {}, True)
        self.assertEqual([(t, e.url if e else None) for t, e in found],
                         [("nice", None), (":yt:", "https://yt/a.png"), (":wave:", "https://yt/b.png")])


class Pictures(unittest.TestCase):
    def test_sizes(self):
        self.assertEqual(emotes.picture_size(PNG), (56, 28))
        self.assertEqual(emotes.picture_size(GIF), (64, 32))
        vp8x = b"RIFF\0\0\0\0WEBPVP8X" + b"\0" * 8 + (111).to_bytes(3, "little") + (55).to_bytes(3, "little")
        self.assertEqual(emotes.picture_size(vp8x), (112, 56))
        jpeg = b"\xff\xd8" + b"\xff\xe0\x00\x04ab" + b"\xff\xc0\x00\x11\x08" + struct.pack(">HH", 30, 40) + b"\0" * 8
        self.assertEqual(emotes.picture_size(jpeg), (40, 30))
        filled = jpeg[:2] + b"\xff\xff" + jpeg[2:8] + b"\xff" + jpeg[8:]  # a marker may have any number of these before it
        self.assertEqual(emotes.picture_size(filled), (40, 30))
        self.assertIsNone(emotes.picture_size(b"\xff\xd8" + b"\xff" * 50))
        self.assertIsNone(emotes.picture_size(b"<html>"))


class Loading(unittest.TestCase):
    def setUp(self):
        self.state = kodi_stubs.reset()
        self.forget()
        self.asked = []
        self.now = 1000.0

    def forget(self):
        """As Kodi started anew: nothing in memory, what is on disk stays."""
        emotes.Emotes.LISTS.clear()
        emotes.Emotes.PICTURES.clear()

    def make(self, which=emotes.ALL, answers=None, pictures=None, entry=None, badges=None):
        answers = answers if answers is not None else {}

        def fetch_json(url):
            self.asked.append(url)
            if url not in answers:
                raise OSError("down")
            return answers[url]

        def fetch_bytes(url):
            self.asked.append(url)
            if url not in (pictures or {}):
                raise OSError("down")
            return pictures[url]

        def fetch_badges():
            self.asked.append("badges")
            if badges is None:
                raise OSError("down")
            return badges
        entry = entry or {"login": "teosgame", "user_id": "981"}
        return emotes.Emotes(entry, which, True, os.path.join(self.state.temp, "e"),
                             fetch_json, fetch_bytes, fetch_badges, clock=lambda: self.now)

    def test_lists_a_channel_has_and_the_ones_that_fail(self):
        found = self.make(answers={"https://7tv.io/v3/users/twitch/981": SEVEN,
                                   "https://api.betterttv.net/3/cached/users/twitch/981": BTTV})
        found.load_sets()
        self.assertEqual(set(found.named), {"baseg", "SteerR", "Woweee", "Clap"})
        self.assertEqual(found.lists, 1)
        # kept for the next player
        asked = len(self.asked)
        self.make().load_sets()
        self.assertEqual(len(self.asked), asked)

    def test_only_the_platforms_own_or_none(self):
        found = self.make(emotes.PLATFORM)
        found.load_sets()
        self.assertEqual(self.asked, [])  # no other service asked
        self.assertEqual(len([e for _, e in found.pieces({"text": "Kappa", "emotes": "25:0-4"}) if e]), 1)
        off = self.make(emotes.OFF)
        self.assertEqual(off.pieces({"text": "Kappa x", "emotes": "25:0-4"}), [("Kappa x", None)])

    def test_pictures_are_fetched_once_and_kept(self):
        url = emotes.TWITCH % ("25", "default")
        found = self.make(emotes.PLATFORM, pictures={url: PNG})
        messages = [{"text": "Kappa", "emotes": "25:0-4"}, {"text": "Kappa", "emotes": "25:0-4"},
                    {"text": "Bad", "emotes": "9:0-2"}]
        self.assertTrue(found.want(messages))
        found.load_pictures()
        path, width, height = found.picture(Emote(url))
        self.assertTrue(path.endswith(".png") and os.path.exists(path))
        self.assertEqual((width, height, found.generation), (56, 28, 2))  # one came, and one won't
        self.assertIsNone(found.picture(Emote(emotes.TWITCH % ("9", "default"))))  # failed: stays a word
        self.assertFalse(found.want(messages))  # nothing to fetch again
        self.assertEqual(self.asked.count(url), 1)

    def test_pictures_on_disk_are_not_fetched_again(self):
        url = emotes.TWITCH % ("25", "default")
        message = [{"text": "Kappa", "emotes": "25:0-4"}]
        first = self.make(emotes.PLATFORM, pictures={url: PNG})
        first.want(message)
        first.load_pictures()
        self.forget()
        again = self.make(emotes.PLATFORM, pictures={})  # the service is down now: it isn't asked
        again.want(message)
        again.load_pictures()
        self.assertEqual(again.picture(Emote(url))[1:], (56, 28))
        self.assertEqual(self.asked, [url])

    def test_lists_on_disk_until_they_are_old(self):
        readers = {emotes.seventv: SEVEN, emotes.bttv: BTTV, emotes.ffz: FFZ}
        answers = {url: readers[reader] for url, reader in emotes.sources("twitch", "981")}
        self.make(answers=answers).load_sets()
        asked = len(self.asked)
        self.forget()
        found = self.make(answers={})
        found.load_sets()
        self.assertEqual(len(self.asked), asked)  # from disk
        self.assertEqual(found.named["SteerR"].url, "https://cdn.7tv.app/emote/B/2x.gif")
        self.forget()
        self.now += emotes.SETS_FOR + 1
        self.make(answers=answers).load_sets()
        self.assertEqual(len(self.asked), 2 * asked)  # old: asked again

    def test_an_extensions_channel_has_nobodys_emotes(self):
        """It was taken for one of Twitch's: "Clap" and "EZ" became pictures in its chat, where Tapedeck has words."""
        found = self.make(answers={}, entry={"login": "dm:anna", "user_id": ""})
        found.load_sets()
        self.assertEqual((self.asked, found.named), ([], {}))
        message = {"text": "Clap :wave:", "emoji": {":wave:": "https://demo.example/wave.png"}}
        self.assertEqual([text for text, emote in found.pieces(message) if emote is None and text.strip()], ["Clap"])

    def test_twitchs_badges_have_the_pictures_tapedeck_knows(self):
        found = self.make(emotes.PLATFORM, badges=BADGES, pictures={BADGES["subscriber/12"]["url"]: PNG})
        message = {"text": "hi", "badges": "moderator/1,subscriber/12,new-one/1"}
        # until Tapedeck answered, each may have one: their room is kept, and nothing is fetched
        self.assertEqual([(name, emote.url) for name, emote in found.badges(message)],
                         [("moderator", ""), ("subscriber", ""), ("new-one", "")])
        self.assertFalse(found.want([message]))
        found.load_badges()
        self.assertEqual(found.lists, 1)  # the lines are made anew
        self.assertEqual(found.badges(message), [("moderator", Emote(BADGES["moderator/1"]["url"])),
                                                 ("subscriber", Emote(BADGES["subscriber/12"]["url"])), ("new-one", None)])
        self.assertTrue(found.want([message]))
        found.load_pictures()
        self.assertEqual(found.picture(Emote(BADGES["subscriber/12"]["url"]))[1:], (56, 28))
        # one that failed has none any more: Kodeck's own icon stands for it
        self.assertEqual(found.badges(message)[0], ("moderator", None))
        self.assertEqual(found.badges({"text": "hi", "badges": ""}), [])

    def test_a_youtube_members_badge_comes_with_the_message(self):
        found = self.make(emotes.PLATFORM, badges=BADGES, entry={"login": "yt:UC1", "user_id": ""})
        found.load_badges()
        own = {"url": "https://yt3.ggpht.com/a=s32-c-k", "title": "Member (1 year)"}
        self.assertEqual(found.badges({"src": "yt", "badges": "moderator/1,member/1", "badge": own}),
                         [("moderator", None), ("member", Emote(own["url"]))])
        # the other services say what a badge is, not how it looks; and Twitch's in the same chat keep theirs
        self.assertEqual(found.badges({"src": "kick", "badges": "moderator,sub_gifter"}), [("moderator", None), ("sub_gifter", None)])
        self.assertEqual(found.badges({"badges": "moderator/1"}), [("moderator", Emote(BADGES["moderator/1"]["url"]))])
        for strange in (None, "x", {}, {"url": None}, {"url": 7}, {"url": "file:///etc"}):
            self.assertEqual(found.badges({"src": "yt", "badges": "member/1", "badge": strange}), [("member", None)], strange)

    def test_without_pictures_badges_are_kodecks_own(self):
        found = self.make(emotes.OFF, badges=BADGES)
        found.load_badges()
        self.assertEqual((self.asked, found.badges({"badges": "moderator/1"})), ([], [("moderator", None)]))

    def test_a_channels_badges_are_asked_for_as_its_lists_are(self):
        self.make(badges=BADGES).load_badges()
        self.forget()
        again = self.make(badges={})
        again.load_badges()  # from disk
        self.assertEqual((self.asked, again.badges({"badges": "moderator/1"})[0][1].url), (["badges"], BADGES["moderator/1"]["url"]))
        self.now += emotes.SETS_FOR + 1
        again.load_badges()
        # none: the channel isn't on Twitch, or Twitch couldn't be asked just now, which the next player asks again
        self.assertEqual((self.asked, again.badges({"badges": "moderator/1"})), (["badges"] * 2, [("moderator", None)]))
        again.load_badges()
        self.assertEqual(len(self.asked), 2)
        self.now += emotes.FAILED_AGAIN + 1
        self.make(badges=BADGES).load_badges()
        self.assertEqual(len(self.asked), 3)
        other = self.make(entry={"login": "other", "user_id": "5"})
        other.load_badges()  # another channel's are its own; an older Tapedeck, or one that is down, has none
        self.assertEqual((len(self.asked), other.badges({"badges": "moderator/1"})), (4, [("moderator", None)]))

    def test_a_list_that_failed_is_asked_for_again_later(self):
        self.make().load_sets()
        asked = len(self.asked)
        self.make().load_sets()
        self.assertEqual(len(self.asked), asked)  # not right away
        self.now += emotes.FAILED_AGAIN + 1
        self.make().load_sets()
        self.assertEqual(len(self.asked), 2 * asked)

    def test_what_nobody_used_for_long_goes(self):
        folder = os.path.join(self.state.temp, "e")
        lists = os.path.join(folder, "lists")
        os.makedirs(lists)
        for place in (folder, lists):
            for name in ("old", "new"):
                with open(os.path.join(place, name), "wb") as f:
                    f.write(PNG)
            os.utime(os.path.join(place, "old"), (1, 1))
        emotes.forget_old(folder)
        self.assertEqual((sorted(os.listdir(folder)), os.listdir(lists)), (["lists", "new"], ["new"]))

    def test_memory_keeps_what_was_used_last(self):
        """Kodi runs for weeks on a device that sleeps rather than goes off: a thousand emotes a channel."""
        with mock.patch.object(emotes, "KEEP_LISTS", 4), mock.patch.object(emotes, "KEEP_PICTURES", 5):
            for number in range(20):
                found = self.make()
                found.user_id = str(number)
                found.load_sets()
            self.assertEqual(len(found.LISTS), 4)
            self.assertIn(("https://7tv.io/v3/users/twitch/19", True), found.LISTS)
            pictures = {emotes.TWITCH % (n, "default"): PNG for n in range(20)}
            shown = self.make(emotes.PLATFORM, pictures=pictures)
            for number in range(20):
                shown.want([{"text": "Kappa", "emotes": "%d:0-4" % number}])
                shown.load_pictures()
                shown.want([{"text": "Kappa", "emotes": "0:0-4"}])
                shown.kept_picture(emotes.TWITCH % (0, "default"))  # another player shows it again and again
            self.assertEqual(len(shown.PICTURES), 5)
            self.assertIn(emotes.TWITCH % (0, "default"), shown.PICTURES)
            self.assertEqual(len(shown.ready), 20)  # what this chat shows, it has


if __name__ == "__main__":
    unittest.main()
