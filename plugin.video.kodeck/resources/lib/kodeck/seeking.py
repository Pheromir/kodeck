"""Seeking in Kodeck's player: jumps, chapters, and the seek bar's cursor with a preview of where it goes."""

import time

from . import items, timeline
from . import layout as L
from .live import LIVE_AT

JUMP = 10
SEEK_PRESS_GAP = 0.7  # presses closer than this count as one held key, which seeks further
FORGET_SEEK = 10  # seconds the timeline's cursor waits for OK, unless paused
JUMP_SETTLES = 1.0  # seconds after a jump for which Kodi may say yet where it was before


class Seeking:
    """The part of osd.Controls for it."""

    def seek(self, secs):
        """Goes to a place in the video, or as far as it can; where that is, None where it doesn't go."""
        if self.length > 0:
            # not to the very end: playback would end there, or wait for what a running recording hasn't got yet
            last = self.length - (LIVE_AT if self.running is not None and not self.running.snapshot else 2)
            if secs > last:
                if self.player.getTime() >= last:
                    return None  # there already: going to `last` would go back
                secs = last
        secs = max(0.0, secs)
        if self.running is not None and self.running.seek(secs):
            return None
        self.player.seekTime(secs)
        return secs

    def go_live(self):
        if self.running is not None:
            self.running.go_live()
        self.glimpse()

    def jump(self, delta):
        now = time.monotonic()
        # one after another, each counts from where the last one went
        at = self.jumped_to if now - self.jumped_at < JUMP_SETTLES else self.player.getTime()
        gone = self.seek(at + delta)
        if gone is not None:
            self.jumped_to, self.jumped_at = gone, now
        self.glimpse()

    def step(self, points, direction):
        target = timeline.step_to(points, self.player.getTime(), direction)
        if target is not None:
            self.seek(target)
        self.glimpse()

    def chapters(self, direction):
        self.step([c["start"] for c in self.entry.get("chapters") or []], direction)

    def move_seek(self, direction):
        now = time.monotonic()
        # presses close together seek further, unless the settings keep every step the same
        if self.accelerate and now - self.last_press < SEEK_PRESS_GAP:
            self.presses += 1
        else:
            self.presses = 0
        self.last_press = now
        if self.seeking is None:
            self.seeking = self.player.getTime()
        self.seeking = max(0.0, min(self.length - 2, self.seeking + direction * timeline.seek_step(self.presses)))
        frame = self.frame
        x = frame.at(self.seeking / (self.length or 1.0))
        self.set("kodeck.at.cursor", L.spot(x - frame.x))
        left = max(frame.x, min(frame.x + frame.width - L.OSD_PREVIEW[0], x - L.OSD_PREVIEW[0] // 2))
        self.set("kodeck.at.preview", L.spot(left))
        self.set("kodeck.seeking", "1")
        self.set("kodeck.seektime", items.length_text(self.seeking))
        chapter = timeline.span_at(self.entry.get("chapters"), self.seeking)
        self.set("kodeck.seekchapter", items.plain((chapter or {}).get("title")))
        self.show_preview()

    def show_preview(self):
        seeking = self.seeking  # the keys' thread ends a seek while the ticker is here
        if seeking is None:
            return
        sheets = self.entry.get("previews") or 0
        frame = int(seeking // items.FRAME_SECS)
        if not sheets or frame >= sheets * items.SHEET_FRAMES:
            self.set("kodeck.previewready", "")
            return
        sheet = items.frame_cell(frame)[0]
        if sheet != self.preview_sheet:
            self.preview_sheet = sheet
            wanted = [sheet] + [s for s in (sheet + 1, sheet - 1) if 1 <= s <= sheets]
            self.sheets.want(self.client, self.entry, wanted)
        if frame == self.preview_frame or not self.sheets.ready(self.entry, sheet):
            return
        self.preview_frame = frame  # also when its sheet can't be read: it isn't tried again with every tick
        path = self.sheets.frame_path(self.entry, frame)
        if not path:
            self.set("kodeck.previewready", "")
            return
        self.set("kodeck.frame", path)
        self.set("kodeck.previewready", "1")

    def end_seek(self, apply):
        if self.seeking is not None and apply:
            self.seek(self.seeking)
        self.seeking = None
        self.preview_frame = None
        self.set("kodeck.seeking", "")
        self.set("kodeck.previewready", "")
