import json
import os
import time
import unittest

from . import kodi_stubs

kodi_stubs.install()

from kodeck import kodi, progress, router  # noqa: E402

from .stub_server import StubServer  # noqa: E402

NOW = 1_765_000_000


def entry(history_id, **fields):
    base = {
        "id": history_id, "login": "vexa", "display_name": "VexaPlays", "title": "Stream %d" % history_id,
        "status": "done", "started_at": NOW - 7200, "ended_at": NOW - 3600, "missing": 0, "position": None,
        "watched_at": None, "transcript": False, "resolution": "1080p60",
    }
    base.update(fields)
    return base


class RouterTest(unittest.TestCase):
    routes = {}

    def setUp(self):
        self.kodi = kodi_stubs.reset()
        kodi_stubs.answer_boxes(self)
        self.stub = StubServer(dict(self.routes))
        self.addCleanup(self.stub.close)
        self.kodi.settings.update(server_url=self.stub.base, token="tok")

    def run_route(self, route, query=""):
        router.run(["plugin://plugin.video.kodeck/" + route, "1", query])

    def sent(self, method, path):
        return [r for r in self.stub.requests if r[0] == method and r[1].split("?")[0] == path]


class Browsing(RouterTest):
    routes = {
        ("GET", "/api/history"): (200, [entry(9), entry(4, position=600)]),
        ("GET", "/api/recordings"): (200, [{
            "history_id": 11, "login": "vexa", "display_name": "VexaPlays", "title": "Live now", "started_at": NOW,
            "missing": 0, "game_name": "Elden Ring",
        }]),
        ("GET", "/api/channels"): (200, [
            {"login": "vexa", "display_name": "VexaPlays", "recordings": 3, "profile_image_url": "/api/channels/vexa/avatar?v=1"},
            {"login": "vexa", "display_name": "VexaPlays", "recordings": 3, "profile_image_url": "/api/channels/vexa/avatar?v=1"},
        ]),
        ("GET", "/api/history/4/thumbnail"): (200, b"\xff\xd8\xff picture"),
        ("GET", "/api/channels/vexa/avatar"): (200, b"\x89PNG picture"),
        ("GET", "/api/unscheduled"): (200, [{"login": "cb:moss", "display_name": "Moss", "recordings": 1, "profile_image_url": None}]),
    }

    def test_root_needs_no_server_once_linked(self):
        self.run_route("")
        self.assertEqual(len(self.kodi.directory), 6)
        self.assertIn("plugin://plugin.video.kodeck/history?starred=true", [d[0] for d in self.kodi.directory])
        self.assertEqual(self.stub.requests, [])

    def test_root_opens_kodecks_window_unless_the_list_view_is_chosen(self):
        opened = []
        original = router.gui.open_window
        router.gui.open_window = opened.append
        self.addCleanup(setattr, router.gui, "open_window", original)
        self.kodi.settings["classic_view"] = "false"
        self.run_route("")
        self.assertEqual((self.kodi.ended, self.kodi.directory), ([False], []))
        self.assertEqual(opened[0].token, "tok")

    def test_a_full_page_links_the_next(self):
        self.kodi.settings["page_size"] = "2"
        self.run_route("history", "?login=vexa")
        _, path, headers, _ = self.sent("GET", "/api/history")[-1]
        self.assertIn("status=done%2Crecording", path)
        self.assertIn("login=vexa", path)
        self.assertEqual(headers["Authorization"], "Bearer tok")
        urls = [d[0] for d in self.kodi.directory]
        self.assertEqual(urls[:2], ["plugin://plugin.video.kodeck/play?id=9", "plugin://plugin.video.kodeck/play?id=4"])
        self.assertEqual(urls[2], "plugin://plugin.video.kodeck/history?before=4&login=vexa")
        resumed = self.kodi.directory[1][1]
        self.assertEqual(resumed.tag.values["resumepoint"], (600.0, 3600.0))
        # a local file: Kodi keeps a picture's address, which would have the token
        self.assertTrue(os.path.exists(resumed.art["thumb"]))
        thumbnails = self.sent("GET", "/api/history/4/thumbnail")
        self.assertEqual([r[2]["Authorization"] for r in thumbnails], ["Bearer tok"])
        self.assertNotIn("thumb", self.kodi.directory[0][1].art)  # Tapedeck has none for 9

    def test_running_recordings_are_marked_live(self):
        self.run_route("recordings")
        item = self.kodi.directory[0][1]
        self.assertIn("LIVE", item.label)
        self.assertEqual(self.kodi.directory[0][0], "plugin://plugin.video.kodeck/play?id=11")

    def test_channels_once_each(self):
        self.run_route("channels")
        self.assertEqual([d[0] for d in self.kodi.directory], [
            "plugin://plugin.video.kodeck/history?login=cb%3Amoss", "plugin://plugin.video.kodeck/history?login=vexa"])
        self.assertTrue(os.path.exists(self.kodi.directory[1][1].art["thumb"]))
        self.assertEqual(self.kodi.directory[0][1].art["thumb"], "DefaultActor.png")

    def test_search_opens_its_results_as_a_folder(self):
        self.kodi.inputs.append(" boss ")
        self.run_route("search")
        self.assertEqual(self.kodi.builtins, ["Container.Update(plugin://plugin.video.kodeck/history?q=boss)"])


