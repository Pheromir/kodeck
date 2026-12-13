"""Linking a device with Tapedeck (RFC 8628's device authorization), without anything of Kodi."""

import time

from .api import ApiError

PENDING = "authorization_pending"
SLOW_DOWN = "slow_down"
DENIED = "access_denied"
EXPIRED = "expired_token"
LINKED = "linked"

SLOW_DOWN_STEP = 5


def needs_link(me):
    """Whether this client has to link before the API answers it: the server has an admin password and the
    token it sent (if any) is no session there."""
    return bool(me.get("protected")) and not me.get("role")


class Flow:
    def __init__(self, client, name, clock=time.monotonic):
        self.client = client
        self.name = name
        self.clock = clock

    def start(self):
        answer = self.client.post("/auth/device", {"name": self.name})
        self.device_code = answer["device_code"]
        self.user_code = answer["user_code"]
        self.verification_uri = answer["verification_uri"]
        self.verification_uri_complete = answer.get("verification_uri_complete") or answer["verification_uri"]
        self.interval = max(1, int(answer.get("interval") or 5))
        self.expires_at = self.clock() + int(answer.get("expires_in") or 600)

    def remaining(self):
        return max(0, int(self.expires_at - self.clock()))

    def poll(self):
        """One question to the server: `(LINKED, token)`, else `(state, None)` with one of the RFC's errors."""
        if self.remaining() == 0:
            return EXPIRED, None
        try:
            answer = self.client.post("/auth/device/token", {"device_code": self.device_code})
        except ApiError as e:
            state = e.body.get("error") if e.status == 400 and isinstance(e.body, dict) else None
            if state not in (PENDING, SLOW_DOWN, DENIED, EXPIRED):
                raise
            if state == SLOW_DOWN:
                self.interval += SLOW_DOWN_STEP
            return state, None
        return LINKED, answer["access_token"]


def clock_text(seconds):
    return "%d:%02d" % divmod(max(0, int(seconds)), 60)
