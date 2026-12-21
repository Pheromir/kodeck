"""The detail page of one recording: what it is, and where to start playing it."""

import time

import xbmc
import xbmcgui

from . import api, items, kodi, timeline

RESUME, FROM_START, MARK_WATCHED, MARK_UNWATCHED, CHAPTERS, PROGRESS = 60, 61, 62, 63, 70, 80
SHOWN_AFTER = 0.5  # how long a button just shown may take to become visible, so that it can take the focus
TITLE, PLOT, LONG_TITLE = 81, 82, 83
TITLE_WIDTH = 1080
# the room the page has for them, and the font each is drawn in
BOXES = ((TITLE, 150, "font45_title"), (LONG_TITLE, 150, "font30_title"), (PLOT, 124, "font12"))
FILLED = 0.9  # how much of a line words fill, when guessing how many lines a title takes
PLAY_ACTIONS = (79, 229)  # the remote's Play and Play/Pause
CLOSE_ACTIONS = (xbmcgui.ACTION_PREVIOUS_MENU, xbmcgui.ACTION_NAV_BACK)


class Detail(xbmcgui.WindowXMLDialog):
    client = None
    entry = None
    pictures = None  # the window's (see pictures.py)
    start = None  # where to play from once closed: seconds, 0 for the beginning; None: don't play
    changed = False  # whether the viewer marked it watched or not, which the window's lists then show

    def onInit(self):
        entry, now = self.entry, int(time.time())
        lines = {}
        for control_id, room, font in BOXES:
            # as high as whole lines: Kodi cuts a text box's last line where the box ends
            line = kodi.TEXT.line_height(font)
            lines[control_id] = int(max(1, room // line)) if line else None
            if line:
                self.getControl(control_id).setHeight(int(lines[control_id] * line))
        shown = items.describe(entry, kodi.t, now)
        path, version = items.thumbnail_path(entry, now)
        self.show_picture("kodeck.picture", self.client.url(path, v=version))
        self.show_picture("kodeck.avatar", items.picture(self.client, entry.get("profile_image_url")))
        self.setProperty("kodeck.channel", shown["channel"])
        self.setProperty("kodeck.title", self.fitted(shown["title"], lines[TITLE] or 2, lines[LONG_TITLE] or 3))
        self.setProperty("kodeck.meta", items.meta_line(entry, now))
        self.setProperty("kodeck.plot", items.plain_lines((entry.get("summary") or {}).get("summary")).strip())
        state = items.state_text(entry, now, kodi.t)
        self.setProperty("kodeck.live", "true" if shown["live"] and not state else "")
        self.setProperty("kodeck.state", state or "")
        self.setProperty("kodeck.statesize", str(items.state_width(state)) if state else "")
        self.show_buttons(shown, now)
        chapters = self.getControl(CHAPTERS)
        for chapter in entry.get("chapters") or []:
            item = xbmcgui.ListItem(items.plain(chapter.get("title")), items.length_text(chapter["start"]), offscreen=True)
            item.setProperty("start", str(chapter["start"]))
            chapters.addItem(item)
        self.setFocusId(RESUME)

    def show_picture(self, name, address):
        if address:
            self.pictures.show(self.client, address, lambda path: self.setProperty(name, path), lasting=True)

    def show_buttons(self, shown, now):
        """Play or resume, from the beginning where it was started, marking it watched unless it is, and unwatched
        once started (a recording in Continue watching has both); a running recording, which has no end yet, is
        watched live only."""
        resume = shown["resume"]
        for button in (61, 62, 63):
            self.setProperty("kodeck.button%d" % button, "")
        self.setProperty("kodeck.percent", "")
        if shown["live"]:
            self.setProperty("kodeck.button60", kodi.t(30033))
            return
        if resume:
            self.setProperty("kodeck.button60", kodi.t(30031) % items.length_text(resume[0]))
            self.setProperty("kodeck.button61", kodi.t(30032))
            self.setProperty("kodeck.percent", "1")
            self.getControl(PROGRESS).setPercent(100.0 * resume[0] / resume[1])
        else:
            self.setProperty("kodeck.button60", kodi.t(30030))
        if not items.watched(self.entry):
            self.setProperty("kodeck.button62", kodi.t(30035))
        if items.started(self.entry):
            self.setProperty("kodeck.button63", kodi.t(30036))

    def mark(self, watched):
        """Marks the recording watched or not: either way it leaves Continue watching. A viewer may: it is their own
        progress. The focus goes to the other marking button: the one pressed may be gone."""
        now = int(time.time())
        entry, position = items.marked(self.entry, watched, now)
        try:
            self.client.put("/history/%d/progress" % entry["id"], {"position": position})
        except (api.ApiError, api.Unreachable) as e:
            kodi.log("Marking %d failed: %s" % (entry["id"], e), xbmc.LOGWARNING)
            kodi.notify(kodi.explain(e), error=True)
            return
        self.entry, self.changed = entry, True
        self.show_buttons(items.describe(entry, kodi.t, now), now)
        self.focus_when_shown(MARK_UNWATCHED if watched else MARK_WATCHED)

    def focus_when_shown(self, control_id):
        """Focuses a button once Kodi shows it: a property just set shows it with the next frame."""
        waited = 0.0
        while not xbmc.getCondVisibility("Control.IsVisible(%d)" % control_id) and waited < SHOWN_AFTER:
            time.sleep(0.03)
            waited += 0.03
        self.setFocusId(control_id)

    def fitted(self, title, big_lines, small_lines):
        """The title as the page shows it: in the big font when it fits its lines there; else in a smaller one (a
        room's long subject, say), and what doesn't fit that either ends with an ellipsis after its last whole line.
        How wide a text runs is a guess, a little on the wide side."""
        big = TITLE_WIDTH * FILLED / kodi.TEXT.size("font45_title", 45)  # a line's width in ems
        if len(timeline.wrap(title, big, big)) <= big_lines:
            return title
        self.setProperty("kodeck.longtitle", "1")
        small = TITLE_WIDTH * FILLED / kodi.TEXT.size("font30_title", 30)
        wrapped = timeline.wrap(title, small, small)
        if len(wrapped) <= small_lines:
            return title
        return " ".join(wrapped[:small_lines]).rstrip(" .,;:–-") + "…"

    def choose(self, start):
        self.start = start
        self.close()

    def onClick(self, control_id):
        if control_id == RESUME:
            self.choose(self.resume_at())
        elif control_id == FROM_START:
            self.choose(0)
        elif control_id in (MARK_WATCHED, MARK_UNWATCHED):
            self.mark(control_id == MARK_WATCHED)
        elif control_id == CHAPTERS:
            self.choose(float(self.getControl(CHAPTERS).getSelectedItem().getProperty("start")))

    def onAction(self, action):
        if action.getId() in CLOSE_ACTIONS:
            self.close()
        elif action.getId() in PLAY_ACTIONS:
            self.choose(self.resume_at())

    def resume_at(self):
        resume = items.resume(self.entry, int(time.time()))
        return resume[0] if resume else 0


def show(client, entry, pictures):
    """Shows the page for `entry` (a `/history/{id}` answer); returns where to start playing (or None) and whether
    it was marked watched or not, and the entry as it is then."""
    dialog = Detail("script-kodeck-detail.xml", kodi.PATH, "default", "1080i")
    dialog.client, dialog.entry, dialog.pictures = client, entry, pictures
    dialog.doModal()
    start, changed, entry = dialog.start, dialog.changed, dialog.entry
    del dialog
    return start, changed, entry
