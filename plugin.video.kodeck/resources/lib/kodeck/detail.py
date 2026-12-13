"""The detail page of one recording: what it is, and where to start playing it."""

import time

import xbmcgui

from . import items, kodi

RESUME, FROM_START, CHAPTERS, PROGRESS = 60, 61, 70, 80
PLAY_ACTIONS = (79, 229)  # the remote's Play and Play/Pause
CLOSE_ACTIONS = (xbmcgui.ACTION_PREVIOUS_MENU, xbmcgui.ACTION_NAV_BACK)


class Detail(xbmcgui.WindowXMLDialog):
    client = None
    entry = None
    start = None  # where to play from once closed: seconds, 0 for the beginning; None: don't play

    def onInit(self):
        entry, now = self.entry, int(time.time())
        shown = items.describe(entry, kodi.t, now)
        path, version = items.thumbnail_path(entry, now)
        self.setProperty("kodeck.picture", self.client.kodi_url(path, v=version))
        self.setProperty("kodeck.avatar", items.picture(self.client, entry.get("profile_image_url")) or "")
        self.setProperty("kodeck.channel", shown["channel"])
        self.setProperty("kodeck.title", shown["title"])
        self.setProperty("kodeck.meta", items.meta_line(entry, now))
        self.setProperty("kodeck.plot", items.plain_lines((entry.get("summary") or {}).get("summary")).strip())
        self.setProperty("kodeck.live", "true" if shown["live"] else "")
        resume = shown["resume"]
        if shown["live"]:
            self.setProperty("kodeck.button60", kodi.t(30033))
        elif resume:
            self.setProperty("kodeck.button60", kodi.t(30031) % items.length_text(resume[0]))
            self.setProperty("kodeck.button61", kodi.t(30032))
            self.setProperty("kodeck.percent", "1")
            self.getControl(PROGRESS).setPercent(100.0 * resume[0] / resume[1])
        else:
            self.setProperty("kodeck.button60", kodi.t(30030))
        chapters = self.getControl(CHAPTERS)
        for chapter in entry.get("chapters") or []:
            item = xbmcgui.ListItem(items.plain(chapter.get("title")), items.length_text(chapter["start"]), offscreen=True)
            item.setProperty("start", str(chapter["start"]))
            chapters.addItem(item)
        self.setFocusId(RESUME)

    def choose(self, start):
        self.start = start
        self.close()

    def onClick(self, control_id):
        if control_id == RESUME:
            self.choose(self.resume_at())
        elif control_id == FROM_START:
            self.choose(0)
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


def show(client, entry):
    """Shows the page for `entry` (a `/history/{id}` answer); returns where to start playing, or None."""
    dialog = Detail("script-kodeck-detail.xml", kodi.PATH, "default", "1080i")
    dialog.client, dialog.entry = client, entry
    dialog.doModal()
    start = dialog.start
    del dialog
    return start
