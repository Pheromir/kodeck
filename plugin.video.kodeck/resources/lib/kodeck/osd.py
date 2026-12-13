"""Kodeck's own player controls: the recording's status, a timeline with the chat's activity, chapters, highlights and
bookmarks, seeking with previews, buttons, and the chat. Two looks share them, each a window of its own that shows the
video itself (a videowindow) in place of Kodi's fullscreen video, whose skin would draw its own bar over them while
paused: `Osd`, the video over the whole screen with the chat as a panel when it is on, and theater mode (`Theater`),
the video at the left and the chat in a column of its own at the right, as in Tapedeck's theater mode. In both,
nothing covers the picture but the controls, and those only when wanted.

The service opens them when a recording Kodeck started plays (see progress.py) and closes them when playback stops.
Kodi still handles the keys it handles everywhere while something plays (Play/Pause, Play, Stop, volume, subtitles):
the controls only show what they did."""

import os
import threading
import time

import xbmc
import xbmcgui

from . import api, items, kodi, playback, timeline
from . import layout as L
from .sheets import Sheets

# Kodi's action ids
LEFT, RIGHT, UP, DOWN = 1, 2, 3, 4
CLOSE = (10, 92)  # previous menu, back
SHOW_INFO, SHOW_OSD, CONTEXT_MENU = 11, 24, 117
STEP_FORWARD, STEP_BACK, BIG_STEP_FORWARD, BIG_STEP_BACK = 20, 21, 22, 23
CHAPTER_FORWARD, CHAPTER_BACK = 97, 98  # chapter or big step
PLAYER_KEYS = (12, 13, 68, 79, 229)  # pause, stop, osd play/pause, play, play/pause: Kodi does them

JUMP = 10
HIDE_AFTER = 4.0
PEEK = 2.5  # how long the controls show after a jump made without them
TICK = 0.25
LIVE_REFRESH = 60
START_AFTER = 3.0  # seconds of playback before a running recording goes to the place chosen to start from
AT_EDGE = 30  # seconds from where a running recording is now that count as live
HOLD_BEFORE = 6  # seconds before the end of what was recorded where the player pauses while the recording doesn't grow
STALLED_AFTER = 20  # seconds without a new segment after which a running recording counts as not growing
PROXY = None  # the service's playlists for running recordings (liveproxy.Proxy), which know where their parts begin
AWAY = 1.0  # seconds another window is in front before the player stops (or comes back over Kodi's video)
FULLSCREEN_VIDEO = 12005
SEEK_PRESS_GAP = 0.7  # presses closer than this count as one held key, which seeks further
CHAT_SHOWN = 40

BUTTONS = (
    ("playpause", 30501), ("live", 30524), ("back", 30502), ("forward", 30503), ("previous", 30504), ("next", 30505),
    ("highlight", 30507), ("moments", 30512), ("bookmark", 30508), ("chat", 30509), ("theater", 30523),
    ("subtitles", 30510), ("settings", 30526), ("stop", 30511),
)
# Kodi's own dialogs for what plays, as its fullscreen video opens them
SETTINGS = (("osdvideosettings", 30527), ("osdaudiosettings", 30528), ("osdsubtitlesettings", 30510))


