"""A running recording's playlist as inputstream.adaptive plays it well, served by the service on 127.0.0.1.

Tapedeck's `/history/{id}/live.m3u8` is an EVENT playlist with LL-HLS parts and a discontinuity between the parts of a
recording. inputstream.adaptive starts such a playlist at its last part's beginning rather than where it is now, and
a seek across a discontinuity brings Kodi down. So the proxy serves it in two forms:

- `/live/{id}.m3u8`: without the EVENT type, the LL-HLS lines and the discontinuities, a plain live playlist that
  starts where the recording is now and grows; a seek within its last part works, one before it lands at that part's
  beginning, as the parts' timestamps don't follow on.
- `/snapshot/{id}.m3u8`: what there is now, with its discontinuities and an end: a video of fixed length that seeks
  anywhere, for going back to an earlier part.

Segments come straight from Tapedeck (their addresses are made absolute), with the token inputstream.adaptive sends.
The playlists are for this Kodi only: their address has a secret no other program on the machine knows, and a request
must name 127.0.0.1 as its host, so a web page can't reach them through a name that resolves there.
Nothing here imports Kodi."""

import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urljoin

LL_HLS = ("#EXT-X-SERVER-CONTROL", "#EXT-X-PART-INF", "#EXT-X-PART:", "#EXT-X-PRELOAD-HINT", "#EXT-X-RENDITION-REPORT",
          "#EXT-X-SKIP")
URI = re.compile(r'URI="([^"]*)"')


def rewrite(text, base, snapshot):
    """`(playlist, last_part)`: Tapedeck's playlist in one of the two forms, its addresses made whole from `base`
    (ending in `/`), and where its last part begins in the video, in seconds."""
    out, position, last_part, ended = [], 0.0, 0.0, False
    for line in text.splitlines():
        if line.startswith("#EXT-X-PLAYLIST-TYPE") or line.startswith(LL_HLS):
            continue
        if line.startswith("#EXT-X-DISCONTINUITY") and not line.startswith("#EXT-X-DISCONTINUITY-SEQUENCE"):
            last_part = position
            if not snapshot:
                continue
        if line.startswith("#EXT-X-ENDLIST"):
            ended = True
        if line.startswith("#EXTINF:"):
            try:
                position += float(line[8:].split(",")[0])
            except ValueError:
                pass
        if line.startswith("#"):
            line = URI.sub(lambda found: 'URI="%s"' % urljoin(base, found.group(1)), line)  # an fMP4's first bytes
        elif line:
            line = urljoin(base, line)
        out.append(line)
    if snapshot and not ended:
        out.append("#EXT-X-ENDLIST")
    return "\n".join(out) + "\n", last_part


def playlist_length(playlist):
    """The seconds a playlist's segments last."""
    total = 0.0
    for line in playlist.splitlines():
        if line.startswith("#EXTINF:"):
            try:
                total += float(line[8:].split(",")[0])
            except ValueError:
                pass
    return total


class Proxy:
    """Serves the two forms on 127.0.0.1 at a free port, below a secret path; `fetch(history_id)` returns Tapedeck's
    playlist text and `base(history_id)` its segments' base address. Keeps where each recording's last part begins
    and how long its playlist is, for the player."""

    def __init__(self, fetch, base, clock=time.monotonic):
        self.fetch, self.base, self.clock = fetch, base, clock
        self.secret = secrets.token_urlsafe(16)
        self.last_part = {}
        self.length = {}  # how long each recording's playlist is, in seconds of the video
        self.grown_at = {}  # when it last grew (clock)
        self.ended = set()  # recordings whose playlist has its end: nothing more will come
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            def asked(self):
                """`(form, history_id)` of a request that may be answered, else None."""
                if (self.headers.get("Host") or "").lower() not in proxy.hosts:
                    return None
                try:
                    secret, form, name = self.path.split("?")[0].strip("/").split("/")
                    history_id = int(name.split(".")[0])
                except ValueError:
                    return None
                # as bytes: a text with other characters than ASCII can't be compared
                right = secrets.compare_digest(secret.encode("utf-8", "replace"), proxy.secret.encode())
                if not right or form not in ("live", "snapshot"):
                    return None
                return form, history_id

            def do_HEAD(self):
                # Kodi asks when it saves what it knows of a played item: no need to ask Tapedeck for that
                self.send_response(200 if self.asked() else 404)
                self.send_header("Content-Type", "application/vnd.apple.mpegurl")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self):
                asked = self.asked()
                if asked is None:
                    self.answer(404, b"Not found", "text/plain")
                    return
                form, history_id = asked
                try:
                    text = proxy.fetch(history_id)
                except Exception as e:  # Tapedeck's answer, whatever went wrong: the player retries
                    self.answer(502, str(e).encode("utf-8", "replace"), "text/plain")
                    return
                playlist, last_part = rewrite(text, proxy.base(history_id), form == "snapshot")
                proxy.last_part[history_id] = last_part
                proxy.note_length(history_id, playlist_length(playlist))
                if "#EXT-X-ENDLIST" in text:
                    proxy.ended.add(history_id)
                self.answer(200, playlist.encode("utf-8"), "application/vnd.apple.mpegurl")

            def answer(self, status, data, kind):
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.hosts = ("127.0.0.1:%d" % self.port, "localhost:%d" % self.port)
        self.address = "http://127.0.0.1:%d/%s" % (self.port, self.secret)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def note_length(self, history_id, length):
        if length > self.length.get(history_id, -1.0):
            self.length[history_id] = length
            self.grown_at[history_id] = self.clock()

    def stalled(self, history_id, after):
        """Whether the recording's playlist hasn't grown for `after` seconds while it may still grow: its stream is
        away, and Tapedeck waits a while for it to come back."""
        grown_at = self.grown_at.get(history_id)
        return grown_at is not None and history_id not in self.ended and self.clock() - grown_at >= after

    def url(self, history_id, snapshot=False):
        return "%s/%s/%d.m3u8" % (self.address, "snapshot" if snapshot else "live", history_id)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