class Playing(RouterTest):
    routes = {
        ("GET", "/api/history/4/thumbnail"): (200, b"\xff\xd8\xff picture"),
        ("GET", "/api/history/4"): (200, entry(4, transcript=True)),
        ("GET", "/api/history/4/subtitles.vtt"): (200, b"WEBVTT\n\n00:00.000 --> 00:01.000\nhi\n"),
        ("GET", "/api/history/11"): (200, entry(11, status="recording", ended_at=None)),
    }

    def test_a_saved_recording_plays_its_file_with_the_token(self):
        self.run_route("play", "?id=4")
        succeeded, item = self.kodi.resolved[0]
        self.assertTrue(succeeded)
        self.assertEqual(item.path, self.stub.base + "/api/history/4/media|Authorization=Bearer%20tok&User-Agent=Kodeck%2F0.1.0")
        self.assertEqual(item.mime, "video/mp4")
        with open(item.subtitles[0], "rb") as f:
            self.assertTrue(f.read().startswith(b"WEBVTT"))
        self.assertEqual(json.loads(self.kodi.window["kodeck.playing"]), {"id": 4, "live": False})
        self.assertTrue(os.path.exists(item.art["thumb"]))

    def test_kodi_doesnt_get_the_token_from_what_it_plays(self):
        # its remote interface tells the address, the properties and the pictures of what plays
        self.kodi.window[kodi.PROXY] = "http://127.0.0.1:5/s3cret"
        self.kodi.conditions["System.AddonIsEnabled(inputstream.adaptive)"] = True
        for query in ("?id=4", "?id=11", "?id=11&snapshot=1"):
            self.run_route("play", query)
        self.kodi.conditions["System.AddonIsEnabled(inputstream.adaptive)"] = False
        self.kodi.answers.append(False)
        self.run_route("play", "?id=11")  # with Kodi's own reader
        found = [item for _, item in self.kodi.resolved]
        self.assertEqual([item.path for item in found], ["http://127.0.0.1:5/s3cret/" + path for path in (
            "media/4.mp4", "live/11.m3u8", "snapshot/11.m3u8", "stream/11.m3u8")])
        for item in found:
            self.assertNotIn("tok", json.dumps([item.path, item.properties, item.art, item.subtitles]))

    def test_the_pages_data_is_passed_on_to_the_player(self):
        kodi.hand_over(entry(4, title="From its page"))
        self.run_route("play", "?id=4")
        self.assertEqual(self.sent("GET", "/api/history/4"), [])
        self.assertEqual(kodi.handed_over(4)["title"], "From its page")
        self.assertIsNone(kodi.handed_over(4))  # once
        kodi.hand_over(entry(5))
        self.run_route("play", "?id=4")  # another's: asked for
        self.assertEqual(len(self.sent("GET", "/api/history/4")), 1)

    def test_old_subtitles_go(self):
        folder = kodi.temp_dir()
        old = os.path.join(folder, "3.vtt")
        os.makedirs(folder)
        with open(old, "w"):
            pass
        os.utime(old, (1, 1))
        self.run_route("play", "?id=4")
        self.assertEqual([n for n in os.listdir(folder) if n.endswith(".vtt")], ["4.vtt"])

    def test_a_running_one_goes_through_inputstream_adaptive(self):
        self.kodi.conditions["System.AddonIsEnabled(inputstream.adaptive)"] = True
        self.run_route("play", "?id=11")
        item = self.kodi.resolved[0][1]
        self.assertEqual(item.path, self.stub.base + "/api/history/11/live.m3u8")
        self.assertEqual(item.properties["inputstream"], "inputstream.adaptive")
        self.assertEqual(item.properties["inputstream.adaptive.stream_headers"], "Authorization=Bearer%20tok")

    def test_turns_it_on_when_it_is_off_and_the_viewer_agrees(self):
        # only it lets one pause a running recording and go back in it
        self.kodi.conditions["System.HasAddon(inputstream.adaptive)"] = True
        self.run_route("play", "?id=11")
        self.assertEqual(len(self.kodi.questions), 1)
        self.assertEqual(self.kodi.rpc[0]["method"], "Addons.SetAddonEnabled")
        self.assertEqual(self.kodi.rpc[0]["params"], {"addonid": "inputstream.adaptive", "enabled": True})
        self.assertEqual(self.kodi.resolved[0][1].properties["inputstream"], "inputstream.adaptive")

    def test_a_no_is_asked_once(self):
        self.kodi.conditions["System.HasAddon(inputstream.adaptive)"] = True
        self.kodi.answers.append(False)
        self.run_route("play", "?id=11")
        self.run_route("play", "?id=11")
        self.assertEqual(len(self.kodi.questions), 1)
        self.assertEqual(self.kodi.rpc, [])
        self.assertNotIn("inputstream", self.kodi.resolved[1][1].properties)

    def test_offers_to_install_it_when_it_is_missing(self):
        self.run_route("play", "?id=11")
        self.run_route("play", "?id=11")
        # declined (the stand-in installs nothing): Kodi's own reader plays it live, and the offer comes once
        self.assertEqual(self.kodi.builtins.count("InstallAddon(inputstream.adaptive)"), 1)
        self.assertNotIn("inputstream", self.kodi.resolved[0][1].properties)

    def test_a_start_that_names_no_recording(self):
        self.run_route("play", "?id=abc")
        self.assertEqual(self.kodi.resolved[0][0], False)

    def test_an_address_kodeck_doesnt_know(self):
        self.run_route("nowhere")
        self.assertEqual(self.kodi.ended, [False])

    def test_without_it_the_headers_follow_the_pipe(self):
        self.run_route("play", "?id=11")
        item = self.kodi.resolved[0][1]
        self.assertTrue(item.path.startswith(self.stub.base + "/api/history/11/live.m3u8|Authorization=Bearer%20tok"))
        self.assertNotIn("inputstream", item.properties)


