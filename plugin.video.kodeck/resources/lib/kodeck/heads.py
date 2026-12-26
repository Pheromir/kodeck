"""The beginnings of saved recordings, up to where the video's data starts, on local disk. An MP4 begins with its index
(the `moov` box): for a recording of many hours tens of megabytes, which Kodi reads whole before it shows a picture. So
it is fetched as soon as a recording's page opens, and kept for the recordings watched last. Nothing here imports
Kodi."""

import json
import os
import shutil
import struct
import threading
import time
import uuid
from contextlib import contextmanager

from . import files
from .steady import described, span

KEEP = 4  # recordings whose beginning is kept
MORE = 1 << 20  # bytes kept past the index: the first of the video, which Kodi reads on to
LARGEST = 200 << 20  # an index beyond this isn't kept
SEARCHED = 1 << 20  # where the index has to begin
ROOM = 2 << 30  # bytes that must stay free on the disk
CHUNK = 1 << 17
PATIENCE = 20  # seconds a reader waits for more of what is still being fetched


def index_end(data):
    """Where an MP4's index ends, by the file's first bytes; None while they are too few to tell, 0 where the video's
    data comes before it, or it is no MP4."""
    at = 0
    while at + 16 <= len(data):
        size, kind = struct.unpack(">I4s", data[at:at + 8])
        if size == 1:
            size = struct.unpack(">Q", data[at + 8:at + 16])[0]
        if kind == b"moov":
            return at + size
        if kind in (b"mdat", b"moof") or size < 8:
            return 0
        at += size
        if at > SEARCHED:
            return 0
    return None


class Head:
    """One recording's beginning: `size` bytes of it are to be in `path`, `here` are there already."""

    def __init__(self, path):
        self.path = path
        self.size = self.total = None
        self.version = ""
        self.here = 0
        self.over = False  # nothing more comes: it is whole, or fetching it ended before
        self.readers = 0
        self.changed = threading.Condition()

    def note(self, **values):
        with self.changed:
            self.__dict__.update(values)
            self.changed.notify_all()

    def known(self):
        """Its size, once it is known; None when there is none to be had."""
        with self.changed:
            self.changed.wait_for(lambda: self.size is not None or self.over, PATIENCE)
            return self.size

    def matches(self, answer, at):
        """Whether an answer is of the file this is the beginning of, and begins at `at` as asked: a proxy may give the
        whole file for a part of it."""
        return self.total is not None and described(answer) == (self.total, self.version) and span(answer)[0] == at

    @contextmanager
    def reading(self):
        """Its file, to `read` from; None where that is gone from the disk. Meanwhile it isn't tidied away."""
        with self.changed:
            self.readers += 1
        try:
            f = open(self.path, "rb")
        except OSError:
            f = None
        try:
            yield f
        finally:
            if f is not None:
                f.close()
            with self.changed:
                self.readers -= 1

    def read(self, f, at):
        """The bytes from `at` on, as they come; ends early where fetching did."""
        f.seek(at)
        while at < self.size:
            with self.changed:
                self.changed.wait_for(lambda at=at: self.here > at or self.over, PATIENCE)
                there = self.here - at
            data = f.read(min(CHUNK, there)) if there > 0 else b""
            if not data:
                return
            at += len(data)
            yield data


