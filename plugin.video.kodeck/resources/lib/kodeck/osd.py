"""Kodeck's own player controls: the recording's status, a timeline with the chat's activity, chapters, highlights and
bookmarks, seeking with previews, buttons, and the chat. Two looks share them, each a window of its own that shows the
video itself (a videowindow) in place of Kodi's fullscreen video, whose skin would draw its own bar over them while
paused: `Osd`, the video over the whole screen with the chat as a panel when it is on, and theater mode (`Theater`),
the video at the left and the chat in a column of its own at the right, as in Tapedeck's theater mode. In both,
nothing covers the picture but the controls, and those only when wanted.

The service opens them when a recording Kodeck started plays (see progress.py) and closes them when playback stops.
Kodi still handles the keys it handles everywhere while something plays (Play/Pause, Play, Stop, volume, subtitles):
the controls only show what they did.

Three threads meet here: Kodi's, which brings keys and clicks (onAction, onClick); the ticker (`run`), which shows
where playback is four times a second; and a worker for what asks Tapedeck (the chat, the heatmap, bookmarks), so
that neither of the others waits for the network. A running recording's own steps are in live.py, the chat's view in
chatview.py."""

import functools
import os
import threading
import time
import traceback

import xbmc
import xbmcgui

from . import api, files, items, kodi, pickers, stills, timeline
from . import layout as L
from .chatview import Chat
from .live import Live
from .seeking import FORGET_SEEK, JUMP, JUMP_SETTLES, Seeking
from .sheets import Sheets
from .worker import Worker

# Kodi's action ids
LEFT, RIGHT, UP, DOWN = 1, 2, 3, 4
CLOSE = kodi.BACK
SHOW_INFO, SHOW_OSD, CONTEXT_MENU = 11, 24, 117
STEP_FORWARD, STEP_BACK, BIG_STEP_FORWARD, BIG_STEP_BACK = 20, 21, 22, 23
CHAPTER_FORWARD, CHAPTER_BACK = 97, 98  # chapter or big step
PLAYER_KEYS = (12, 13, 68, 79, 229)  # pause, stop, osd play/pause, play, play/pause: Kodi does them

HIDE_AFTER = 4.0
PEEK = 2.5  # how long the controls show after a jump made without them
TICK = 0.25
LIVE_REFRESH = 60
HELD_REFRESH = 10  # how often the recording's state is read while playback waits for its stream
PROXY = None  # what serves running recordings' playlists (localserver.Proxy), which know where their parts begin
AWAY = 1.0  # seconds another window is in front before the player stops (or comes back over Kodi's video)
FULLSCREEN_VIDEO = 12005

# Kodi's own dialogs for what plays, as its fullscreen video opens them
SETTINGS = (("osdvideosettings", 30527), ("osdaudiosettings", 30528), ("osdsubtitlesettings", 30510))


def until_the_end(handler):
    """For what a key or a click does: as playback ends, Kodi has no place in the video to tell or to go to any more, and
    raises. The window closes with it."""
    @functools.wraps(handler)
    def handled(self, *args):
        try:
            handler(self, *args)
        except RuntimeError:
            if self.player.isPlayingVideo():
                raise
    return handled


