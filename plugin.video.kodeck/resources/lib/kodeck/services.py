"""The services Tapedeck records from. Twitch, YouTube, Kick and other sites are built into it; an extension adds another,
whose name, mark and words for why a stream can't be recorded come from Tapedeck's list (`/services`, since 0.2.0).
Nothing here imports Kodi."""

from . import marks
from .items import plain

BUILT_IN = {"": "twitch", "yt": "youtube", "kick": "kick", "web": "other"}  # by what their channels' logins begin with
NAMES = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick"}


def prefix(login):
    """What a login has before its first colon, which tells the service; nothing for Twitch's."""
    head, colon, _ = (login or "").partition(":")
    return head if colon else ""


def built_in(login):
    """Which of the built-in services a channel is on; None for one of an extension's."""
    return BUILT_IN.get(prefix(login))


class Services:
    """`listed` is Tapedeck's answer; without it only what is built in is known."""

    def __init__(self, listed=None):
        self.added = {}
        for service in listed if isinstance(listed, list) else []:
            begins = service.get("prefix") if isinstance(service, dict) else None
            if isinstance(begins, str) and prefix(begins) not in BUILT_IN:
                self.added[prefix(begins)] = service

    def told(self, login, what):
        return self.added.get(prefix(login), {}).get(what)

    def name(self, login):
        """What the channel's service is called; "" where nobody knows (its extension was removed), and for another
        site, which has no name of its own."""
        name = NAMES.get(built_in(login)) or self.told(login, "name")
        return plain(name).strip() if isinstance(name, str) else ""

    def held(self, login, reason, language):
        """The service's words for the reason why a channel's stream can't be recorded, in a language or else in English;
        "" where it has none."""
        words = self.told(login, "held")
        words = words.get(reason) if isinstance(words, dict) else None
        if isinstance(words, dict):
            words = words.get(language) or words.get("en") or next(iter(words.values()), "")
        return plain(words).strip() if isinstance(words, str) else ""

    def mark(self, login):
        """The service's mark, for marks.picture."""
        if built_in(login):
            return marks.BUILT_IN[built_in(login)]
        icon = self.told(login, "icon")
        if not isinstance(icon, dict) or not isinstance(icon.get("path"), str):
            return marks.PLUG
        return icon["path"], marks.seen(icon.get("color"))
