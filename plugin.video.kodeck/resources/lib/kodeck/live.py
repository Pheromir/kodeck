"""A running recording in Kodeck's player, played through the service's playlists (localserver.py): going to the place
chosen to start from, changing between the live playlist and a snapshot for a seek the other can't make, pausing before
the end while its stream is away, and going to where the recording is now."""

import time

import xbmc

from . import items, kodi, playback

START_AFTER = 3.0  # seconds of playback before going to the place chosen to start from: a seek while it loads fails
AT_EDGE = 30  # seconds from where the recording is now that count as live
LIVE_AT = 8  # seconds before the end of what is recorded that a running recording plays at when it is live
DELAY = 16  # seconds before the end inputstream.adaptive means to start at
THERE = 15  # seconds from the place chosen to start from that count as there: by START_AFTER, and a segment off
HOLD_BEFORE = 6  # seconds before the end of what was recorded where playback pauses while the recording doesn't grow
STALLED_AFTER = 20  # seconds without a new segment after which a recording counts as not growing
SNAPSHOT_END = 20  # seconds before a snapshot's end where playback goes on in the live playlist
RESTART_FOR = 10  # seconds playing anew may take; longer, and it counts as failed


class Live:
    """The player's `window` gives the recording (`entry`), Kodi's `player`, `seek` and `set`; `proxy` is the
    service's localserver.Proxy, which knows the playlist's length and where its last part begins."""

    def __init__(self, window, proxy, snapshot=False, start_at=None, clock=time.monotonic):
        self.window, self.proxy, self.clock = window, proxy, clock
        self.snapshot = snapshot  # played as it was when it started, to reach its earlier parts
        self.start_at = start_at  # where to go once it plays: the live playlist starts where the recording is now
        self.settled = False  # whether it is where it is to start, or went where the viewer said
        self.opened_at = clock()
        self.restarting, self.restarted_at = False, 0.0
        self.held = False
        self.paused_here = False

    @property
    def history_id(self):
        return self.window.entry["id"]

    def length(self):
        """How long the recording is by its playlist; None until the service has served it. Tapedeck's own counts on
        with the clock while a stream is away, and inputstream.adaptive misjudges one of several parts."""
        return self.proxy.length.get(self.history_id)

    def edge(self):
        """Where the recording is now."""
        return self.length() or self.window.player.getTotalTime()

    def seek(self, secs):
        """Plays the recording anew for a place the playing form can't reach: the live playlist only its last part,
        a snapshot only what there was when it began. True when it did, or does already."""
        self.settled = True
        if self.starts_anew():
            return True
        if not self.snapshot and secs < self.proxy.last_part.get(self.history_id, 0.0) - 1:
            self.restart(secs, True)
            return True
        if self.snapshot and secs > self.window.player.getTotalTime() - SNAPSHOT_END:
            self.restart(secs, False)
            return True
        return False

    def restart(self, secs, snapshot):
        """Plays the recording anew, live (from `secs`, or where it is now) or as a snapshot from `secs`; the service
        then opens the player over it again."""
        self.restarting, self.restarted_at = True, self.clock()
        kodi.home().clearProperty(kodi.PLAY_FAILED)
        kodi.log("Running recording %d: %s from %s" % (self.history_id, "snapshot" if snapshot else "live", secs))
        playback.start(self.window.entry, secs, snapshot)

    def starts_anew(self):
        """Whether the recording is about to play anew. Not any more where that failed (Tapedeck didn't answer just
        then): what played goes on, and so does the player."""
        if self.restarting and (kodi.home().getProperty(kodi.PLAY_FAILED)
                                or self.clock() - self.restarted_at >= RESTART_FOR):
            kodi.log("Running recording %d: it didn't play anew" % self.history_id, xbmc.LOGWARNING)
            self.restarting = False
        return self.restarting

    def follow(self, position):
        """What a tick does for a running recording. The position, or None while it starts anew or seeks."""
        if self.starts_anew():
            return None
        if not self.settled and self.clock() - self.opened_at >= START_AFTER:
            self.settled = True
            # a snapshot is there already, as Kodi starts it at the place its item names
            if self.start_at is not None and not (self.snapshot and abs(position - self.start_at) < THERE):
                self.window.seek(self.start_at)
                return None
            if self.start_at is None and not self.snapshot and self.edge() - position > AT_EDGE:
                # inputstream.adaptive goes back by as many segments as the last one fits into its delay. Where the stream
                # broke off (for a private show, say) that one is short, and it starts up to minutes before the end
                self.window.player.seekTime(max(0.0, self.edge() - DELAY))
                return None
        if self.snapshot:
            end = self.window.player.getTotalTime()
            if end > 0 and position >= end - SNAPSHOT_END:
                self.restart(position, False)
                return None
        else:
            self.hold(position)
        self.window.set("kodeck.atedge", "1" if not self.snapshot and self.edge() - position < AT_EDGE else "")
        return position

    def hold(self, position):
        """At the end of what was recorded while the recording doesn't grow (its stream is away, and Tapedeck waits
        a while for it to come back), Kodi would wait for more and hang: playback pauses before, says why over the
        picture, and goes on once there is more. inputstream.adaptive keeps asking for the playlist while paused, so the
        service sees it grow. A playlist that has its end ends playback as usual."""
        end = self.length()
        if not end:
            return
        if self.held:
            if self.history_id in self.proxy.ended or end - position > HOLD_BEFORE + 5:
                self.held = False
                self.window.set("kodeck.held", "")
                if self.paused_here and xbmc.getCondVisibility("Player.Paused"):
                    kodi.play_pause()
                self.paused_here = False
                self.window.held_changed(False)
            return
        # Tapedeck may say so from the start; else the playlist shows it after a while
        state = items.live_state(self.window.entry) or {}
        away = not state.get("capturing", True) or self.proxy.stalled(self.history_id, STALLED_AFTER)
        if end - position <= HOLD_BEFORE and away:
            self.held = True
            self.window.set("kodeck.held", "1")
            self.paused_here = not xbmc.getCondVisibility("Player.Paused")
            if self.paused_here:
                kodi.play_pause()
            # the player says why over the picture for as long as it waits (see osd.Osd.held_changed)
            self.window.held_changed(True)
            self.window.show_osd()

    def go_live(self):
        self.settled = True
        if self.snapshot:
            self.restart(None, False)
        else:
            self.window.player.seekTime(max(0.0, self.edge() - LIVE_AT))