class Heads:
    """Those in `folder`, by the recordings' addresses; `open(address, range)` asks Tapedeck (see api.Client.open),
    `note(text)` is told why one couldn't be fetched."""

    def __init__(self, folder, open, note=lambda text: None):
        self.folder, self.open, self.note = folder, open, note
        self.known = {}  # address: Head, the one used last at the end
        self.lock = threading.Lock()
        self.closed = False
        self.recall()

    def recall(self):
        """Takes over what an earlier Kodi kept, the one used last at the end, and removes what it didn't finish."""
        try:
            there = os.listdir(self.folder)
            names = sorted((n for n in there if n.endswith(".json")),
                           key=lambda n: os.path.getmtime(os.path.join(self.folder, n)))
        except OSError:
            return
        for name in there:
            if not name.endswith(".json") and name + ".json" not in names:
                self.remove(os.path.join(self.folder, name))
        for name in names:
            path = os.path.join(self.folder, name[:-len(".json")])
            try:
                with open(path + ".json", encoding="utf-8") as f:
                    kept = json.load(f)
                if os.path.getsize(path) != kept["size"]:
                    raise ValueError("not whole")
                head = Head(path)
                head.note(size=kept["size"], here=kept["size"], total=kept["total"], version=kept["version"], over=True)
                self.known[kept["address"]] = head
            except (OSError, ValueError, KeyError, TypeError):
                self.remove(path)

    @staticmethod
    def remove(path):
        for name in (path, path + ".json"):
            try:
                os.remove(name)
            except OSError:
                pass

    def get(self, address):
        """The recording's Head where it is kept or on its way, else None."""
        with self.lock:
            return self.known.get(address)

    def prepare(self, address):
        """The recording's Head, fetched on a thread of its own unless it is here. Another one still on its way that
        nobody reads is given up: its page was left."""
        with self.lock:
            head = self.known.pop(address, None)
            # one that broke off, or whose file somebody took away, is fetched anew
            if head is None or head.over and not (head.here == head.size and os.path.isfile(head.path)):
                if self.closed:
                    return None
                # a file of its own each time, as the one before may be read, or taken away, a moment longer
                head = Head(os.path.join(self.folder, "%s-%s" % (files.file_name(address), uuid.uuid4().hex[:8])))
                threading.Thread(target=self.fetch, args=(address, head), daemon=True).start()
            else:
                files.used(head.path + ".json")
            for other in self.known.values():
                if not other.over and not other.readers:
                    other.note(over=True)
            self.known[address] = head
            return head

    def drop(self, address, head):
        """Forgets one that is of another version than Tapedeck's file is now."""
        with self.lock:
            if self.known.get(address) is head:
                del self.known[address]
        head.note(over=True)
        self.remove(head.path)

    def fetch(self, address, head):
        try:
            os.makedirs(self.folder, exist_ok=True)
            if shutil.disk_usage(self.folder).free > ROOM:
                self.load(address, head)
        except Exception as e:  # Tapedeck is away, the disk is full: Kodi then gets it from Tapedeck as it plays
            self.note("A recording's beginning wasn't fetched: %s: %s" % (type(e).__name__, e))
        head.note(over=True)
        self.tidy()

    def load(self, address, head):
        with self.open(address, "bytes=0-") as answer:
            total, version = described(answer)
            start, end = b"", None
            while end is None and not head.over:
                data = answer.read1(CHUNK)
                if not data:
                    return
                start += data
                end = index_end(start)
            if not end or end > LARGEST or total is None:
                return
            size = min(end + MORE, total)
            with open(head.path, "wb", buffering=0) as f:
                f.write(start[:size])
                here = min(len(start), size)
                head.note(total=total, version=version, size=size, here=here)
                while here < size and not head.over:
                    data = answer.read1(min(CHUNK, size - here))
                    if not data:
                        return
                    f.write(data)
                    here += len(data)
                    head.note(here=here)
        if here == size:
            files.write(head.path + ".json", json.dumps(
                {"address": address, "size": size, "total": total, "version": version}).encode("utf-8"))

    def tidy(self):
        """Keeps the ones used last."""
        with self.lock:
            useless = [a for a, h in self.known.items() if h.over and h.here != h.size]
            whole = [a for a in self.known if a not in useless and self.known[a].over]
            gone = [self.known.pop(a) for a in useless + whole[:-KEEP] if not self.known[a].readers]
        for head in gone:
            self.remove(head.path)

    def forget_old(self, keep_for):
        """Removes those nobody used for `keep_for` seconds."""
        def old(head):
            try:
                return head.over and not head.readers and time.time() - os.path.getmtime(head.path + ".json") > keep_for
            except OSError:
                return False
        with self.lock:
            gone = [self.known.pop(address) for address, head in list(self.known.items()) if old(head)]
        for head in gone:
            self.remove(head.path)

    def close(self):
        with self.lock:
            self.closed = True
            for head in self.known.values():
                head.note(over=True)
