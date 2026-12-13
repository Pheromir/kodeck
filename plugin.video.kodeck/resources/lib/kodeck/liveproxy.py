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
Nothing here imports Kodi."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LL_HLS = ("#EXT-X-SERVER-CONTROL", "#EXT-X-PART-INF", "#EXT-X-PART:", "#EXT-X-PRELOAD-HINT", "#EXT-X-RENDITION-REPORT",
          "#EXT-X-SKIP")


def rewrite(text, base, snapshot):
    """`(playlist, last_part)`: Tapedeck's playlist in one of the two forms, its segments' addresses below `base`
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
        if line and not line.startswith("#") and "://" not in line:
            line = base + line
        out.append(line)
    if snapshot and not ended:
        out.append("#EXT-X-ENDLIST")
    return "\n".join(out) + "\n", last_part


class Proxy:
    """Serves the two forms on 127.0.0.1 at a free port; `fetch(history_id)` returns Tapedeck's playlist text and
    `base(history_id)` its segments' base address. Keeps where each recording's last part begins, for the player."""

    def __init__(self, fetch, base):
        self.fetch, self.base = fetch, base
        self.last_part = {}
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                try:
                    form, name = self.path.split("?")[0].strip("/").split("/")
                    history_id = int(name.split(".")[0])
                    if form not in ("live", "snapshot"):
                        raise ValueError(form)
                except ValueError:
                    self.answer(404, b"Not found", "text/plain")
                    return
                try:
                    text = proxy.fetch(history_id)
                except Exception as e:  # Tapedeck's answer, whatever went wrong: the player retries
                    self.answer(502, str(e).encode("utf-8", "replace"), "text/plain")
                    return
                playlist, last_part = rewrite(text, proxy.base(history_id), form == "snapshot")
                proxy.last_part[history_id] = last_part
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
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def url(self, history_id, snapshot=False):
        return "http://127.0.0.1:%d/%s/%d.m3u8" % (self.port, "snapshot" if snapshot else "live", history_id)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
