import gzip
import http.client
import json
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

TIMEOUT = 20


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
    parts = urlsplit(address)
    path = parts.path.rstrip("/")
    # people paste the address they have open, which may be a page of the UI
    for page in ("/link", "/api", "/library", "/login"):
        if path.endswith(page):
            path = path[: -len(page)]
    return "%s://%s%s" % (parts.scheme.lower(), parts.netloc, path)


def _query(params):
    return urlencode([(k, v) for k, v in params.items() if v is not None and v != ""])


class SameHostRedirect(HTTPRedirectHandler):
    """Follows redirects, but keeps the token for the host it was meant for: urllib sends a request's headers on to
    wherever the server redirects it."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urlsplit(newurl).netloc.lower() != urlsplit(req.full_url).netloc.lower():
            new.remove_header("Authorization")
        return new


class Client:
    def __init__(self, base, token=None, verify=True, user_agent="Kodeck"):
        self.base = normalize_base(base)
        self.token = token or None
        self.verify = verify
        self.user_agent = user_agent
        handlers = [SameHostRedirect()]
        if not verify:
            handlers.append(HTTPSHandler(context=ssl._create_unverified_context()))
        self._opener = build_opener(*handlers)

    def url(self, path, **params):
        query = _query(params)
        return self.base + "/api" + path + ("?" + query if query else "")

    def headers(self):
        return {"Authorization": "Bearer " + self.token} if self.token else {}

    def kodi_url(self, path, **params):
        """The address with Kodi's `|Name=value` header suffix, which Kodi's own HTTP client reads."""
        return with_kodi_headers(self.url(path, **params), self.headers(), self.verify, self.user_agent)

    def header_string(self):
        """Headers as inputstream.adaptive's `*_headers` properties take them."""
        return urlencode(self.headers(), quote_via=quote)

    def request(self, method, path, body=None, raw=False, **params):
        # gzip: a long list or a running recording's playlist, asked for again and again, is a fifth of its size
        headers = dict(self.headers(), Accept="application/json", **{"Accept-Encoding": "gzip"})
        if self.user_agent:
            headers["User-Agent"] = self.user_agent
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = Request(self.url(path, **params), data=data, headers=headers, method=method)
        try:
            with self._opener.open(request, timeout=TIMEOUT) as answer:
                content, status = _decoded(answer), answer.status
        except HTTPError as e:
            with e:
                raise _error(e.code, _decoded(e)) from None
        except (URLError, OSError, http.client.HTTPException) as e:
            raise Unreachable(str(getattr(e, "reason", e))) from None
        if raw:
            return content
        try:
            return json.loads(content.decode("utf-8")) if content else None
        except ValueError:
            # a login page of a proxy in front, a captive portal, another server at that address
            raise ApiError(status, "an answer that isn't Tapedeck's (no JSON): is the address right?") from None

    def get(self, path, **params):
        return self.request("GET", path, **params)

    def post(self, path, body=None):
        return self.request("POST", path, body if body is not None else {})

    def put(self, path, body):
        return self.request("PUT", path, body)

    def delete(self, path):
        return self.request("DELETE", path)


def _decoded(answer):
    content = answer.read()
    if (answer.headers.get("Content-Encoding") or "").lower() == "gzip":
        try:
            content = gzip.decompress(content)
        except (OSError, EOFError):
            raise Unreachable("the answer's compression is broken") from None
    return content


def with_kodi_headers(url, headers, verify=True, user_agent=None):
    options = dict(headers)
    if user_agent:
        options["User-Agent"] = user_agent
    if not verify:
        options["verifypeer"] = "false"
    return url + "|" + urlencode(options, quote_via=quote) if options else url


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
