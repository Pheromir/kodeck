"""What Kodi plays, served by the service on 127.0.0.1: Kodi keeps the address of what it plays and tells it to whoever
uses its remote interface, so none of Tapedeck's addresses, which need the device's token, gets to Kodi. The service
asks Tapedeck with the token and passes on what it gets:

- `/media/{id}.mp4`: a saved recording, any part of it (Range), as Kodi seeks.
- `/ahead/{id}.mp4`: has the beginning of one fetched before it plays (see heads.py).
- `/live/{id}.m3u8`, `/snapshot/{id}.m3u8`, `/stream/{id}.m3u8`: a running recording's playlist, in three forms.
- `/segment/{id}/…`: the segments the playlists name.

Tapedeck's `/history/{id}/live.m3u8` is an EVENT playlist with LL-HLS parts and a discontinuity between the parts of a
recording. inputstream.adaptive starts such a playlist at its last part's beginning rather than where it is now, and
a seek across a discontinuity brings Kodi down. So there are:

- live: without the EVENT type, the LL-HLS lines and the discontinuities, a plain live playlist that starts where the
  recording is now and grows; a seek within its last part works, one before it lands at that part's beginning, as the
  parts' timestamps don't follow on.
- snapshot: what there is now, with its discontinuities and an end: a video of fixed length that seeks anywhere, for
  going back to an earlier part.
- stream: as Tapedeck has it, for Kodi's own HLS reader where inputstream.adaptive is missing.

It is there for this Kodi only: a recording's address has a key made from a secret no other program on the machine is
told (see addresses.py), and a request must name 127.0.0.1 as its host, so a web page can't reach it through a name that
resolves there. Nothing here imports Kodi."""

import http.client
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urljoin

from . import addresses
from .api import ApiError, Unreachable

LL_HLS = ("#EXT-X-SERVER-CONTROL", "#EXT-X-PART-INF", "#EXT-X-PART:", "#EXT-X-PRELOAD-HINT", "#EXT-X-RENDITION-REPORT",
          "#EXT-X-SKIP")
URI = re.compile(r'URI="([^"]*)"')
PLAIN = re.compile(r"(?:[\w-][\w.-]*/)*[\w-][\w.-]*", re.ASCII)  # a name below the playlist's, which leads nowhere else
PLAYLISTS = ("live", "snapshot", "stream")
TYPES = dict.fromkeys(PLAYLISTS, "application/vnd.apple.mpegurl")
TYPES.update(media="video/mp4", segment="video/mp2t", ahead="text/plain")
FROM = re.compile(r"bytes=(\d+)-")  # a request for all from there on, as Kodi's are
PASSED_ON = ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges", "Last-Modified", "ETag")
CHUNK = 1 << 17  # bytes passed on at a time
KEPT = 8  # running recordings whose playlists' state is kept in mind: one plays at a time


def duration(line):
    """The seconds an `#EXTINF:` line gives its segment."""
    try:
        return float(line[8:].partition(",")[0])
    except ValueError:
        return 0.0


def rewrite(text, base, local, form):
    """`(playlist, last_part)`: Tapedeck's playlist in one of the three forms, and where its last part begins in the
    video, in seconds. The addresses below `base` (the recording's at Tapedeck) become the same below `local` (the
    service's), both ending in `/`; ValueError for any other, as Kodi would ask whoever it names."""
    def served(address):
        if PLAIN.fullmatch(address):
            return local + address  # as most are, thousands of them in a long recording's
        whole = urljoin(base, address)
        if not whole.startswith(base):
            raise ValueError("the playlist leads elsewhere: %s" % whole[:200])
        return local + whole[len(base):]

    out, position, last_part, ended = [], 0.0, 0.0, False
    for line in text.splitlines():
        if line.startswith("#EXTINF:"):
            position += duration(line)
            out.append(line)
            continue
        if not line.startswith("#"):
            out.append(served(line) if line else line)
            continue
        if line.startswith(LL_HLS) or line.startswith("#EXT-X-PLAYLIST-TYPE") and form != "stream":
            continue
        if line.startswith("#EXT-X-DISCONTINUITY") and not line.startswith("#EXT-X-DISCONTINUITY-SEQUENCE"):
            last_part = position
            if form == "live":
                continue
        if line.startswith("#EXT-X-ENDLIST"):
            ended = True
        out.append(URI.sub(lambda found: 'URI="%s"' % served(found.group(1)), line))  # an fMP4's first bytes
    if form == "snapshot" and not ended:
        out.append("#EXT-X-ENDLIST")
    return "\n".join(out) + "\n", last_part


