"""Jobs run one after another on a thread of their own, off the threads that draw and take keys: a request to Tapedeck
may take as long as its timeout. Nothing here imports Kodi."""

import queue
import threading


def side_by_side(jobs, most=4):
    """Runs the jobs on up to `most` threads and waits for all of them: each asks Tapedeck, which is mostly waiting."""
    left = queue.Queue()
    for job in jobs:
        left.put(job)

    def work():
        while True:
            try:
                job = left.get_nowait()
            except queue.Empty:
                return
            job()
    threads = [threading.Thread(target=work, daemon=True) for _ in range(min(most, left.qsize()))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


class Worker(threading.Thread):
    def __init__(self, failed):
        """`failed(key, error)` is told of a job that raised."""
        super().__init__(daemon=True)
        self.failed = failed
        self.jobs = queue.Queue()
        self.waiting = set()
        self.changed = threading.Condition()

    def submit(self, key, job):
        """Queues `job` unless one of that `key` still waits or runs; whether it was queued."""
        with self.changed:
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
                with self.changed:
                    self.waiting.discard(key)
                    self.changed.notify_all()

    def wait(self, secs):
        """Waits until every job is done, `secs` at most."""
        with self.changed:
            self.changed.wait_for(lambda: not self.waiting, secs)

    def stop(self):
        self.jobs.put((None, None))
