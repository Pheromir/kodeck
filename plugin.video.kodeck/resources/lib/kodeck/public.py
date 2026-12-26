"""What others than Tapedeck answer: the lists and pictures of the chat's emotes, and channels' pictures from their
platforms. They are asked over https only, and never get to see the device's token. Nothing here imports Kodi."""

import functools
import http.client
import ssl
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

from .api import Unreachable, whole

SCHEME = "https"
TIMEOUT = 10
PICTURE = 4 << 20  # bytes of a picture, at most
LIST = 16 << 20  # and of an emote list: 7TV's for a channel with a thousand of them has 2.4 million
# Where the chat's emotes come from: Twitch, YouTube, Kick, 7TV, BetterTTV and FrankerFaceZ. A message or a list names
# their addresses, and nobody else's are asked, least of all something in the network at home
EMOTES = ("static-cdn.jtvnw.net", "ggpht.com", "googleusercontent.com", "files.kick.com", "7tv.io", "7tv.app",
          "betterttv.net", "frankerfacez.com")


def secure(address, hosts=None):
    """Whether an address may be asked: over https, and with `hosts` at one of them, or a name below it, only."""
    try:
        parts = urlsplit(address)
        host = parts.hostname or ""
    except ValueError:
        return False
    return parts.scheme == SCHEME and bool(host) and (
        hosts is None or any(host == name or host.endswith("." + name) for name in hosts))


class Redirect(HTTPRedirectHandler):
    """Follows a redirect only to where may be asked, too."""

    def __init__(self, hosts):
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not secure(newurl, self.hosts):
            raise Unreachable("led to %s" % urlsplit(newurl).netloc)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


@functools.lru_cache(maxsize=None)
def _opener(hosts):
    # one for all requests: reading the system's certificates anew for each takes a weak device a while
    return build_opener(Redirect(hosts), HTTPSHandler(context=ssl.create_default_context()))


def fetch(address, accept, most, hosts=None):
    """What is at `address`, all of it: raises for what fails, is larger than `most` or may not be asked."""
    if not secure(address, hosts):
        raise ValueError("not asked: %s" % address[:200])
    request = Request(address, headers={"User-Agent": "Kodeck", "Accept": accept})
    try:
        with _opener(hosts).open(request, timeout=TIMEOUT) as answer:
            return whole(answer, most)
    except http.client.HTTPException as e:
        raise Unreachable(str(e)) from None
