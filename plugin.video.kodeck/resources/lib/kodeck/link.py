import threading
import time
from urllib.parse import urlsplit

import xbmc
import xbmcgui

from . import api, device, items, kodi, pickers, qr
from .api import ApiError, Unreachable
from .layout import LINK_ADDRESS as ADDRESS, LINK_CANCEL as CANCEL, LINK_CODE as CODE, LINK_NEW_CODE as NEW_CODE
from .layout import LINK_QR as QR_CODE, LINK_STATUS as STATUS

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
            self.show_status(kodi.t(30204) % items.length_text(self.flow.remaining()))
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
    dialog = LinkDialog("script-kodeck-link.xml", kodi.PATH, "default", "1080i")
    dialog.flow = device.Flow(client, kodi.device_name())
    dialog.doModal()
    token, error = dialog.token, dialog.error
    del dialog
    if error:
        pickers.tell(kodi.t(30200), error)
    if token:
        kodi.keep_token(token, client.base)
        kodi.notify(kodi.t(30205))
    return token


def again(error):
    """Links the device anew after Tapedeck turned it away; the client that is linked then, None when the viewer
    doesn't want to."""
    if kodi.token():  # none: the server is another than the one that gave it, and wants its own
        kodi.forget_token()
        if not pickers.confirm(kodi.t(30200), kodi.explain(error), kodi.t(30216), kodi.t(30209)):
            return None
    return kodi.client() if link(kodi.client()) else None


def ask_address():
    """The server's address, asked for; None when the viewer gives none."""
    address = api.normalize_base(pickers.ask(kodi.t(30101), kodi.setting("server_url").strip() or "https://") or "")
    if not urlsplit(address).netloc:
        return None
    kodi.set_setting("server_url", address)
    return address


def relink():
    """Links this device anew, from the settings: asks for the address first where there is none."""
    if not kodi.setting("server_url").strip() and not ask_address():
        return
    client = kodi.client()
    client.token = None
    try:
        if not client.get("/auth/me").get("protected"):
            pickers.tell(kodi.t(30200), kodi.t(30210))
            return
    except (api.ApiError, api.Unreachable) as e:
        pickers.tell(kodi.t(30200), kodi.explain(e))
        return
    link(client)


def unlink():
    """Forgets this device's token; Tapedeck's list of devices still has it until removed there."""
    kodi.forget_token()
    kodi.notify(kodi.t(30212))