class Linking(RouterTest):
    routes = {
        ("GET", "/api/auth/me"): (200, {"protected": True, "role": None}),
        ("GET", "/api/history"): (401, "Log in first"),
        ("POST", "/api/auth/device"): (200, {
            "device_code": "dc", "user_code": "KQ7F-M2XD", "verification_uri": "http://nas/link",
            "verification_uri_complete": "http://nas/link?code=KQ7F-M2XD", "expires_in": 600, "interval": 1,
        }),
    }

    def setUp(self):
        super().setUp()
        self.polls = 0

        def token(handler):
            self.polls += 1
            return (200, {"access_token": "new", "token_type": "Bearer"}) if self.polls > 1 else (400, {"error": "authorization_pending"})

        self.stub.routes[("POST", "/api/auth/device/token")] = token

    def test_first_open_links_and_keeps_the_token(self):
        self.kodi.settings["token"] = ""
        self.run_route("")
        dialog = self.kodi.dialog
        self.assertEqual(dialog.getControl(10).label, "KQ7F-M2XD")
        self.assertTrue(dialog.getProperty("kodeck.qr").endswith("qr-KQ7F-M2XD.png"))
        self.assertEqual(self.kodi.settings["token"], "new")
        self.assertEqual(json.loads(self.sent("POST", "/api/auth/device")[0][3]), {"name": "Kodi LibreELEC"})
        self.assertEqual(len(self.kodi.directory), 6)

    def test_a_signed_out_device_forgets_its_token_and_links_again(self):
        self.run_route("history")
        self.assertEqual(self.kodi.ended, [False])
        self.assertEqual(self.kodi.questions, ["This device was signed out in Tapedeck. Link it again."])
        self.assertEqual(self.kodi.settings["token"], "new")
        self.assertEqual(self.kodi.builtins, ["Container.Refresh"])

    def test_a_signed_out_device_may_stay_so(self):
        self.kodi.answers.append(False)
        self.run_route("history")
        self.assertEqual((self.kodi.settings["token"], self.kodi.dialog, self.kodi.builtins), ("", None, []))

    def test_a_server_out_of_reach_can_be_given_another_address(self):
        # Kodeck's window can't open without it, nor its settings: the box leads to the address
        opened = []
        original = router.gui.open_window
        router.gui.open_window = opened.append
        self.addCleanup(setattr, router.gui, "open_window", original)
        self.kodi.settings.update(classic_view="false", token="", server_url="http://127.0.0.1:9")
        self.kodi.inputs.append(self.stub.base)
        self.run_route("")
        self.assertIn("can't be reached", self.kodi.questions[0])
        self.assertEqual(self.kodi.asked, ["http://127.0.0.1:9"])
        self.assertEqual((opened[0].base, opened[0].token), (self.stub.base, "new"))
        self.assertEqual((self.kodi.ended, self.kodi.notifications), ([False], []))
        self.kodi.settings.update(token="", server_url="http://127.0.0.1:9")
        self.kodi.answers.append(False)  # not now: nothing opens
        self.run_route("")
        self.assertEqual(len(opened), 1)

    def test_an_open_server_needs_no_link(self):
        self.kodi.settings["token"] = ""
        self.stub.routes[("GET", "/api/auth/me")] = (200, {"protected": False, "role": "admin"})
        self.run_route("")
        self.assertIsNone(self.kodi.dialog)
        self.assertEqual(len(self.kodi.directory), 6)

    def test_the_token_stays_with_the_server_that_gave_it(self):
        self.assertEqual(kodi.client().token, "tok")  # kept by an older Kodeck: it is this address'
        other = StubServer({("GET", "/api/auth/me"): (200, {"protected": True, "role": None})})
        self.addCleanup(other.close)
        self.kodi.settings["server_url"] = other.base
        self.assertIsNone(kodi.client().token)
        self.assertFalse(router.device.needs_link({"protected": False}))
        # back at the first server's address, its token is good again
        self.kodi.settings["server_url"] = self.stub.base + "/"
        self.assertEqual(kodi.client().token, "tok")

    def test_linking_notes_which_server_gave_the_token(self):
        self.kodi.settings["token"] = ""
        self.run_route("")
        self.assertEqual(self.kodi.settings["token_server"], self.stub.base)

    def test_another_servers_no_doesnt_forget_the_token(self):
        kodi.client()
        other = StubServer({("GET", "/api/auth/me"): (200, {"protected": True, "role": None}),
                            ("GET", "/api/history"): (401, "Log in first")})
        self.addCleanup(other.close)
        self.kodi.settings["server_url"] = other.base
        self.run_route("history")
        self.assertEqual(self.kodi.settings["token"], "tok")
        self.assertFalse(any("Authorization" in r[2] for r in other.requests))

    def test_unlink_forgets_the_token(self):
        self.run_route("unlink")
        self.assertEqual(self.kodi.settings["token"], "")


