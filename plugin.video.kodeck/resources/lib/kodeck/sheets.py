"""Preview sheets on local disk, fetched in the order they are needed, and their frames cut out, for the window's
tiles and the player's seek bar."""

import os
import queue
import shutil
import threading

import xbmc

from . import api, items, kodi

try:
    from PIL import Image  # Kodi brings Pillow (LibreELEC's Python, Kodi's own on Windows)
except ImportError:
    Image = None

KEEP_FRAMES = 300  # frames cut out kept on disk, a few hundred kilobytes


class Sheets(threading.Thread):
    """A recording's preview sheets on local disk, fetched in the order its frames need them. Kodi shows a local
    picture at once; one from the server shows only once it has arrived, which made the frames come unevenly."""

    def __init__(self, folder):
        super().__init__(daemon=True)
        self.folder = folder
        self.wanted = queue.Queue()
        self.generation = 0
        self.lock = threading.Lock()
        self.frames = []  # frames cut out, oldest first
        self.unreadable = set()  # sheets Pillow couldn't read: said once, not for each of their frames
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder, exist_ok=True)

    def path(self, entry, sheet):
        return os.path.join(self.folder, "%d-%d-%d.jpg" % (entry["id"], entry.get("previews_at") or 0, sheet))

    def frame_path(self, entry, frame):
        """The frame as a picture of its own, cut out of its sheet once that is here; None before, and without
        Pillow. Kodi can't show a part of a picture: the list layouts that placed a sheet under a frame-sized clip
        were chosen once, never per frame, so they showed each sheet's first frame only."""
        sheet, row, column = items.frame_cell(frame)
        target = os.path.join(self.folder, "f-%d-%d-%d.jpg" % (entry["id"], entry.get("previews_at") or 0, frame))
        # the player asks from its keys' thread and its ticker alike
        with self.lock:
            if os.path.exists(target):
                return target
            source = self.path(entry, sheet)
            if Image is None or source in self.unreadable or not os.path.exists(source):
                return None
            try:
                with Image.open(source) as picture:
                    width, height = picture.size[0] // items.SHEET_SIDE, picture.size[1] // items.SHEET_SIDE
                    box = (column * width, row * height, (column + 1) * width, (row + 1) * height)
                    picture.crop(box).convert("RGB").save(target + ".part", "JPEG", quality=88)
                os.replace(target + ".part", target)
            except (OSError, ValueError) as e:
                self.unreadable.add(source)
                kodi.log("Preview sheet %d of %d can't be read: %s" % (sheet, entry["id"], e), xbmc.LOGWARNING)
                return None
            self.frames.append(target)
            while len(self.frames) > KEEP_FRAMES:
                try:
                    os.remove(self.frames.pop(0))
                except OSError:
                    pass
        return target

    def ready(self, entry, sheet):
        return os.path.exists(self.path(entry, sheet))

    def want(self, client, entry, sheets):
        """Fetches these sheets in this order, dropping what an earlier tile still wanted."""
        self.generation += 1
        for sheet in sheets:
            self.wanted.put((self.generation, client, entry, sheet))

    def run(self):
        while True:
            generation, client, entry, sheet = self.wanted.get()
            if generation is None:
                return
            target = self.path(entry, sheet)
            if generation != self.generation or os.path.exists(target):
                continue
            try:
                data = client.request("GET", "/history/%d/previews/%d" % (entry["id"], sheet), raw=True,
                                      v=entry.get("previews_at") or 0)
            except (api.ApiError, api.Unreachable) as e:
                kodi.log("Preview sheet %d of %d: %s" % (sheet, entry["id"], e), xbmc.LOGWARNING)
                continue
            try:
                with open(target + ".part", "wb") as f:
                    f.write(data)
                os.replace(target + ".part", target)
            except OSError as e:
                # the folder went with `stop` while this sheet was on its way, or the disk is full
                kodi.log("Preview sheet %d of %d: %s" % (sheet, entry["id"], e), xbmc.LOGDEBUG)

    def stop(self):
        self.wanted.put((None, None, None, None))
        shutil.rmtree(self.folder, ignore_errors=True)