def playlist_length(playlist):
    """The seconds a playlist's segments last."""
    return sum(duration(line) for line in playlist.splitlines() if line.startswith("#EXTINF:"))


def stays_below(path):
    """Whether a segment's path leads nowhere but further down from its recording, also where a proxy before Tapedeck
    decodes it once more."""
    plain = unquote(path)
    return unquote(plain) == plain and all(part not in ("", ".", "..") for part in plain.replace("\\", "/").split("/"))


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass  # Kodi hung up in the middle, as it does with every seek; standard error is Kodi's log


class Handler(BaseHTTPRequestHandler):
    """A request's thread; `proxy` is the Proxy it belongs to."""

    proxy = None

    def asked(self):
        """`(form, history_id, rest)` of a request that may be answered, else None; `rest` is a segment's path."""
        if (self.headers.get("Host") or "").lower() not in self.proxy.hosts:
            return None
        path, _, query = self.path.partition("?")
        try:
            key, form, name = path.lstrip("/").split("/", 2)
            name, _, rest = name.partition("/")
            history_id = int(name.split(".")[0])
        except ValueError:
            return None
        # as bytes: a text with other characters than ASCII can't be compared
        its_own = addresses.key(self.proxy.secret, history_id)
        if not secrets.compare_digest(key.encode("utf-8", "replace"), its_own.encode()) or form not in TYPES:
            return None
        if form == "segment":
            return (form, history_id, rest + ("?" + query if query else "")) if stays_below(rest) else None
        return None if rest else (form, history_id, "")

    def do_HEAD(self):
        # Kodi asks when it saves what it knows of a played item: no need to ask Tapedeck for that
        asked = self.asked()
        self.send_response(200 if asked else 404)
        self.send_header("Content-Type", TYPES[asked[0]] if asked else "text/plain")
        self.end_headers()

    def do_GET(self):
        asked = self.asked()
        if asked is None:
            self.answer(404, b"Not found", "text/plain")
            return
        form, history_id, rest = asked
        try:
            if form == "ahead":
                if self.proxy.heads is not None:
                    self.proxy.heads.prepare(self.proxy.base(history_id) + "media")
                self.answer(200, b"", TYPES[form])
            elif form == "media" and self.from_head(self.proxy.base(history_id) + "media"):
                pass
            elif form in PLAYLISTS:
                self.answer(200, self.proxy.playlist(form, history_id).encode("utf-8"), TYPES[form])
            else:
                self.pass_on(self.proxy.base(history_id) + (rest or "media"))
        except ApiError as e:  # Tapedeck's refusal
            self.answer(e.status, e.message.encode("utf-8", "replace"), "text/plain")
        except ConnectionError:
            pass  # Kodi hung up
        except Exception as e:  # Tapedeck is away, or whatever went wrong: Kodi asks again
            self.answer(502, str(e).encode("utf-8", "replace"), "text/plain")

    def pass_on(self, address):
        """Passes on one of Tapedeck's files as it comes. One that breaks off, on either side, ends the connection:
        Kodi then sees that something is missing, and asks for the rest."""
        with self.proxy.open(address, self.headers.get("Range")) as answer:
            self.start(answer.status, answer.headers)
            self.copy(answer)

    def from_head(self, address):
        """Answers with a recording's beginning from the local disk and the rest from Tapedeck, where it is kept or on
        its way, and still that of Tapedeck's file; whether it did."""
        asked = self.headers.get("Range")
        from_there_on = FROM.fullmatch(asked or "bytes=0-")
        if self.proxy.heads is None or not from_there_on:
            return False
        start = int(from_there_on.group(1))
        # playing one whose page wasn't opened fetches its beginning too: Kodi reads it as it comes, and it is kept
        head = self.proxy.heads.get(address) if start else self.proxy.heads.prepare(address)
        size = head.known() if head is not None else None
        if not size or start >= size or head.over and start >= head.here:
            return False
        behind = min(size, head.total - 1)
        with head.reading() as beginning, self.proxy.open(address, "bytes=%d-" % behind) as rest:
            if beginning is None or not head.matches(rest, behind):
                self.proxy.heads.drop(address, head)
                return False
            headers = dict(rest.headers.items())
            headers.update({"Content-Length": str(head.total - start), "Accept-Ranges": "bytes",
                            "Content-Range": "bytes %d-%d/%d" % (start, head.total - 1, head.total)})
            if not asked:
                del headers["Content-Range"]
            self.start(206 if asked else 200, headers)
            try:
                for data in head.read(beginning, start):
                    self.wfile.write(data)
                    start += len(data)
                if start == size < head.total:
                    self.copy(rest)
                elif start < size:
                    # fetching it ended before: from there on it comes from Tapedeck
                    with self.proxy.open(address, "bytes=%d-" % start) as more:
                        if head.matches(more, start):
                            self.copy(more)
            except (OSError, ApiError, Unreachable):
                pass  # Kodi hung up, or Tapedeck is away: Kodi asks again from where it is
        return True

    def start(self, status, headers):
        self.send_response(status)
        for name in PASSED_ON:
            if headers.get(name):
                self.send_header(name, headers[name])
        self.end_headers()

    def copy(self, answer):
        try:
            data = answer.read1(CHUNK)
            while data:
                self.wfile.write(data)
                data = answer.read1(CHUNK)
        except (OSError, http.client.HTTPException):
            pass

    def answer(self, status, data, kind):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class Proxy:
    """Serves on 127.0.0.1 at a free port, each recording below a key of its own. `fetch(history_id)` returns Tapedeck's
    playlist text, `base(history_id)` the address its files are below, and `open(address, range)` one of them to read
    from (see api.Client.open, or steady.Source.open, which goes on where an answer breaks off). `heads` keeps recordings'
    beginnings (heads.Heads). Keeps where each running recording's last part begins and how long its playlist is, for the
    player."""

    def __init__(self, fetch, base, open, clock=time.monotonic, heads=None):
        self.fetch, self.base, self.open, self.clock, self.heads = fetch, base, open, clock, heads
        self.secret = secrets.token_urlsafe(16)
        self.last_part = {}
        self.length = {}  # how long each recording's playlist is, in seconds of the video
        self.grown_at = {}  # when it last grew (clock)
        self.ended = set()  # recordings whose playlist has its end: nothing more will come
        self.lock = threading.Lock()  # for changing these four: each request has a thread of its own
        self.server = Server(("127.0.0.1", 0), type("ProxyHandler", (Handler,), {"proxy": self}))
        self.port = self.server.server_address[1]
        self.hosts = ("127.0.0.1:%d" % self.port, "localhost:%d" % self.port)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def address(self, form, history_id):
        return addresses.address(self.port, self.secret, form, history_id)

    def playlist(self, form, history_id):
        text = self.fetch(history_id)
        playlist, last_part = rewrite(text, self.base(history_id), self.address("segment", history_id) + "/", form)
        length = playlist_length(playlist)
        with self.lock:
            if history_id not in self.length:
                self.forget_others()
            self.last_part[history_id] = last_part
            self.note_length(history_id, length)
            if "#EXT-X-ENDLIST" in text:
                self.ended.add(history_id)
        return playlist

    def forget_others(self):
        """Makes room for one more recording: a Kodi that runs for weeks plays many."""
        for known in (self.last_part, self.length, self.grown_at):
            while len(known) >= KEPT:
                del known[next(iter(known))]
        self.ended.intersection_update(self.length)

    def note_length(self, history_id, length):
        if length > self.length.get(history_id, -1.0):
            self.length[history_id] = length
            self.grown_at[history_id] = self.clock()

    def stalled(self, history_id, after):
        """Whether the recording's playlist hasn't grown for `after` seconds while it may still grow: its stream is
        away, and Tapedeck waits a while for it to come back."""
        grown_at = self.grown_at.get(history_id)
        return grown_at is not None and history_id not in self.ended and self.clock() - grown_at >= after

    def close(self):
        if self.heads is not None:
            self.heads.close()
        self.server.shutdown()
        self.server.server_close()