class Controls(Seeking):
    """What both looks do; a subclass says which window it is and where its parts are."""

    client = None
    entry = None  # the recording's `/history/{id}`
    ready = False
    sheets = worker = chat = None
    timeline_path = still = None
    theater = False
    frame = L.OVERLAY
    switch = False  # closed to change to the other look
    reopen = False  # closed as Kodi showed its own fullscreen video: to come back over it
    start_at = None  # where a running recording goes once it plays: its live playlist starts where it is now
    snapshot = False  # a running recording played as it was when it started, to reach its earlier parts
    heat = None  # the recording's heatmap, where it was fetched already
    has_chat = True  # whether the recording has a chat; without one, neither the chat nor theater mode

    def __init__(self, *args, **kwargs):
        super().__init__()  # Kodi took the arguments as it made the window
        self.stopped = threading.Event()  # playback may stop before Kodi has opened the window

    def onInit(self):
        if self.ready:
            return
        self.ready = True
        self.player = xbmc.Player()
        self.values = {}
        self.bookmarks = []
        self.length = 0.0
        self.osd, self.hide_at, self.paused = False, 0.0, False
        self.glimpsed = False  # whether the controls show for a moment only, after a jump made without them
        self.jumped_to, self.jumped_at = 0.0, -JUMP_SETTLES
        self.seeking, self.presses, self.last_press = None, 0, 0.0
        self.accelerate = kodi.setting_bool("seek_accelerate")
        self.preview_sheet = self.preview_frame = None
        self.chat_on = self.has_chat and (self.theater or kodi.setting_bool("osd_chat"))
        self.chat = Chat(self)
        self.timeline_path, self.drawn = None, 0
        self.drawn_length = 0.0  # the length the timeline's picture was drawn for
        self.draw_lock = threading.Lock()  # the ticker and the worker both draw the timeline
        self.errors = kodi.Errors("Player")
        self.idle = 0.0
        self.window_id = xbmcgui.getCurrentWindowId()  # this window, active as it opens
        self.away = 0.0
        self.still = None  # the grey frame shown while playback waits for the stream (see held_changed)
        self.fresh = self.heat is not None  # whether entry and heatmap came just now: not asked for again at once
        self.live = items.is_live(self.entry)  # still recording: says the badge, and it is read again every minute
        try:
            playing = self.player.getPlayingFile()
        except RuntimeError:
            playing = ""
        # a running recording through the service's playlists (with inputstream.adaptive) has steps of its own; one
        # through Kodi's HLS reader can't seek at all. It stays so when the recording ends while it plays.
        proxied = any(name % self.entry["id"] in playing for name in ("/live/%d.m3u8", "/snapshot/%d.m3u8"))
        self.running = Live(self, PROXY, self.snapshot, self.start_at) if proxied and PROXY is not None else None
        self.pictures = kodi.pictures()
        self.sheets = Sheets(os.path.join(kodi.temp_dir(), "osd-previews"))
        self.sheets.start()
        self.worker = Worker(self.job_failed)
        self.worker.start()
        self.show_entry()
        self.fill_buttons()
        self.set("kodeck.chat", "1" if self.chat_on else "")
        self.setFocusId(L.OSD_SEEKBAR)
        self.loaded_at = time.monotonic()
        self.worker.submit("extras", self.load_extras)
        threading.Thread(target=self.run, daemon=True).start()

    # -- what it shows

    def set(self, key, value):
        """Sets a window property, only when it changed: the ticker sets them four times a second."""
        if self.values.get(key, "") != value:
            self.values[key] = value
            self.setProperty(key, value)

    def show_entry(self):
        entry, now = self.entry, int(time.time())
        shown = items.describe(entry, kodi.t, now)
        self.show_channel()
        self.show_avatar(items.picture(self.client, entry.get("profile_image_url")))
        self.default_title = shown["title"]
        self.set("kodeck.title", shown["title"])
        self.set("kodeck.meta", items.meta_line(entry, now))
        self.set("kodeck.live", "true" if self.live else "")

    def show_channel(self):
        """The channel's name and service: again once Tapedeck's services are known."""
        login = self.entry.get("login")
        self.set("kodeck.mark", kodi.service_mark(login))
        self.set("kodeck.channel", kodi.channel_text(login, items.channel_name(self.entry)))

    def show_avatar(self, address):
        picture = self.pictures.here(self.client, address) if address else ""
        if picture is None:
            self.worker.submit("avatar", lambda: self.set("kodeck.avatar",
                                                          self.pictures.fetch(self.client, address) or ""))
        else:
            self.set("kodeck.avatar", picture)

    def fill_buttons(self):
        self.buttons = {}
        listed = []
        for name, string_id in L.osd_buttons(self.theater, self.live):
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
        self.glimpsed = False
        if on:
            self.hide_at = max(self.hide_at, time.monotonic() + secs) if self.osd else time.monotonic() + secs
        if on == self.osd:
            return
        self.osd = on
        self.set("kodeck.osd", "1" if on else "")
        if not on:
            self.end_seek(False)
            self.setFocusId(L.OSD_SEEKBAR)

    def glimpse(self):
        """Shows the controls after a jump: made without them, for a moment only."""
        glimpsed = not self.osd or self.glimpsed
        self.show_osd(True, PEEK if glimpsed else HIDE_AFTER)
        self.glimpsed = glimpsed

    def draw_timeline(self):
        if self.length <= 0 or self.stopped.is_set():
            return
        with self.draw_lock:
            self.drawn_length = self.length
            picture = timeline.timeline_png(self.frame.width, L.OSD_HEAT, L.OSD_TRACK, L.OSD_MARKS, self.length,
                                            self.entry, self.heat, self.bookmarks)
            folder = kodi.temp_dir()
            # a new name each time, as Kodi keeps a picture it loaded by its path
            self.drawn += 1
            path = os.path.join(folder, "timeline-%d-%d.png" % (self.entry["id"], self.drawn))
            try:
                files.write(path, picture)
            except OSError as e:
                kodi.log("The timeline's picture: %s" % e, xbmc.LOGWARNING)
                return
            self.set("kodeck.timeline", path)
            if self.timeline_path:
                try:
                    os.remove(self.timeline_path)
                except OSError:
                    pass
            self.timeline_path = path

    # -- the ticker

    def run(self):
        monitor = xbmc.Monitor()
        while not self.stopped.is_set() and not monitor.abortRequested():
            try:
                self.tick()
            except RuntimeError as e:
                # Kodi's calls fail while playback starts or ends
                kodi.log("Player: %s" % e, xbmc.LOGDEBUG)
            except Exception:  # whatever went wrong in one tick: the next still shows where playback is
                self.errors.note()
            self.stopped.wait(TICK)

    def job_failed(self, key, error):
        self.errors.note("%s: %s" % (key, "".join(traceback.format_exception(type(error), error, error.__traceback__))))

    def load_extras(self):
        """The heatmap and bookmarks, and for a running recording what came since: chapters, gaps, viewers. On the
        worker."""
        history_id = self.entry["id"]
        fresh, self.fresh = self.fresh, False
        kodi.learn_services(self.client)
        self.show_channel()
        try:
            if self.live and not fresh:
                self.entry = self.client.get("/history/%d" % history_id)
                self.live = items.is_live(self.entry)
                self.set("kodeck.live", "true" if self.live else "")
            if not fresh:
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
        if self.running is not None or self.live:
            total = max(position + 1.0, self.recorded())
        else:
            total = self.player.getTotalTime()
        if total > 0:
            self.length = total
            # its picture is drawn anew only once a running recording's length shows in it
            if not self.drawn_length or abs(total - self.drawn_length) >= max(2.0, min(30.0, self.drawn_length / 50)):
                self.draw_timeline()
        held = self.running is not None and self.running.held
        if self.live and time.monotonic() - self.loaded_at >= (HELD_REFRESH if held else LIVE_REFRESH):
            self.loaded_at = time.monotonic()
            self.worker.submit("extras", self.load_extras)
        if held:
            self.show_held()
        if self.running is not None:
            position = self.running.follow(position)
            if position is None:
                return
        self.show_position(position)
        paused = xbmc.getCondVisibility("Player.Paused")
        if paused != self.paused:
            self.paused = paused
            self.buttons["playpause"].setArt({"icon": "kodeck-osd-%s.png" % ("play" if paused else "pause")})
            self.buttons["playpause"].setLabel(kodi.t(30500 if paused else 30501))
            self.show_osd()
        if self.seeking is not None and not self.paused and time.monotonic() - self.last_press >= FORGET_SEEK:
            self.end_seek(False)  # nobody pressed OK: the controls don't stay over the picture for it
        if self.osd and not self.paused and self.seeking is None and time.monotonic() >= self.hide_at:
            self.show_osd(False)
        if self.chat_on:
            self.chat.show(position)
        if self.seeking is not None:
            self.show_preview()

    def recorded(self):
        """How far a running recording goes so far, in seconds of the video: the service's playlist knows (see
        live.py), else Tapedeck."""
        known = self.running.length() if self.running is not None else None
        return known or float(items.video_seconds(self.entry, int(time.time())))

    def held_changed(self, held):
        """Playback waits for the stream (see live.Live.hold), or goes on: over the picture, the frame it stopped at
        in grey and a message with Tapedeck's state of the recording (a private show, reconnecting and for how long),
        which stays for as long as it waits; the state is read again every HELD_REFRESH seconds."""
        if held:
            self.show_held()
            self.loaded_at = time.monotonic() - LIVE_REFRESH  # its state now, not in a minute
            self.worker.submit("still", self.take_still)
        else:
            self.set("kodeck.heldstill", "")
            self.drop_still()

    def show_held(self):
        state = kodi.state_text(self.entry, int(time.time()))
        self.set("kodeck.heldstate", state or kodi.t(30525))
        self.set("kodeck.heldwarn", "1" if state else "")

    def take_still(self):
        """The frame on screen, in grey; on the worker. Where Kodi gives none, the message is over the dimmed video."""
        path = stills.capture(kodi.temp_dir(), "held-%d" % self.entry["id"])
        if path is None:
            kodi.log("No frame of %d to show while it waits" % self.entry["id"], xbmc.LOGINFO)
            return
        if self.running is None or not self.running.held:
            # it went on meanwhile
            os.remove(path)
            return
        self.drop_still()
        self.still = path
        self.set("kodeck.heldstill", path)

    def drop_still(self):
        path, self.still = self.still, None
        if path:
            try:
                os.remove(path)
            except OSError:
                pass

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
            kodi.stop()
        self.close()
        return True

    def show_position(self, position):
        length = self.length or 1.0
        self.getControl(L.OSD_PROGRESS).setPercent(100.0 * position / length)
        self.set("kodeck.at.knob", L.spot(self.frame.at(position / length) - self.frame.x))
        self.set("kodeck.position", items.length_text(position))
        if self.live:
            self.set("kodeck.remaining", items.length_text(length))
            self.set("kodeck.ends", "")
        else:
            left = max(0.0, length - position)
            self.set("kodeck.remaining", "-" + items.length_text(left))
            # in Kodi's words, as its clock stands right above: with 12 hours or 24
            ends = xbmc.getInfoLabel("Player.FinishTime")
            self.set("kodeck.ends", kodi.t(30515) % ends if ends else "")
        title = timeline.span_at(self.entry.get("titles"), position)
        self.set("kodeck.title", items.plain((title or {}).get("title")) or self.default_title)
        chapter = timeline.span_at(self.entry.get("chapters"), position)
        self.set("kodeck.chapter", items.plain((chapter or {}).get("title")))
        stats = []
        viewers = timeline.viewers_at(self.entry.get("viewers"), self.entry.get("gaps"), position)
        if viewers:
            stats.append(kodi.t(30513) % viewers)
        rate = timeline.chat_rate(self.heat, position)
        if rate:
            stats.append(kodi.t(30514) % rate)
        self.set("kodeck.stats", " · ".join(stats))

    # -- the chat (chatview.py shows it)

    def toggle_chat(self):
        if self.theater:
            return
        self.chat_on = not self.chat_on
        kodi.set_setting("osd_chat", "true" if self.chat_on else "false")
        self.set("kodeck.chat", "1" if self.chat_on else "")
        self.chat.redraw()

    # -- keys and buttons

    @until_the_end
    def onAction(self, action):
        action_id = action.getId()
        if action_id in PLAYER_KEYS:
            if self.running is not None:
                self.running.paused_here = False  # the viewer took over while the stream was away
            self.show_osd()
            return
        if action_id in (CHAPTER_FORWARD, BIG_STEP_FORWARD):
            self.chapters(1)
            return
        if action_id in (CHAPTER_BACK, BIG_STEP_BACK):
            self.chapters(-1)
            return
        if action_id in (LEFT, STEP_BACK, RIGHT, STEP_FORWARD) and (not self.osd or self.glimpsed):
            self.jump(JUMP if action_id in (RIGHT, STEP_FORWARD) else -JUMP)
            return
        if not self.osd:
            if action_id in CLOSE:
                kodi.stop()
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

    @until_the_end
    def onClick(self, control_id):
        if control_id == L.OSD_SEEKBAR:
            if not self.osd:
                self.show_osd()
            elif self.seeking is not None:
                self.end_seek(True)
            else:
                self.press("playpause")
        elif control_id == L.OSD_BUTTONS:
            self.show_osd()
            self.press(list(self.buttons)[max(0, kodi.selected(L.OSD_BUTTONS))])

    def press(self, name):
        if name == "playpause":
            if self.running is not None:
                self.running.paused_here = False
            kodi.play_pause()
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
            kodi.stop()

    def open_settings(self):
        """Kodi's own settings of what plays: video (scaling, deinterlacing, view mode, picture), audio, subtitles.
        They open over these windows as over Kodi's fullscreen video; Back brings the player back."""
        chosen = pickers.pick(kodi.t(30526), [(kodi.t(string_id), "") for _, string_id in SETTINGS])
        if chosen >= 0:
            xbmc.executebuiltin("ActivateWindow(%s)" % SETTINGS[chosen][0])

    def choose_moment(self):
        found = timeline.moments(self.entry, self.heat, self.bookmarks)
        if not found:
            kodi.notify(kodi.t(30522))
            return
        options = []
        for secs, kind, text in found:
            if kind == "chapter":
                text = kodi.t(30519) % items.plain(text)
            elif kind == "highlight":
                text = kodi.t(30520) % ("%.1f" % text)
            else:
                text = kodi.t(30521) % items.plain(text) if text else kodi.t(30508)
            options.append((text, items.length_text(secs)))
        position = self.player.getTime()
        preselect = max([i for i, m in enumerate(found) if m[0] <= position] or [0])
        chosen = pickers.pick(kodi.t(30512), options, preselect)
        if chosen >= 0:
            self.seek(found[chosen][0])

    def add_bookmark(self):
        position = round(self.player.getTime(), 1)
        self.worker.submit("bookmark", lambda: self.save_bookmark(position))

    def save_bookmark(self, position):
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
        for part in (self.sheets, self.worker, self.chat):
            if part is not None:
                part.stop()
        if self.timeline_path:
            try:
                os.remove(self.timeline_path)
            except OSError:
                pass
        self.drop_still()


def has_chat(heat):
    """Whether a recording has a chat, as Tapedeck tells: some of its heatmap counts a message."""
    return any((heat or {}).get("counts") or [])


class Osd(Controls, xbmcgui.WindowXML):
    XML = "script-kodeck-osd.xml"


class Theater(Controls, xbmcgui.WindowXML):
    XML = "script-kodeck-theater.xml"
    theater = True
    frame = L.THEATER
