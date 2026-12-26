import http.client
import json
import ssl
import zlib
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener, getproxies

from .connections import Connections, remaining

TIMEOUT = 20
LARGEST = 32 << 20  # bytes of an answer that is taken whole: the playlist of a week's recording has 14 million
CHUNK = 1 << 16


class ApiError(Exception):
    def __init__(self, status, message, body=None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.body = body


class Unauthorized(ApiError):
    pass


class Forbidden(ApiError):
    pass


class Unreachable(Exception):
    pass


def normalize_base(address):
    address = address.strip()
    if not address:
        return ""
    if "://" not in address:
        address = "http://" + address
    try:
        parts = urlsplit(address)
    except ValueError:  # "http://[": no address
        return ""
    path = parts.path.rstrip("/")
    # people paste the address they have open, which may be a page of the UI
    for page in ("/link", "/api", "/library", "/login"):
        if path.endswith(page):
            path = path[: -len(page)]
    return "%s://%s%s" % (parts.scheme.lower(), parts.netloc, path)


def same_server(address, other):
    """Whether the token given for `address` may go to `other`: the same host and port, and never from https to http,
    where anyone on the way could read it. From http to https it may, on the usual ports or the same one."""
    try:
        a, b = urlsplit(address), urlsplit(other)
        ports = tuple(p.port or {"http": 80, "https": 443}.get(p.scheme.lower()) for p in (a, b))
    except ValueError:  # a port that is none
        return False
    if not a.hostname or a.hostname != b.hostname:
        return False
    if a.scheme.lower() == b.scheme.lower():
        return ports[0] == ports[1]
    return (a.scheme.lower(), b.scheme.lower()) == ("http", "https") and (ports[0] == ports[1] or ports == (80, 443))


def _query(params):
    return urlencode([(k, v) for k, v in params.items() if v is not None and v != ""])


class SameHostRedirect(HTTPRedirectHandler):
    """Follows redirects, but keeps the token for the server it was meant for (see same_server): urllib sends a
    request's headers on to wherever the server redirects it."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and not same_server(req.full_url, newurl):
            new.remove_header("Authorization")
        return new


class Client:
    def __init__(self, base, token=None, verify=True, user_agent="Kodeck"):
        self.base = normalize_base(base)
        self.token = token or None
        self.verify = verify
        self.user_agent = user_agent
        handlers, context = [SameHostRedirect()], None
        if self.base.startswith("https:"):
            # one for all its requests: reading the system's certificates anew for each takes a weak device a while
            context = ssl.create_default_context() if verify else ssl._create_unverified_context()
            context.set_alpn_protocols(["http/1.1"])
            handlers.append(HTTPSHandler(context=context))
        self._opener = build_opener(*handlers)
        scheme = urlsplit(self.base).scheme
        # through a proxy the system names, urllib asks: it knows how
        direct = scheme in ("http", "https") and scheme not in getproxies()
        self._connections = Connections(self.base, context) if direct else None

    def url(self, path, **params):
        query = _query(params)
        return self.base + "/api" + path + ("?" + query if query else "")

    def headers(self):
        return {"Authorization": "Bearer " + self.token} if self.token else {}

    def request(self, method, path, body=None, raw=False, **params):
        # gzip: a long list or a running recording's playlist, asked for again and again, is a fifth of its size
        headers = dict(self.headers(), Accept="application/json", **{"Accept-Encoding": "gzip"})
        if self.user_agent:
            headers["User-Agent"] = self.user_agent
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        content, status = self._send(Request(self.url(path, **params), data=data, headers=headers, method=method))
        if raw:
            return content
        try:
            return json.loads(content.decode("utf-8")) if content else None
        except ValueError:
            # a login page of a proxy in front, a captive portal, another server at that address
            raise ApiError(status, "an answer that isn't Tapedeck's (no JSON): is the address right?") from None

    def _send(self, request, timeout=TIMEOUT):
        """`(content, status)` of the answer; ApiError for a refusal, Unreachable for none or a broken one."""
        with self._open(request, timeout) as answer:
            try:
                return _decoded(answer), answer.status
            except (OSError, http.client.HTTPException) as e:
                raise Unreachable(str(e)) from None

    def _open(self, request, timeout, deadline=None):
        """The answer to read from, which the caller closes; the same errors."""
        try:
            if self._connections is not None and request.get_method() == "GET":
                headers = {name.title(): value for name, value in request.header_items()}
                answer = self._connections.get(request.selector, headers, timeout, deadline)
                if answer.status < 300:
                    return answer
                if answer.status >= 400:
                    with answer:
                        try:
                            content = _decoded(answer)
                        except (Unreachable, OSError, http.client.HTTPException):
                            content = b""  # its text broke off: what it says is in its status
                    raise _error(answer.status, content)
                answer.close()  # led elsewhere: urllib follows, and keeps the token where it belongs
            return self._opener.open(request, timeout=remaining(deadline, timeout))
        except HTTPError as e:
            with e:
                try:
                    content = _decoded(e)
                except (Unreachable, OSError, http.client.HTTPException):
                    content = b""  # its text broke off: what it says is in its status
            raise _error(e.code, content) from None
        except (URLError, OSError, http.client.HTTPException) as e:
            raise Unreachable(str(getattr(e, "reason", e))) from None

    def _file(self, address, **headers):
        """The request for one of Tapedeck's files, by its whole address."""
        headers.update(self.headers())
        if self.user_agent:
            headers["User-Agent"] = self.user_agent
        return Request(address, headers=headers)

    def picture(self, address, timeout=TIMEOUT):
        """The data of one of Tapedeck's pictures."""
        return self._send(self._file(address, Accept="image/*"), timeout)[0]

    def open(self, address, asked_range=None, deadline=None):
        """One of Tapedeck's files as an answer to read from, which the caller closes: the part a `Range` header asks
        for, or all of it."""
        return self._open(self._file(address, **({"Range": asked_range} if asked_range else {})), TIMEOUT, deadline)

    def get(self, path, **params):
        return self.request("GET", path, **params)

    def post(self, path, body=None):
        return self.request("POST", path, body if body is not None else {})

    def put(self, path, body):
        return self.request("PUT", path, body)

    def delete(self, path):
        return self.request("DELETE", path)


def whole(answer, most):
    """All of an answer; Unreachable where that is more than `most` bytes. What stands in for Tapedeck at a wrong address,
    or between, could fill the device's memory else."""
    told = answer.headers.get("Content-Length") or ""
    parts, size = [], 0
    if told.isdigit():
        if int(told) <= most:
            return answer.read()
        size = int(told)
    while size <= most:
        part = answer.read(CHUNK)
        if not part:
            return b"".join(parts)
        parts.append(part)
        size += len(part)
    raise Unreachable("the answer is larger than %d MB" % (most >> 20))


def _decoded(answer):
    """An answer's content, unpacked: a few kilobytes may be gigabytes then."""
    content = whole(answer, LARGEST)
    if (answer.headers.get("Content-Encoding") or "").lower() != "gzip":
        return content
    unpacked = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        content = unpacked.decompress(content, LARGEST + 1)
    except zlib.error:
        raise Unreachable("the answer's compression is broken") from None
    if len(content) > LARGEST:
        raise Unreachable("the answer is larger than %d MB" % (LARGEST >> 20))
    if not unpacked.eof:
        raise Unreachable("the answer breaks off")
    return content


def _error(status, content):
    text = content.decode("utf-8", "replace").strip()
    body = None
    try:
        body = json.loads(text)
    except ValueError:
        pass
    message = body.get("error", text) if isinstance(body, dict) else text
    kind = {401: Unauthorized, 403: Forbidden}.get(status, ApiError)
    return kind(status, message or "HTTP %d" % status, body)
