import os

import segno


def write_png(text, folder, name):
    """The QR code of `text` as a PNG in `folder`. A new name per code, since Kodi keeps pictures by path."""
    os.makedirs(folder, exist_ok=True)
    for old in os.listdir(folder):
        if old.startswith("qr-"):
            os.remove(os.path.join(folder, old))
    path = os.path.join(folder, "qr-%s.png" % name)
    segno.make(text, error="m", micro=False).save(path, kind="png", scale=12, border=2, dark="#000000", light="#ffffff")
    return path