class Controls:
    """What both looks do; a subclass says which window it is and where its parts are."""

    client = None
    entry = None  # the recording's `/history/{id}`
    ready = False
    theater = False
    frame = L.OVERLAY
    switch = False  # closed to change to the other look
    reopen = False  # closed as Kodi showed its own fullscreen video: to come back over it
    start_at = None  # where a running recording goes once it plays: its live playlist starts where it is now
    snapshot = False  # a running recording played as it was when it started, to reach its earlier parts
    has_chat = True  # whether the recording has a chat; without one, neither the chat nor theater mode

    def onInit(self):
        if self.ready:
            return
        self.ready = True
        self.player = xbmc.Player()
        self.stopped = threading.Event()
        self.values = {}
        self.heat, self.bookmarks = None, []
        self.length = 0.0
        self.osd, self.hide_at, self.paused = False, 0.0, False
        self.seeking, self.presses, self.last_press = None, 0, 0.0
        self.accelerate = kodi.setting_bool("seek_accelerate")
        self.preview_sheet = self.preview_frame = None
        self.chat_on = self.has_chat and (self.theater or kodi.setting_bool("osd_chat"))
        self.feed = timeline.ChatFeed(self.fetch_chat)
        self.chat_failed = False
        self.chat_key = None
        self.timeline_path, self.drawn = None, 0
        self.loaded_at = 0.0
        self.idle = 0.0
        self.window_id = xbmcgui.getCurrentWindowId()  # this window, active as it opens
        self.opened_at = time.monotonic()
        self.restarting = False
        self.held = False
        try:
            # a running recording through the service's playlists (with inputstream.adaptive), not Kodi's HLS reader
            playing = self.player.getPlayingFile()
        except RuntimeError:
            playing = ""
        self.proxied = "/live/%d.m3u8" % self.entry["id"] in playing or "/snapshot/%d.m3u8" % self.entry["id"] in playing
        self.away = 0.0
        self.live = items.is_live(self.entry)
        self.sheets = Sheets(os.path.join(kodi.temp_dir(), "osd-previews"))
        self.sheets.start()
        self.show_entry()
        self.fill_buttons()
        self.set("kodeck.chat", "1" if self.chat_on else "")
        self.setFocusId(L.OSD_SEEKBAR)
        threading.Thread(target=self.run, daemon=True).start()

    # -- what it shows

    def set(self, key, value):
        """Sets a window property, only when it changed: the ticker sets them four times a second."""
        if self.values.get(key) != value:
            self.values[key] = value
            self.setProperty(key, value)

    def show_entry(self):
        entry, now = self.entry, int(time.time())
        shown = items.describe(entry, kodi.t, now)
        self.set("kodeck.channel", shown["channel"])
        self.set("kodeck.avatar", items.picture(self.client, entry.get("profile_image_url")) or "")
        self.default_title = shown["title"]
        self.set("kodeck.title", shown["title"])
        self.set("kodeck.meta", items.meta_line(entry, now))
        self.set("kodeck.live", "true" if self.live else "")

    def fill_buttons(self):
        self.buttons = {}
        listed = []
        for name, string_id in buttons(self.theater, self.live):
            item = xbmcgui.ListItem(kodi.t(string_id), offscreen=True)
            icon = {"playpause": "kodeck-osd-pause.png", "live": "kodeck-icon-live.png",
                    "settings": "kodeck-icon-settings.png"}.get(name)
            item.setArt({"icon": icon or "kodeck-osd-%s.png" % name})
            item.setProperty("action", name)
            if name in ("chat", "theater") and not self.has_chat:
                item.setProperty("off", "true")
            self.buttons[name] = item
            listed.append(item)
        self.getControl(L.OSD_BUTTONS).addItems(listed)

    def show_osd(self, on=True, secs=HIDE_AFTER):
        if on:
            self.hide_at = max(self.hide_at, time.monotonic() + secs) if self.osd else time.monotonic() + secs
        if on == self.osd:
            return
        self.osd = on
        self.set("kodeck.osd", "1" if on else "")
        if not on:
            self.end_seek(False)
            self.setFocusId(L.OSD_SEEKBAR)

    def draw_timeline(self):
        if self.length <= 0:
            return
        picture = timeline.timeline_png(self.frame.width, L.OSD_HEAT, L.OSD_TRACK, L.OSD_MARKS, self.length, self.entry,
                                        self.heat, self.bookmarks)
        folder = kodi.temp_dir()
        os.makedirs(folder, exist_ok=True)
        # a new name each time, as Kodi keeps a picture it loaded by its path
        self.drawn += 1
        path = os.path.join(folder, "timeline-%d-%d.png" % (self.entry["id"], self.drawn))
        with open(path, "wb") as f:
            f.write(picture)
        self.getControl(L.OSD_TIMELINE).setImage(path, False)
        if self.timeline_path:
            try:
                os.remove(self.timeline_path)
            except OSError:
                pass
        self.timeline_path = path

    # -- the ticker

    def run(self):
        monitor = xbmc.Monitor()
        self.load_extras()
        while not self.stopped.is_set() and not monitor.abortRequested():
            try:
                self.tick()
            except (RuntimeError, ValueError, ZeroDivisionError) as e:
                # Kodi's calls fail while playback starts or ends
                kodi.log("OSD: %s" % e, xbmc.LOGDEBUG)
            self.stopped.wait(TICK)

    def load_extras(self):
        """The heatmap and bookmarks, and for a running recording what came since: chapters, gaps, viewers."""
        self.loaded_at = time.monotonic()
        history_id = self.entry["id"]
        try:
            if self.live:
                self.entry = self.client.get("/history/%d" % history_id)
                self.live = items.is_live(self.entry)
                self.set("kodeck.live", "true" if self.live else "")
            self.heat = self.client.get("/history/%d/heatmap" % history_id)
            if not self.has_chat and has_chat(self.heat):
                # a running recording's chat began
                self.has_chat = True
                for name in ("chat", "theater"):
                    self.buttons[name].setProperty("off", "")
        except (api.ApiError, api.Unreachable) as e:
            kodi.log("No heatmap for %d: %s" % (history_id, e), xbmc.LOGWARNING)
        try:
            self.bookmarks = self.client.get("/history/%d/bookmarks" % history_id) or []
        except (api.ApiError, api.Unreachable) as e:
            kodi.log("No bookmarks for %d: %s" % (history_id, e), xbmc.LOGWARNING)
        self.draw_timeline()

    def tick(self):
        if not self.player.isPlayingVideo():
            self.idle += TICK
            if self.idle >= 3:
                self.close()
            return
        self.idle = 0.0
        if self.left():
            return
        position = self.player.getTime()
        if self.live:
            # inputstream.adaptive misjudges the length of a running recording of several parts; the service's
            # playlist knows it, else Tapedeck's (which counts on while a stream is away)
            known = PROXY.length.get(self.entry["id"]) if self.proxied and PROXY is not None else None
            total = max(position + 1.0, known or float(items.video_seconds(self.entry, int(time.time()))))
        else:
            total = self.player.getTotalTime()
        if total > 0 and abs(total - self.length) >= (30 if self.length else 0.5):
            self.length = total
            self.draw_timeline()
        if self.live and time.monotonic() - self.loaded_at >= LIVE_REFRESH:
            self.load_extras()
        if self.live and self.proxied:
            position = self.follow(position)
            if position is None:
                return
        self.show_position(position)
        paused = xbmc.getCondVisibility("Player.Paused")
        if paused != self.paused:
            self.paused = paused
            self.buttons["playpause"].setArt({"icon": "kodeck-osd-%s.png" % ("play" if paused else "pause")})
            self.buttons["playpause"].setLabel(kodi.t(30500 if paused else 30501))
            self.show_osd()
        if self.osd and not self.paused and self.seeking is None and time.monotonic() >= self.hide_at:
            self.show_osd(False)
        if self.chat_on:
            self.show_chat(position)
        if self.seeking is not None:
            self.show_preview()

    def left(self):
        """Whether another window came in front of this one: Home (which Kodi switches to without asking the window)
        stops playback, as Back does, rather than leave it running behind Kodi's menus; Kodi's own fullscreen video
        (its fullscreen key) brings these controls back over it."""
        current = xbmcgui.getCurrentWindowId()
        if current == self.window_id:
            self.away = 0.0
            return False
        self.away += TICK
        if self.away < AWAY:
            return False
        if current == FULLSCREEN_VIDEO:
            self.reopen = True
        else:
            kodi.log("Window %d came in front of the player: stopping" % current)
            self.player.stop()
        self.close()
        return True

    def show_position(self, position):
        length = self.length or 1.0
        self.getControl(L.OSD_PROGRESS).setPercent(100.0 * position / length)
        knob = self.frame.at(position / length) - L.OSD_KNOB_SIZE // 2
        if self.values.get("knob") != knob:
            self.values["knob"] = knob
            self.getControl(L.OSD_KNOB).setPosition(knob, self.frame.track_y + (L.OSD_TRACK - L.OSD_KNOB_SIZE) // 2)
            ring = (L.OSD_KNOB_RING_SIZE - L.OSD_KNOB_SIZE) // 2
            self.getControl(L.OSD_KNOB_RING).setPosition(
                knob - ring, self.frame.track_y + (L.OSD_TRACK - L.OSD_KNOB_SIZE) // 2 - ring)
        self.set("kodeck.position", items.length_text(position))
        if self.live:
            self.set("kodeck.remaining", items.length_text(length))
            self.set("kodeck.ends", "")
        else:
            left = max(0.0, length - position)
            self.set("kodeck.remaining", "-" + items.length_text(left))
            self.set("kodeck.ends", kodi.t(30515) % time.strftime("%H:%M", time.localtime(time.time() + left)))
        title = timeline.span_at(self.entry.get("titles"), position)
        self.set("kodeck.title", (title or {}).get("title") or self.default_title)
        chapter = timeline.span_at(self.entry.get("chapters"), position)
        self.set("kodeck.chapter", (chapter or {}).get("title") or "")
        stats = []
        viewers = timeline.viewers_at(self.entry.get("viewers"), self.entry.get("gaps"), position)
        if viewers:
            stats.append(kodi.t(30513) % viewers)
        rate = timeline.chat_rate(self.heat, position)
        if rate:
            stats.append(kodi.t(30514) % rate)
        self.set("kodeck.stats", " · ".join(stats))

    # -- the chat

    def fetch_chat(self, start, end, earlier):
        params = {"from": "%.1f" % start, "to": "%.1f" % end, "earlier": earlier or None}
        return self.client.get("/history/%d/chat" % self.entry["id"], **params) or []

    def show_chat(self, position):
        if self.chat_failed:
            return
        try:
            self.feed.update(position)
        except (api.ApiError, api.Unreachable) as e:
            kodi.log("No chat for %d: %s" % (self.entry["id"], e), xbmc.LOGWARNING)
            self.chat_failed = True
            self.set("kodeck.chatnote", kodi.t(30518))
            return
        shown = self.feed.shown(position, CHAT_SHOWN)
        key = (len(shown),) + tuple((m["at"], m.get("user")) for m in shown[-1:] + shown[:1])
        if key == self.chat_key:
            return
        self.chat_key = key
        # whole messages only, the newest at the bottom, as many as fit
        lines = []
        for message in reversed(shown):
            more = timeline.chat_lines(message, self.frame.chat_width)
            if lines and len(lines) + len(more) > self.frame.chat_lines:
                break
            lines = more + lines
        listed = [xbmcgui.ListItem(line, offscreen=True) for line in lines[-self.frame.chat_lines:]]
        control = self.getControl(L.OSD_CHAT)
        control.reset()
        control.addItems(listed)
        if listed:
            control.selectItem(len(listed) - 1)
        self.set("kodeck.chatnote", "" if listed else kodi.t(30517))

    def toggle_chat(self):
        if self.theater:
            return
        self.chat_on = not self.chat_on
        kodi.set_setting("osd_chat", "true" if self.chat_on else "false")
        self.set("kodeck.chat", "1" if self.chat_on else "")
        self.chat_key = None

    # -- seeking

    def seek(self, secs):
        if self.length > 0:
            secs = min(secs, self.length - 2)
        secs = max(0.0, secs)
        if self.live and self.proxied and PROXY is not None and not self.restarting:
            # the live playlist reaches only its last part, the snapshot only what there was when it began
            last_part = PROXY.last_part.get(self.entry["id"], 0.0)
            if not self.snapshot and secs < last_part - 1:
                self.restart(secs, True)
                return
            if self.snapshot and secs > self.player.getTotalTime() - 20:
                self.restart(secs, False)
                return
        self.player.seekTime(secs)

    def restart(self, secs, snapshot):
        """Plays the running recording anew, live (from `secs`, or where it is now) or as a snapshot from `secs`;
        the service then opens the controls over it again."""
        self.restarting = True
        kodi.log("Running recording %d: %s from %s" % (self.entry["id"], "snapshot" if snapshot else "live", secs))
        playback.start(self.client, self.entry, secs, snapshot)

    def follow(self, position):
        """A running recording's own steps: going to where it should start, leaving a snapshot before it ends to go on
        live, and whether it is live now. The position, or None while it starts anew."""
        if self.restarting:
            return None
        if self.start_at is not None and time.monotonic() - self.opened_at >= START_AFTER:
            start_at, self.start_at = self.start_at, None
            self.seek(start_at)
            return None
        end = self.player.getTotalTime()
        if self.snapshot and end > 0 and position >= end - 20:
            self.restart(position, False)
            return None
        if not self.snapshot:
            self.hold(position)
        self.set("kodeck.atedge", "1" if not self.snapshot and end - position < AT_EDGE else "")
        return position

    def hold(self, position):
        """At the end of what was recorded while the recording doesn't grow (its stream is away, and Tapedeck waits
        a while for it to come back), Kodi would wait for more and hang: the player pauses before, says why, and goes
        on once there is more."""
        history_id = self.entry["id"]
        end = PROXY.length.get(history_id) if PROXY is not None else None
        if not end:
            return
        if self.held:
            if not PROXY.stalled(history_id, 0) or end - position > HOLD_BEFORE + 5:
                self.held = False
                self.set("kodeck.held", "")
                if xbmc.getCondVisibility("Player.Paused"):
                    self.player.pause()
            return
        if end - position <= HOLD_BEFORE and PROXY.stalled(history_id, STALLED_AFTER):
            self.held = True
            self.set("kodeck.held", "1")
            if not xbmc.getCondVisibility("Player.Paused"):
                self.player.pause()
            kodi.notify(kodi.t(30525))
            self.show_osd()

    def go_live(self):
        if self.snapshot:
            self.restart(None, False)
        else:
            self.player.seekTime(max(0.0, self.player.getTotalTime() - 8))
        self.show_osd(True, HIDE_AFTER if self.osd else PEEK)

    def jump(self, delta):
        self.seek(self.player.getTime() + delta)
        self.show_osd(True, HIDE_AFTER if self.osd else PEEK)

    def step(self, points, direction):
        target = timeline.step_to(points, self.player.getTime(), direction)
        if target is not None:
            self.seek(target)
        self.show_osd(True, HIDE_AFTER if self.osd else PEEK)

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
        self.getControl(L.OSD_CURSOR).setPosition(x - 2, frame.timeline_y - 8)
        left = max(frame.x, min(frame.x + frame.width - L.OSD_PREVIEW[0], x - L.OSD_PREVIEW[0] // 2))
        self.getControl(L.OSD_PREVIEW_GROUP).setPosition(left, frame.preview_y)
        self.set("kodeck.seeking", "1")
        self.set("kodeck.seektime", items.length_text(self.seeking))
        chapter = timeline.span_at(self.entry.get("chapters"), self.seeking)
        self.set("kodeck.seekchapter", (chapter or {}).get("title") or "")
        self.show_preview()

    def show_preview(self):
        sheets = self.entry.get("previews") or 0
        frame = int(self.seeking // items.FRAME_SECS)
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
        path = self.sheets.frame_path(self.entry, frame)
        if not path:
            return
        self.preview_frame = frame
        self.getControl(L.OSD_PREVIEW_IMAGE).setImage(path, False)
        self.set("kodeck.previewready", "1")

    def end_seek(self, apply):
        if self.seeking is not None and apply:
            self.seek(self.seeking)
        self.seeking = None
        self.preview_frame = None
        self.set("kodeck.seeking", "")
        self.set("kodeck.previewready", "")

    # -- keys and buttons

    def onAction(self, action):
        action_id = action.getId()
        if action_id in PLAYER_KEYS:
            self.show_osd()
            return
        if action_id in (CHAPTER_FORWARD, BIG_STEP_FORWARD):
            self.chapters(1)
            return
        if action_id in (CHAPTER_BACK, BIG_STEP_BACK):
            self.chapters(-1)
            return
        if not self.osd:
            if action_id in (LEFT, STEP_BACK):
                self.jump(-JUMP)
            elif action_id in (RIGHT, STEP_FORWARD):
                self.jump(JUMP)
            elif action_id in CLOSE:
                self.player.stop()
            elif action_id in (UP, DOWN, SHOW_INFO, SHOW_OSD, CONTEXT_MENU):
                self.show_osd()
                self.setFocusId(L.OSD_BUTTONS if action_id == DOWN else L.OSD_SEEKBAR)
            return
        self.show_osd()
        focus = self.getFocusId()
        if action_id in CLOSE:
            if self.seeking is not None:
                self.end_seek(False)
            else:
                self.show_osd(False)
        elif action_id in (SHOW_INFO, SHOW_OSD):
            self.show_osd(False)
        elif focus == L.OSD_SEEKBAR and action_id in (LEFT, STEP_BACK):
            self.move_seek(-1)
        elif focus == L.OSD_SEEKBAR and action_id in (RIGHT, STEP_FORWARD):
            self.move_seek(1)

    def onClick(self, control_id):
        if control_id == L.OSD_SEEKBAR:
            if not self.osd:
                self.show_osd()
            elif self.seeking is not None:
                self.end_seek(True)
            else:
                self.player.pause()
        elif control_id == L.OSD_BUTTONS:
            self.show_osd()
            self.press(self.getControl(L.OSD_BUTTONS).getSelectedItem().getProperty("action"))

    def press(self, name):
        if name == "playpause":
            self.player.pause()
        elif name == "live":
            self.go_live()
        elif name == "back":
            self.jump(-JUMP)
        elif name == "forward":
            self.jump(JUMP)
        elif name == "previous":
            self.chapters(-1)
        elif name == "next":
            self.chapters(1)
        elif name == "highlight":
            self.step([h["at"] for h in (self.heat or {}).get("highlights") or []], 1)
        elif name == "moments":
            self.choose_moment()
        elif name == "bookmark":
            self.add_bookmark()
        elif name in ("chat", "theater") and not self.has_chat:
            kodi.notify(kodi.t(30518))
        elif name == "chat":
            self.toggle_chat()
        elif name == "theater":
            self.switch = True
            self.close()
        elif name == "subtitles":
            self.player.showSubtitles(not xbmc.getCondVisibility("VideoPlayer.SubtitlesEnabled"))
        elif name == "settings":
            self.open_settings()
        elif name == "stop":
            self.player.stop()

    def open_settings(self):
        """Kodi's own settings of what plays: video (scaling, deinterlacing, view mode, picture), audio, subtitles.
        They open over these windows as over Kodi's fullscreen video; Back brings the player back."""
        chosen = xbmcgui.Dialog().select(kodi.t(30526), [kodi.t(string_id) for _, string_id in SETTINGS])
        if chosen >= 0:
            xbmc.executebuiltin("ActivateWindow(%s)" % SETTINGS[chosen][0])

    def choose_moment(self):
        found = timeline.moments(self.entry, self.heat, self.bookmarks)
        if not found:
            kodi.notify(kodi.t(30522))
            return
        labels = []
        for secs, kind, text in found:
            if kind == "chapter":
                text = kodi.t(30519) % text
            elif kind == "highlight":
                text = kodi.t(30520) % ("%.1f" % text)
            else:
                text = kodi.t(30521) % text if text else kodi.t(30508)
            labels.append("%s   %s" % (items.length_text(secs), text))
        position = self.player.getTime()
        preselect = max([i for i, m in enumerate(found) if m[0] <= position] or [0])
        chosen = xbmcgui.Dialog().select(kodi.t(30512), labels, preselect=preselect)
        if chosen >= 0:
            self.seek(found[chosen][0])

    def add_bookmark(self):
        position = round(self.player.getTime(), 1)
        try:
            self.client.post("/history/%d/bookmarks" % self.entry["id"], {"at": position, "note": ""})
            self.bookmarks = self.client.get("/history/%d/bookmarks" % self.entry["id"]) or []
        except (api.ApiError, api.Unreachable) as e:
            kodi.notify(kodi.explain(e), error=True)
            return
        self.draw_timeline()
        kodi.notify(kodi.t(30516) % items.length_text(position))

    def finish(self):
        self.stopped.set()
        if self.ready:
            self.sheets.stop()
        if self.timeline_path:
            try:
                os.remove(self.timeline_path)
            except OSError:
                pass


def has_chat(heat):
    """Whether a recording has a chat, as Tapedeck tells: some of its heatmap counts a message."""
    return any((heat or {}).get("counts") or [])


def buttons(theater, live=False):
    """Theater mode always has the chat; only a running recording has a live point to go to."""
    return [b for b in BUTTONS if not (theater and b[0] == "chat") and (live or b[0] != "live")]


class Osd(Controls, xbmcgui.WindowXML):
    XML = "script-kodeck-osd.xml"


class Theater(Controls, xbmcgui.WindowXML):
    XML = "script-kodeck-theater.xml"
    theater = True
    frame = L.THEATER


class Session(threading.Thread):
    """Shows the controls over one recording's playback, from when Kodi shows the video until playback stops."""

    WAIT_FOR_VIDEO = 10  # seconds
    ASK_FOR_VIDEO = 2

    def __init__(self, history_id, start_at=None, snapshot=False):
        super().__init__(daemon=True)
        self.history_id = history_id
        self.start_at, self.snapshot = start_at, snapshot
        self.cancelled = threading.Event()
        self.dialog = None

    def run(self):
        client = kodi.client()
        try:
            entry = client.get("/history/%d" % self.history_id)
        except (api.ApiError, api.Unreachable) as e:
            kodi.log("No controls for %d: %s" % (self.history_id, e), xbmc.LOGWARNING)
            return
        # Kodi turns to its fullscreen video a moment after playback starts; a window opened before would be replaced
        # by it
        if not self.wait_for_video():
            return
        try:
            chat = has_chat(client.get("/history/%d/heatmap" % self.history_id))
        except (api.ApiError, api.Unreachable):
            chat = False
        # theater mode is for the chat: without one, the video over the whole screen (the setting stays)
        theater = chat and kodi.setting_bool("theater")
        while not self.cancelled.is_set():
            look = Theater if theater else Osd
            self.dialog = look(look.XML, kodi.PATH, "default", "1080i")
            self.dialog.client, self.dialog.entry, self.dialog.has_chat = client, entry, chat
            self.dialog.start_at, self.dialog.snapshot, self.start_at = self.start_at, self.snapshot, None
            if self.cancelled.is_set():
                return
            self.dialog.doModal()
            self.dialog.finish()
            switch, reopen, chat = self.dialog.switch, self.dialog.reopen, self.dialog.has_chat
            self.dialog = None
            if not (switch or reopen) or not xbmc.Player().isPlayingVideo():
                return
            if switch:
                theater = not theater
                kodi.set_setting("theater", "true" if theater else "false")

    def wait_for_video(self):
        waited, asked = 0.0, False
        while not xbmc.getCondVisibility("Window.IsActive(fullscreenvideo)"):
            if self.cancelled.wait(0.1):
                return False
            waited += 0.1
            if not asked and waited >= self.ASK_FOR_VIDEO and xbmc.Player().isPlayingVideo():
                # a recording started anew from the player (going back to an earlier part, or live) plays behind
                # the menus Kodi went back to: Kodi turns to its fullscreen video only for a start from a menu
                xbmc.executebuiltin("ActivateWindow(fullscreenvideo)")
                asked = True
            if waited >= self.WAIT_FOR_VIDEO:
                return False
        return not self.cancelled.is_set()

    def close(self):
        self.cancelled.set()
        dialog = self.dialog
        if dialog is not None:
            dialog.close()
