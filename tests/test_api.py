import json
import unittest

from kodeck import api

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
        self.client = api.Client(self.stub.base + "/", token="tok en", user_agent="Kodeck/test")

    def test_sends_the_token_and_the_query(self):
        self.assertEqual(self.client.get("/history", limit=50, before=None, q=""), [{"id": 3}])
        method, path, headers, _ = self.stub.requests[-1]
        self.assertEqual((method, path), ("GET", "/api/history?limit=50"))
        self.assertEqual(headers["Authorization"], "Bearer tok en")
        self.assertEqual(headers["User-Agent"], "Kodeck/test")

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

    def test_an_answer_that_isnt_json(self):
        # a proxy's login page, say
        self.stub.routes[("GET", "/api/history")] = (200, "<html>Sign in</html>")
        with self.assertRaises(api.ApiError) as e:
            self.client.get("/history")
        self.assertIn("no JSON", e.exception.message)

    def test_reads_gzip(self):
        import gzip
        self.stub.routes[("GET", "/api/history")] = (200, gzip.compress(b'[{"id": 4}]'))
        self.stub.headers[("GET", "/api/history")] = {"Content-Encoding": "gzip"}
        self.assertEqual(self.client.get("/history"), [{"id": 4}])
        self.assertEqual(self.stub.requests[-1][2]["Accept-Encoding"], "gzip")

    def test_the_token_stays_with_its_host(self):
        other = StubServer({("GET", "/elsewhere"): (200, {"ok": True})})
        self.addCleanup(other.close)
        self.stub.routes[("GET", "/api/history")] = (302, b"")
        self.stub.headers[("GET", "/api/history")] = {"Location": other.base + "/elsewhere"}
        self.stub.routes[("GET", "/api/continue")] = (302, b"")
        self.stub.headers[("GET", "/api/continue")] = {"Location": self.stub.base + "/api/channels2"}
        self.stub.routes[("GET", "/api/channels2")] = (200, [])
        self.assertEqual(self.client.get("/history"), {"ok": True})
        self.assertNotIn("Authorization", other.requests[-1][2])  # redirected to another host: without the token
        self.assertEqual(self.client.get("/continue"), [])
        self.assertEqual(self.stub.requests[-1][2]["Authorization"], "Bearer tok en")  # the same host: with it

    def test_no_server_is_unreachable(self):
        self.stub.close()
        with self.assertRaises(api.Unreachable):
            self.client.get("/history")


class KodiUrls(unittest.TestCase):
    def test_headers_follow_a_pipe(self):
        client = api.Client("http://nas:8080", token="abc", user_agent="Kodeck/0.1.0")
        self.assertEqual(
            client.kodi_url("/history/7/media"),
            "http://nas:8080/api/history/7/media|Authorization=Bearer%20abc&User-Agent=Kodeck%2F0.1.0",
        )
        self.assertEqual(client.header_string(), "Authorization=Bearer%20abc")

    def test_without_a_token_or_check(self):
        client = api.Client("https://nas", verify=False, user_agent=None)
        self.assertEqual(client.kodi_url("/history/7/media"), "https://nas/api/history/7/media|verifypeer=false")
        self.assertEqual(client.header_string(), "")


if __name__ == "__main__":
    unittest.main()
