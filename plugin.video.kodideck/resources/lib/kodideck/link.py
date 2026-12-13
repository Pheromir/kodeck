import threading
import time

import xbmc
import xbmcgui

from . import device, kodi, qr
from .api import ApiError, Unreachable

CODE, ADDRESS, STATUS, QR_CODE = 10, 11, 12, 20
NEW_CODE, CANCEL = 30, 31
CLOSE_ACTIONS = (xbmcgui.ACTION_PREVIOUS_MENU, xbmcgui.ACTION_NAV_BACK)


class LinkDialog(xbmcgui.WindowXMLDialog):
    flow = None
    token = None
    error = None

    def onInit(self):
        self.done = threading.Event()
        self.attempt = 0
        self.begin()

    def begin(self):
        self.attempt += 1
        self.getControl(NEW_CODE).setVisible(False)
        self.show_status(kodi.t(30211))
        try:
            self.flow.start()
        except (ApiError, Unreachable) as e:
            self.error = kodi.t(30210) if getattr(e, "status", None) == 404 else kodi.explain(e)
            self.finish()
            return
        self.getControl(CODE).setLabel(self.flow.user_code)
        self.getControl(ADDRESS).setLabel(self.flow.verification_uri)
        picture = qr.write_png(self.flow.verification_uri_complete, kodi.temp_dir(), self.flow.user_code)
        self.getControl(QR_CODE).setImage(picture, False)
        self.setFocusId(CANCEL)
        threading.Thread(target=self.wait, args=(self.attempt,), daemon=True).start()

    def wait(self, attempt):
        monitor = xbmc.Monitor()
        next_poll = time.monotonic() + self.flow.interval
        while attempt == self.attempt and not self.done.is_set():
            self.show_status(kodi.t(30204) % device.clock_text(self.flow.remaining()))
            if monitor.waitForAbort(1):
                self.finish()
                return
            if time.monotonic() < next_poll or self.done.is_set():
                continue
            try:
                state, token = self.flow.poll()
            except (ApiError, Unreachable) as e:
                # the server restarting or the network dropping for a moment shouldn't end the wait
                kodi.log("Asking for the device token failed: %s" % e, xbmc.LOGWARNING)
                state, token = device.PENDING, None
            next_poll = time.monotonic() + self.flow.interval
            if state == device.LINKED:
                self.token = token
                self.finish()
            elif state == device.DENIED:
                self.error = kodi.t(30206)
                self.finish()
            elif state == device.EXPIRED:
                self.show_status(kodi.t(30207))
                self.getControl(NEW_CODE).setVisible(True)
                self.setFocusId(NEW_CODE)
                return

    def show_status(self, text):
        self.getControl(STATUS).setLabel(text)

    def finish(self):
        self.done.set()
        self.close()

    def onClick(self, control_id):
        if control_id == NEW_CODE:
            self.begin()
        elif control_id == CANCEL:
            self.finish()

    def onAction(self, action):
        if action.getId() in CLOSE_ACTIONS:
            self.finish()


def link(client):
    """Shows a code until someone confirms it on Tapedeck's /link page; keeps and returns the token, or None."""
    dialog = LinkDialog("script-kodideck-link.xml", kodi.PATH, "default", "1080i")
    dialog.flow = device.Flow(client, kodi.device_name())
    dialog.doModal()
    token, error = dialog.token, dialog.error
    del dialog
    if error:
        xbmcgui.Dialog().ok(kodi.t(30200), error)
    if token:
        kodi.set_setting("token", token)
        kodi.notify(kodi.t(30205))
    return token
