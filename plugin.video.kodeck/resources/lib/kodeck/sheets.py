"""Preview sheets on local disk, fetched in the order they are needed, for the window's tiles and the player's seek bar."""

import os
import queue
import shutil
import threading

import xbmc

from . import api, kodi


class Sheets(threading.Thread):
    """A recording's preview sheets on local disk, fetched in the order its frames need them. Kodi shows a local
    picture at once; one from the server shows only once it has arrived, which made the frames come unevenly."""

    def __init__(self, folder):
        super().__init__(daemon=True)
        self.folder = folder
        self.wanted = queue.Queue()
        self.generation = 0
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder, exist_ok=True)

    def path(self, entry, sheet):
        return os.path.join(self.folder, "%d-%d-%d.jpg" % (entry["id"], entry.get("previews_at") or 0, sheet))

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
            with open(target + ".part", "wb") as f:
                f.write(data)
            os.replace(target + ".part", target)

    def stop(self):
        self.wanted.put((None, None, None, None))
        shutil.rmtree(self.folder, ignore_errors=True)
