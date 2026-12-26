"""Tapedeck's files, read on where an answer breaks off: Wi-Fi drops for a moment, or a proxy in front of Tapedeck ends
answers in their middle. Kodi, which sees the service's answer end, then gives the video up. So the rest is asked for
anew, for as long as it goes on. Nothing here imports Kodi."""

import http.client
import re
import threading
import time
from urllib.parse import urlsplit

from .api import TIMEOUT, ApiError, Unreachable

PATIENCE = 12  # seconds without a byte more before a file is given up; Kodi waits for 20
PAUSES = (0, 0.5, 1, 2, 4)  # seconds before each try in a row that brings nothing
SPAN = re.compile(r"bytes (\d+)-(\d+)/(\d+|\*)")


def described(answer):
    """`(length of the whole file, what tells this version of it from others)` by an answer with it or a part of it."""
    headers = answer.headers
    whole = headers.get("Content-Length") if answer.status == 200 else None
    total = (headers.get("Content-Range") or "").rpartition("/")[2] or whole or ""
    return int(total) if total.isdigit() else None, headers.get("ETag") or headers.get("Last-Modified") or ""


def span(answer):
    """Where in the file an answer begins, and where it is to end; None for an end it doesn't tell."""
    part = SPAN.match(answer.headers.get("Content-Range") or "")
    if part:
        return int(part.group(1)), int(part.group(2)) + 1
    length = answer.headers.get("Content-Length") or ""
    return 0, int(length) if length.isdigit() else None


def read_timeout(answer, timeout):
    """The socket of an HTTPResponse, also where urllib or our connection pool wraps it.
    A server closing after its response already detached the socket from the connection."""
    response = getattr(answer, "response", answer)
    raw = getattr(getattr(response, "fp", None), "raw", None)
    sock = getattr(raw, "_sock", None)
    if sock is not None:
        sock.settimeout(timeout)


class Source:
    """`open(address, range, deadline=...)` asks Tapedeck (see api.Client.open); `note(text)` is told of what broke
    off. After `stop` nothing is waited for any more."""

    def __init__(self, open, note=lambda text: None):
        self.ask, self.note = open, note
        self.stopped = threading.Event()

    def open(self, address, asked_range=None):
        return Reading(self, address, asked_range)

    def stop(self):
        self.stopped.set()


class Reading:
    """One file, or a part of it, read like an answer (`status`, `headers`, `read1`), which the reader closes."""

    def __init__(self, source, address, asked_range):
        self.source, self.address = source, address
        self.answer = source.ask(address, asked_range)
        self.status, self.headers = self.answer.status, self.answer.headers
        self.version = described(self.answer)
        self.at, self.end = span(self.answer)
        self.lost_at = 0.0  # when it broke off
        self.tries = 0  # how often it was asked for anew since, without a byte more
        self.breaks = 0

    def __enter__(self):
        return self

    def __exit__(self, *error):
        self.close()

    def close(self):
        answer, self.answer = self.answer, None
        if answer is not None:
            answer.close()

    def read1(self, size):
        """More of it; nothing at its end, or where no more is to be had."""
        while self.answer is not None:
            try:
                data = self.answer.read1(size)
            except (OSError, http.client.HTTPException):
                data = b""
            if data:
                self.at += len(data)
                if self.tries:
                    read_timeout(self.answer, TIMEOUT)  # only the first bytes had to meet the deadline
                self.tries = 0
                return data
            if self.end is None or self.at >= self.end:
                break
            self.close()
            if not self.tries:
                self.lost_at = time.monotonic()
            self.go_on()
        return b""

    def go_on(self):
        """Asks for the rest, until there is an answer to read on from or it is given up."""
        self.breaks += 1
        if self.breaks & self.breaks - 1 == 0:  # the first time, the second, the fourth …
            self.tell("broke off after %.1f of %.1f MB%s: asking for the rest"
                      % (self.at / 1e6, self.end / 1e6, " (%d times by now)" % self.breaks if self.breaks > 1 else ""))
        deadline = self.lost_at + PATIENCE
        while time.monotonic() < deadline:
            pause = PAUSES[min(self.tries, len(PAUSES) - 1)]
            self.tries += 1
            if self.source.stopped.wait(min(pause, deadline - time.monotonic())):
                return
            left = deadline - time.monotonic()
            if left <= 0:
                break
            try:
                answer = self.source.ask(self.address, "bytes=%d-%d" % (self.at, self.end - 1), deadline=deadline)
            except Unreachable:
                continue
            except ApiError as e:
                if e.status >= 500:
                    continue  # a proxy whose Tapedeck starts anew, say
                self.tell("is refused by now: %s" % e.message)
                return
            left = deadline - time.monotonic()
            if left <= 0 or self.source.stopped.is_set():
                answer.close()
                break
            if answer.status == 206 and span(answer) == (self.at, self.end) and described(answer) == self.version:
                read_timeout(answer, left)
                self.answer = answer
                return
            answer.close()
            self.tell("is another file by now")
            return
        self.tell("given up after %.1f MB: nothing more came for %d s" % (self.at / 1e6, PATIENCE))

    def tell(self, text):
        self.source.note("Tapedeck's %s %s" % (urlsplit(self.address).path.partition("/api")[2], text))
