"""Simulator tab (train GUI, lane D): ShramkoGSFPV, the author's free FPV simulator in the browser.

The tab opens one of three whitelisted pages; the page passes a kind ('fly', 'more', 'sound'), never a URL.
u163-simpose stage B: 'fly' (the simulator) on a Goggles 3, streaming or ready to start, opens in the head-tracking
browser session exactly as the 360 tab opens a site (gui/goggles.py `_open_head_tracked`: the same refusals, switch,
launcher gates and restores); there the goggles' head pose reaches the simulator (web360/sites.py `Sim`). On an
Integra / Goggles 2 or without goggles it opens in the default browser as before, with NO_HEADTRACK_TEXT. 'more' and
'sound' always open in the default browser. Nothing here touches the goggles, adb or USB itself.
"""
import webbrowser

from gui import jsapi as js
from gui.i18n import tr
from gui import links as utm

BASE = 'https://gsfpv.flyreelstudio.eu'
CAMPAIGN = 'gsfpv'
PAGES = {'fly': BASE + '/en/fly/', 'more': BASE + '/en/', 'sound': BASE + '/en/sound/'}
# Every button carries the app's UTM (gui/links.py): GA4 on the simulator counts which button of this program was
# pressed (utm_content sim_fly / sim_more / sim_sound) and which version (utm_term).
LINKS = {kind: utm.tag(url, CAMPAIGN, 'sim_' + kind) for kind, url in PAGES.items()}
NO_BROWSER_TEXT = 'Could not open the browser. Open {url} in Chrome or Edge.'
UNKNOWN_TEXT = 'This link is not offered here.'
NO_HEADTRACK_TEXT = ('Head turning in the simulator needs DJI Goggles 3. The simulator has its own Goggles gyro '
                     'switch.')
HEADTRACK_KINDS = ('fly',)      # the simulator itself; the about page and Fly by Sound open as before


class SimApi(js.SimApi):
    """`SimApi(session, emit)`, built by gui/host.py lane_handler. `opener` = webbrowser.open, `goggles` = the window's
    GogglesApi (found on the bus by its event sink, so the Goggles table's choice counts); tests inject both."""

    def __init__(self, session, emit, opener=None, goggles=None):
        self._session = session
        self._emit = emit
        self._open = opener or webbrowser.open
        self._goggles_api = goggles

    def links(self):
        return js.ok(links=dict(LINKS))

    def _goggles(self):
        if self._goggles_api is None:
            from gui.goggles import GogglesApi
            bus = getattr(self._emit, '__self__', None)
            found = [getattr(s, '__self__', None) for s in list(getattr(bus, 'sinks', None) or ())]
            found = [g for g in found if isinstance(g, GogglesApi)]
            self._goggles_api = found[0] if found else GogglesApi(self._session, self._emit)
        return self._goggles_api

    def open(self, kind):
        if not isinstance(kind, str) or kind not in LINKS:
            return js.fail('unknown', tr('py.link.unknown', UNKNOWN_TEXT))
        url = LINKS[kind]
        if kind in HEADTRACK_KINDS:
            try:
                return self._goggles()._open_head_tracked(url, lambda: self._plain(kind, url, headtrack=False))
            except Exception:  # noqa: BLE001 - the routing failed: the page in the browser, as before
                return self._plain(kind, url, headtrack=False)
        return self._plain(kind, url)

    def _plain(self, kind, url, headtrack=None):
        """The page in the default browser (as before the head-tracking session). headtrack=False: + the one line."""
        try:
            opened = self._open(url)
        except Exception:  # noqa: BLE001
            opened = False
        if opened is False:
            return js.fail('no_browser', tr('py.sim.no_browser', NO_BROWSER_TEXT, url=url))
        if headtrack is False:
            return js.ok(kind=kind, url=url, note=tr('py.sim.no_headtrack', NO_HEADTRACK_TEXT))
        return js.ok(kind=kind, url=url)

    def state(self):
        busy = False
        try:
            busy = bool(self._session.busy())
        except Exception:  # noqa: BLE001
            pass
        status = {}
        try:  # emit is host.Bus.emit: its bus keeps the last 'status' payload (what Home shows)
            status = (getattr(getattr(self._emit, '__self__', None), 'last', None) or {}).get('status') or {}
        except Exception:  # noqa: BLE001
            status = {}
        state = status.get('state') if isinstance(status, dict) else None
        return js.ok(picture=bool(busy and state == 'picture'), busy=busy, state=state)
