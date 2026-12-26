"""Where Kodeck's service serves recordings on this device (see localserver.py), for it and for those that ask it.
Nothing here imports Kodi."""

import hashlib
import hmac


def key(secret, history_id):
    """What a recording's addresses begin with, each one's another. Kodi's remote interface tells where what plays comes
    from until Kodi has played it once: that then opens nothing but this recording, while Kodi runs."""
    return hmac.new(secret.encode(), b"%d" % history_id, hashlib.sha256).hexdigest()[:32]


def address(port, secret, form, history_id):
    """A recording in one of its forms, without the extension."""
    return "http://127.0.0.1:%s/%s/%s/%d" % (port, key(secret, history_id), form, history_id)
