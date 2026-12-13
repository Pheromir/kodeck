import json
import unittest

from kodideck import api

from .stub_server import StubServer


class NormalizeBase(unittest.TestCase):
    def test_adds_a_scheme_and_drops_the_slash(self):
        self.assertEqual(api.normalize_base(" nas:8080/ "), "http://nas:8080")

    def test_keeps_a_path_prefix_but_not_a_page(self):
        self.assertEqual(api.normalize_base("HTTPS://example.org/tapedeck/link"), "https://example.org/tapedeck")
        self.assertEqual(api.normalize_base("http://nas:8080/api/"), "http://nas:8080")

    def test_empty_stays_empty(self):
        self.assertEqual(api.normalize_base("  "), "")


class ClientAgainstServer(unittest.TestCase):
    def setUp(self):
        self.stub = StubServer({
            ("GET", "/api/history"): (200, [{"id": 3}]),
            ("PUT", "/api/history/3/progress"): (204, b""),
            ("GET", "/api/channels"): (401, "Log in first"),
            ("GET", "/api/logs"): (403, "Forbidden"),
            ("POST", "/api/auth/device/token"): (400, {"error": "authorization_pending"}),
            ("GET", "/api/history/3/subtitles.vtt"): (200, b"WEBVTT\n"),
        })
        self.addCleanup(self.stub.close)
        self.client = api.Client(self.stub.base + "/", token="tok en", user_agent="Kodideck/test")

    def test_sends_the_token_and_the_query(self):
        self.assertEqual(self.client.get("/history", limit=50, before=None, q=""), [{"id": 3}])
        method, path, headers, _ = self.stub.requests[-1]
        self.assertEqual((method, path), ("GET", "/api/history?limit=50"))
        self.assertEqual(headers["Authorization"], "Bearer tok en")
        self.assertEqual(headers["User-Agent"], "Kodideck/test")

    def test_sends_json_and_takes_an_empty_answer(self):
        self.assertIsNone(self.client.put("/history/3/progress", {"position": 12.5}))
        _, _, headers, body = self.stub.requests[-1]
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(json.loads(body), {"position": 12.5})

    def test_reads_raw_bytes(self):
        self.assertEqual(self.client.request("GET", "/history/3/subtitles.vtt", raw=True), b"WEBVTT\n")

    def test_tells_401_and_403_apart(self):
        with self.assertRaises(api.Unauthorized) as e:
            self.client.get("/channels")
        self.assertEqual(e.exception.message, "Log in first")
        with self.assertRaises(api.Forbidden):
            self.client.get("/logs")

    def test_keeps_a_json_error_body(self):
        with self.assertRaises(api.ApiError) as e:
            self.client.post("/auth/device/token", {"device_code": "x"})
        self.assertEqual((e.exception.status, e.exception.body), (400, {"error": "authorization_pending"}))

    def test_no_server_is_unreachable(self):
        self.stub.close()
        with self.assertRaises(api.Unreachable):
            self.client.get("/history")


class KodiUrls(unittest.TestCase):
    def test_headers_follow_a_pipe(self):
        client = api.Client("http://nas:8080", token="abc", user_agent="Kodideck/0.1.0")
        self.assertEqual(
            client.kodi_url("/history/7/media"),
            "http://nas:8080/api/history/7/media|Authorization=Bearer%20abc&User-Agent=Kodideck%2F0.1.0",
        )
        self.assertEqual(client.header_string(), "Authorization=Bearer%20abc")

    def test_without_a_token_or_check(self):
        client = api.Client("https://nas", verify=False, user_agent=None)
        self.assertEqual(client.kodi_url("/history/7/media"), "https://nas/api/history/7/media|verifypeer=false")
        self.assertEqual(client.header_string(), "")


if __name__ == "__main__":
    unittest.main()
