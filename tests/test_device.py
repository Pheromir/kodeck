import unittest

from kodideck import device
from kodideck.api import ApiError

CODE = {
    "device_code": "dc", "user_code": "KQ7F-M2XD", "verification_uri": "http://nas:8080/link",
    "verification_uri_complete": "http://nas:8080/link?code=KQ7F-M2XD", "expires_in": 600, "interval": 5,
}


class FakeClient:
    def __init__(self, answers):
        self.answers = list(answers)
        self.sent = []

    def post(self, path, body=None):
        self.sent.append((path, body))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def pending(state):
    return ApiError(400, state, {"error": state})


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class FlowTest(unittest.TestCase):
    def flow(self, *answers):
        self.clock = Clock()
        self.client = FakeClient([CODE] + list(answers))
        flow = device.Flow(self.client, "Kodi Wohnzimmer", clock=self.clock)
        flow.start()
        return flow

    def test_start_asks_for_a_code_with_the_name(self):
        flow = self.flow()
        self.assertEqual(self.client.sent, [("/auth/device", {"name": "Kodi Wohnzimmer"})])
        self.assertEqual((flow.user_code, flow.interval, flow.remaining()), ("KQ7F-M2XD", 5, 600))
        self.assertEqual(flow.verification_uri_complete, "http://nas:8080/link?code=KQ7F-M2XD")

    def test_polls_until_linked(self):
        flow = self.flow(pending("authorization_pending"), {"access_token": "t0k", "token_type": "Bearer"})
        self.assertEqual(flow.poll(), (device.PENDING, None))
        self.assertEqual(flow.poll(), (device.LINKED, "t0k"))
        self.assertEqual(self.client.sent[-1], ("/auth/device/token", {"device_code": "dc"}))

    def test_slow_down_waits_longer(self):
        flow = self.flow(pending("slow_down"))
        self.assertEqual(flow.poll(), (device.SLOW_DOWN, None))
        self.assertEqual(flow.interval, 10)

    def test_denied_and_expired_end_it(self):
        flow = self.flow(pending("access_denied"), pending("expired_token"))
        self.assertEqual(flow.poll()[0], device.DENIED)
        self.assertEqual(flow.poll()[0], device.EXPIRED)

    def test_a_code_past_its_time_is_not_asked_about(self):
        flow = self.flow()
        self.clock.now += 600
        self.assertEqual(flow.poll(), (device.EXPIRED, None))
        self.assertEqual(len(self.client.sent), 1)

    def test_other_errors_go_up(self):
        flow = self.flow(ApiError(500, "database is locked"))
        with self.assertRaises(ApiError):
            flow.poll()


class NeedsLink(unittest.TestCase):
    def test_only_a_protected_server_without_a_session(self):
        self.assertFalse(device.needs_link({"protected": False, "role": "admin"}))
        self.assertTrue(device.needs_link({"protected": True, "role": None}))
        self.assertFalse(device.needs_link({"protected": True, "role": "viewer"}))


class ClockText(unittest.TestCase):
    def test_minutes_and_seconds(self):
        self.assertEqual(device.clock_text(599), "9:59")
        self.assertEqual(device.clock_text(-3), "0:00")


if __name__ == "__main__":
    unittest.main()
