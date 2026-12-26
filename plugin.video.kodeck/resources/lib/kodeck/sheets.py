"""Preview sheets on local disk, fetched in the order they are needed, and their frames cut out, for the window's
tiles and the player's seek bar."""

import os
import queue
import shutil
import threading
import time
import uuid

import xbmc

from . import api, files, items, kodi

try:
    from PIL import Image  # Kodi brings Pillow (LibreELEC's Python, Kodi's own on Windows)
except ImportError:
    Image = None

KEEP_FRAMES = 300  # frames cut out kept on disk, a few hundred kilobytes
KEEP_SHEETS = 80  # sheets kept, those used last: some 70 megabytes, and more than a recording of 20 hours has


def forget_old(folder):
    """Removes the folders in `folder` that a Kodi which ended meanwhile left behind."""
    files.tidy(folder, 0)
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        path = os.path.join(folder, name)
        try:
            if time.time() - os.path.getmtime(path) > files.DAY:
                shutil.rmtree(path, ignore_errors=True)
        except OSError:
            pass


class Sheets(threading.Thread):
    """A recording's preview sheets on local disk, fetched in the order its frames need them. Kodi shows a local
    picture at once; one from the server shows only once it has arrived, which made the frames come unevenly."""

    def __init__(self, folder):
        """`folder` is for all of a kind: each has its own in it, as the next player may open before the last one
        has ended and taken its sheets away."""
        super().__init__(daemon=True)
        self.folder = os.path.join(folder, uuid.uuid4().hex)
        self.wanted = queue.Queue()
        self.generation = 0
        self.stopped = False
        self.decoded = None, None  # the sheet cut from last, and its picture
        self.lock = threading.Lock()
        self.frames = []  # frames cut out, oldest first
        self.kept = []  # sheets that are here, the one used last at the end
        self.unreadable = set()  # sheets Pillow couldn't read: said once, not for each of their frames
        forget_old(folder)
        os.makedirs(self.folder, exist_ok=True)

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
            if self.stopped:
                return None
            if os.path.exists(target):
                return target
            source = self.path(entry, sheet)
            if Image is None or source in self.unreadable or not os.path.exists(source):
                return None
            self.keep(source)
            try:
                if self.decoded[0] != source:
                    # the frames asked for one after another are mostly on the same sheet: reading it takes the time
                    with Image.open(source) as opened:
                        self.decoded = source, opened.convert("RGB")
                picture = self.decoded[1]
                width, height = picture.size[0] // items.SHEET_SIDE, picture.size[1] // items.SHEET_SIDE
                box = (column * width, row * height, (column + 1) * width, (row + 1) * height)
                picture.crop(box).save(target + ".part", "JPEG", quality=88)
                os.replace(target + ".part", target)
            except (OSError, ValueError, Image.DecompressionBombError) as e:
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

    def cancel(self):
        """Discard the previous tile's queue even when the new tile has no preview."""
        self.generation += 1

    def want(self, client, entry, sheets):
        """Fetches these sheets in this order, dropping what an earlier tile still wanted."""
        self.cancel()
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
            with self.lock:
                if self.stopped:
                    return  # the folder is gone: writing would make it anew
                if generation != self.generation:
                    continue
                try:
                    files.write(target, data)
                except OSError as e:  # the disk is full, say
                    kodi.log("Preview sheet %d of %d: %s" % (sheet, entry["id"], e), xbmc.LOGDEBUG)
                    continue
                self.keep(target)

    def keep(self, path):
        """Notes that a sheet is in use, and removes the ones nobody used for longest."""
        self.kept = [other for other in self.kept if other != path] + [path]
        while len(self.kept) > KEEP_SHEETS:
            try:
                os.remove(self.kept.pop(0))
            except OSError:
                pass

    def stop(self):
        with self.lock:
            self.stopped = True
            self.decoded = None, None
            shutil.rmtree(self.folder, ignore_errors=True)
        self.wanted.put((None, None, None, None))