class Progress(RouterTest):
    routes = {("PUT", "/api/history/4/progress"): (204, b"")}

    def tracker(self, live=False, playing="/api/history/4/media|Authorization=x"):
        self.kodi.window["kodeck.playing"] = json.dumps({"id": 4, "live": live})
        tracker = progress.Tracker()
        tracker.playing_file = self.stub.base + playing
        tracker.onAVStarted()
        return tracker

    def sent_all(self, tracker):
        """Kodi's callbacks don't wait for Tapedeck's answer."""
        tracker.sender.wait(5)

    def test_reports_where_playback_stopped(self):
        tracker = self.tracker()
        tracker.time = 123.456
        tracker.sample()
        tracker.onPlayBackStopped()
        self.sent_all(tracker)
        self.assertEqual([json.loads(r[3]) for r in self.sent("PUT", "/api/history/4/progress")], [{"position": 123.5}])
        self.assertNotIn("kodeck.playing", self.kodi.window)

    def test_a_playback_error_sends_only_a_known_position_and_only_once(self):
        tracker = self.tracker()
        tracker.onPlayBackError()
        self.sent_all(tracker)
        self.assertFalse(self.sent("PUT", "/api/history/4/progress"))
        tracker = self.tracker()
        tracker.time = 123.4
        tracker.sample()
        tracker.onPlayBackError()
        tracker.onPlayBackStopped()
        self.sent_all(tracker)
        self.assertEqual([json.loads(r[3]) for r in self.sent("PUT", "/api/history/4/progress")], [{"position": 123.4}])

    def test_a_stop_before_the_first_look_keeps_the_place(self):
        # where playback is isn't known yet: 0 would overwrite where the viewer was
        tracker = self.tracker()
        tracker.onPlayBackStopped()
        self.sent_all(tracker)
        tracker = self.tracker()
        tracker.time = 0.0  # Kodi's answer until it has gone to where playback resumes
        tracker.sample()
        tracker.onPlayBackStopped()
        self.sent_all(tracker)
        self.assertEqual(self.sent("PUT", "/api/history/4/progress"), [])

    def test_knows_it_through_the_service_too(self):
        tracker = self.tracker(playing="/s3cret/media/4.mp4")
        self.assertEqual(tracker.history_id, 4)

    def test_reports_every_half_minute_while_playing(self):
        tracker = self.tracker()
        tracker.reported_at -= progress.REPORT_EVERY
        tracker.time = 40.0
        tracker.sample()
        self.sent_all(tracker)
        self.assertEqual(len(self.sent("PUT", "/api/history/4/progress")), 1)
        tracker.onPlayBackStopped()
        self.sent_all(tracker)
        self.assertEqual(len(self.sent("PUT", "/api/history/4/progress")), 1)

    def test_a_start_that_fails_is_told_to_the_player(self):
        # which may be waiting for it (see live.Live.restart)
        self.stub.routes[("GET", "/api/history/4")] = (500, "The database is locked")
        self.run_route("play", "?id=4")
        self.assertEqual((self.kodi.resolved[-1][0], self.kodi.window[kodi.PLAY_FAILED]), (False, "1"))

    def test_a_slow_network_holds_nothing_up_and_the_last_place_counts(self):
        # Kodi's messages come to this thread: another recording's player would open only after the answer
        def slow(handler):
            time.sleep(0.5 if len(self.sent("PUT", "/api/history/4/progress")) == 1 else 0)
            kept.append(json.loads(self.stub.requests[-1][3])["position"])
            return 204, b""
        kept = []
        self.stub.routes[("PUT", "/api/history/4/progress")] = slow
        tracker = self.tracker()
        tracker.reported_at -= progress.REPORT_EVERY
        tracker.time = 40.0
        began = time.monotonic()
        tracker.sample()
        tracker.position = 47.0
        tracker.onPlayBackStopped()
        self.assertLess(time.monotonic() - began, 0.3)
        self.sent_all(tracker)
        self.assertEqual([json.loads(r[3])["position"] for r in self.sent("PUT", "/api/history/4/progress")], [40.0, 47.0])

    def test_ignores_live_and_other_files(self):
        for tracker in (self.tracker(live=True), self.tracker(playing="/somewhere/else.mp4")):
            tracker.time = 50.0
            tracker.sample()
            tracker.onPlayBackStopped()
            self.sent_all(tracker)
        self.sent_all(tracker)
        self.assertEqual(self.sent("PUT", "/api/history/4/progress"), [])

    def test_can_be_turned_off(self):
        self.kodi.settings["report_progress"] = "false"
        tracker = self.tracker()
        tracker.time = 10.0
        tracker.sample()
        tracker.onPlayBackEnded()
        self.sent_all(tracker)
        self.assertEqual(self.sent("PUT", "/api/history/4/progress"), [])


if __name__ == "__main__":
    unittest.main()
