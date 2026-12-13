"""Jobs run one after another on a thread of their own, off the threads that draw and take keys: a request to Tapedeck
may take as long as its timeout. Nothing here imports Kodi."""

import queue
import threading


class Worker(threading.Thread):
    def __init__(self, failed):
        """`failed(key, error)` is told of a job that raised."""
        super().__init__(daemon=True)
        self.failed = failed
        self.jobs = queue.Queue()
        self.waiting = set()
        self.lock = threading.Lock()

    def submit(self, key, job):
        """Queues `job` unless one of that `key` still waits or runs; whether it was queued."""
        with self.lock:
            if key in self.waiting:
                return False
            self.waiting.add(key)
        self.jobs.put((key, job))
        return True

    def run(self):
        while True:
            key, job = self.jobs.get()
            if job is None:
                return
            try:
                job()
            except Exception as e:  # whatever a job did wrong: the next one still runs
                self.failed(key, e)
            finally:
                with self.lock:
                    self.waiting.discard(key)

    def stop(self):
        self.jobs.put((None, None))
