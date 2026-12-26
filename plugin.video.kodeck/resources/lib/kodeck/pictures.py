"""Pictures (thumbnails, channels' pictures) as local files. Kodi keeps the address of every picture it loads in its
database and hands it out through its remote interface: that of one of Tapedeck's would have the device's token in it,
that of a channel's at its platform tells what is watched here. So Kodeck fetches them itself, and Kodi gets to see the
file only. Nothing here imports Kodi."""

import os
import queue
import threading
import time

from . import files, public
from .api import ApiError, Unreachable

THREADS = 4
TIMEOUT = 10
KEEP_FOR = 30 * files.DAY  # how long a picture nobody looked at is kept
LIVE = "live"  # the folder for running recordings' pictures, each good for a minute: kept for a day


class Fetch(threading.Event):
    """A picture on its way, for all who want it."""

    found = None


class Pictures:
    """Pictures in `folder` by their address, which names their version. The threads start with the first picture
    that has to be fetched, and `stop` ends them. `failed(text)` is told what went wrong showing one."""

    def __init__(self, folder, failed=None):
        self.folder, self.failed = folder, failed or (lambda text: None)
        self.wanted = queue.Queue()
        self.page = 0  # counts the pages: what an earlier one still wanted is left out
        self.threads = []
        self.under_way = {}  # address: its Fetch
        self.stopped = False
        self.lock = threading.Lock()

    def here(self, client, address, live=False):
        """The local file, which Kodi can show at once; None for a picture that isn't here."""
        return files.kept(self.place(live), address)

    def place(self, live):
        return os.path.join(self.folder, LIVE) if live else self.folder

    def fetch(self, client, address, live=False, timeout=TIMEOUT):
        """The picture as `here` gives it, fetched first where it has to be; None when it can't be had. One that is on
        its way already is waited for: the home page has a recording in two of its rows, and on Windows Kodi can't read
        a file while it is written a second time."""
        with self.lock:
            fetch = self.under_way.get(address)
            first = fetch is None
            if first:
                fetch = self.under_way[address] = Fetch()
        if not first:
            fetch.wait(timeout)
            return fetch.found
        try:
            fetch.found = self.here(client, address, live) or self.get(client, address, live, timeout)
            return fetch.found
        finally:
            with self.lock:
                del self.under_way[address]
            fetch.set()

    def get(self, client, address, live, timeout):
        try:
            if address.startswith(client.base + "/"):
                data = client.picture(address, timeout)
            else:
                data = public.fetch(address, "image/*", public.PICTURE)
            return files.keep(self.place(live), address, data)
        except (ApiError, Unreachable, OSError, ValueError):
            return None

    def show(self, client, address, put, lasting=False, live=False):
        """Calls `put(path)` with the picture: now when it is here, else from a thread once it was fetched, unless
        the page was left by then (`drop`); a `lasting` one comes all the same."""
        found = self.here(client, address, live)
        if found is not None:
            put(found)
            return
        with self.lock:
            if self.stopped:
                return  # a thread started now would never end, and Kodi, which waits for it, neither
            self.wanted.put((None if lasting else self.page, client, address, put, live))
            if len(self.threads) < THREADS:
                thread = threading.Thread(target=self.run, daemon=True)
                self.threads.append(thread)
                thread.start()

    def drop(self):
        """Leaves out what is wanted so far: its page is built anew, or left."""
        self.page += 1

    def run(self):
        while True:
            page, client, address, put, live = self.wanted.get()
            if put is None:
                return
            try:
                if page is None or page == self.page:
                    found = self.fetch(client, address, live)
                    if found is not None:
                        put(found)
            except Exception as e:  # its window is gone, say: the next picture may be another's
                self.failed("%s: %s" % (type(e).__name__, e))
            finally:
                self.wanted.task_done()

    def fetch_all(self, client, addresses, within, live=False):
        """`{address: picture}` for those of a list that are here or come `within` seconds: a plain Kodi list can't
        be changed once it is shown. What comes later is here the next time."""
        found = {}
        wanted = {address for address in addresses if address}
        for address in wanted:
            self.show(client, address, lambda path, address=address: found.__setitem__(address, path), live=live)
        end = time.monotonic() + within
        while len(found) < len(wanted) and time.monotonic() < end and not self.idle():
            time.sleep(0.02)
        self.drop()
        return dict(found)

    def idle(self):
        """Whether nothing wanted is left to do: the pictures still missing can't be had."""
        return self.wanted.unfinished_tasks == 0

    def stop(self):
        self.drop()
        with self.lock:
            self.stopped = True
            for _ in self.threads:
                self.wanted.put((None, None, None, None, None))
            self.threads = []


def tidy(folder):
    files.tidy(folder, KEEP_FOR)
    files.tidy(os.path.join(folder, LIVE), files.DAY)
