"""Connections to Tapedeck kept open between requests: a new one takes several times as long as the request itself, with
TLS most of all. Nothing here imports Kodi."""

import http.client
import select
import threading
import time
from urllib.parse import urlsplit

IDLE = 6  # connections kept while nobody uses them
IDLE_FOR = 50  # seconds: servers close theirs after a minute or so
CONNECT = 6  # seconds to reach the server: one that is off is told sooner than an answer may take


class Answer:
    """An answer to read from. Closed once it was read to its end, its connection serves the next request; closed
    before, it ends."""

    def __init__(self, connections, connection, response):
        self.connections, self.connection, self.response = connections, connection, response
        self.status, self.headers = response.status, response.headers
        self.read, self.read1 = response.read, response.read1

    def close(self):
        connection, self.connection = self.connection, None
        if connection is None:
            return
        # read in parts to its end, one doesn't note it by itself in every Python (3.8's doesn't)
        if (self.response.isclosed() or self.response.length == 0) and not self.response.will_close:
            self.response.close()
            self.connections.give(connection)
        else:
            connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *error):
        self.close()


def still_open(sock):
    """Whether an idle connection can be used: something to read on it is its end."""
    try:
        return sock is not None and not select.select([sock], [], [], 0)[0]
    except (OSError, ValueError):
        return False


class Connections:
    """Those to one server, for any number of threads; `context` is the TLS context where it speaks TLS."""

    def __init__(self, address, context=None):
        parts = urlsplit(address)
        self.host, self.port, self.context = parts.hostname, parts.port, context
        self.idle = []  # (since when, connection), the one used last at the end
        self.lock = threading.Lock()

    def take(self):
        """A kept connection that is still open; None when there is none."""
        while True:
            with self.lock:
                if not self.idle:
                    return None
                since, connection = self.idle.pop()
            if time.monotonic() - since < IDLE_FOR and still_open(connection.sock):
                return connection
            connection.close()

    def give(self, connection):
        with self.lock:
            self.idle.append((time.monotonic(), connection))
            old = self.idle.pop(0)[1] if len(self.idle) > IDLE else None
        if old is not None:
            old.close()

    def new(self, timeout):
        if self.context is not None:
            return http.client.HTTPSConnection(self.host, self.port, timeout=timeout, context=self.context)
        return http.client.HTTPConnection(self.host, self.port, timeout=timeout)

    def get(self, target, headers, timeout, deadline=None):
        """The Answer to a GET. A kept connection the server closed just then is no failure: a new one is asked."""
        connection = self.take()
        if connection is not None:
            try:
                connection.sock.settimeout(remaining(deadline, timeout))
                return self.ask(connection, target, headers)
            except (ConnectionError, http.client.BadStatusLine):
                connection.close()
            except TimeoutError:
                connection.close()
                raise
        connection = self.new(min(CONNECT, remaining(deadline, timeout)))
        try:
            connection.connect()
            connection.sock.settimeout(remaining(deadline, timeout))
        except BaseException:
            connection.close()
            raise
        return self.ask(connection, target, headers)

    def ask(self, connection, target, headers):
        try:
            connection.request("GET", target, headers=headers)
            return Answer(self, connection, connection.getresponse())
        except BaseException:
            connection.close()
            raise


def remaining(deadline, timeout):
    if deadline is None:
        return timeout
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TimeoutError("request timed out")
    return min(timeout, seconds)
