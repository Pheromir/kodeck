"""The files Kodeck keeps on disk: written whole or not at all, a picture under a name made of its address, and gone
once nobody used them. Nothing here imports Kodi."""

import hashlib
import os
import threading
import time

DAY = 86400
EXTENSIONS = {b"\x89PNG": ".png", b"GIF8": ".gif", b"RIFF": ".webp", b"\xff\xd8\xff": ".jpg"}


def file_name(address):
    return hashlib.sha1(address.encode()).hexdigest()[:20]


def extension(data):
    """The extension for a picture's data; None for what is no picture Kodi shows."""
    if data.startswith(b"RIFF") and data[8:12] != b"WEBP":
        return None  # a sound or a film, which begin the same
    return next((e for magic, e in EXTENSIONS.items() if data.startswith(magic)), None)


def write(path, data):
    """Writes a file under its name only once it is whole, as another thread, or Kodi, may look for it meanwhile."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    part = "%s.%d-%d.part" % (path, os.getpid(), threading.get_ident())
    try:
        with open(part, "wb") as f:
            f.write(data)
        os.replace(part, path)
    except OSError:
        try:
            os.remove(part)
        except OSError:
            pass
        raise


def used(path):
    """Notes that a file is in use, for `tidy`; once a day is enough, and spares a device's flash memory."""
    try:
        if time.time() - os.path.getmtime(path) > DAY:
            os.utime(path)
    except OSError:
        pass


def kept(folder, address):
    """Where the picture of `address` is in `folder`; None when it isn't."""
    for suffix in EXTENSIONS.values():
        path = os.path.join(folder, file_name(address) + suffix)
        if os.path.isfile(path):
            used(path)
            return path
    return None


def keep(folder, address, data):
    """Keeps a picture's data in `folder`; ValueError for what is none (a login page, an error)."""
    suffix = extension(data)
    if suffix is None:
        raise ValueError("not a picture")
    path = os.path.join(folder, file_name(address) + suffix)
    try:
        write(path, data)
    except OSError:
        if not os.path.isfile(path):  # else another thread was first, and Kodi has it open already
            raise
    return path


def tidy(folder, keep_for):
    """Removes the files right in `folder` that nobody used for `keep_for` seconds."""
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        path = os.path.join(folder, name)
        try:
            if os.path.isfile(path) and time.time() - os.path.getmtime(path) > keep_for:
                os.remove(path)
        except OSError:
            pass  # in use, or gone meanwhile
