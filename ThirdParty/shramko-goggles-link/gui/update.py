"""'A newer version exists' in the window (lane gui-andrey, lead 26, 04.12).

Until 1.6.0 the notice (orchestrator/update_notice.py) printed only at a console stream start, so a user of the
window never saw a new version. The owner (04.12): "надеюсь, там уже реализована возможность уведомлять
пользователей о том, что новые версии появились ... безопасно для моего сервера".

This module adds nothing to the check itself: at window start `UpdateApi._begin(argv)` runs the console's own
background thread body `update_notice.check_once` once (its state file, daily stamp, random 0-30 s jitter, ETag,
GitHub Pages then jsDelivr, 4 KB cap, all-or-nothing validation). The owner's server gets nothing; a check that is
not due makes no request; `--no-update-check` / SHRAMKO_NO_UPDATE_CHECK=1 means no file read, no thread, no socket.
`state()` reads only the validated cached feed; Home shows a one-line banner only when a newer version is there
(U2), About says the same or "You have the latest version.". The Download button opens the launcher's download
PAGE with UTM campaign 'update' (gui/links.py). Nothing here touches the goggles, adb or USB.
"""
import threading
import webbrowser

from gui import jsapi as js
from gui.i18n import tr
from gui import links as utm

CAMPAIGN = 'update'
AVAILABLE_TEXT = 'Version {latest} is available.'
SAFETY_TEXT = 'Version {latest} fixes a goggles-safety problem. Install it before you use the goggles again.'
LATEST_TEXT = 'You have the latest version.'
UNKNOWN_TEXT = 'This link is not offered here.'
NO_BROWSER_TEXT = 'Could not open the browser. Open {url} yourself.'


def notice_module():
    """orchestrator/update_notice.py, the console's module (the launcher puts orchestrator/ on sys.path), or None."""
    try:
        import shramko_goggles_link  # noqa: F401 - puts orchestrator/ on sys.path
        import update_notice
        return update_notice
    except Exception:  # noqa: BLE001
        return None


def _launcher():
    try:
        import shramko_goggles_link as sl
        return sl
    except Exception:  # noqa: BLE001
        return None


def _no_log(_line):
    return None


class UpdateApi(js.UpdateApi):
    """`UpdateApi(session, emit)`, built by gui/host.py lane_handler. Tests inject `version`, `page`, `notice` (the
    update_notice module), `state_path`, `opener` (webbrowser.open) and `log`. Only private attributes: pywebview
    exposes the public ones to JavaScript."""

    def __init__(self, session, emit, version=None, page=None, notice=None, state_path=None, opener=None, log=None):
        sl = _launcher()
        self._session, self._emit = session, emit
        self._version = str(version if version is not None else getattr(sl, '__version__', '') or '')
        self._notice = notice if notice is not None else notice_module()
        self._page = page or getattr(sl, 'PAGE', '') or getattr(self._notice, 'DEFAULT_PAGE', '')
        self._state_path = state_path
        self._open = opener or webbrowser.open
        self._log = log or getattr(sl, 'log_only', None) or _no_log
        self._lock = threading.Lock()
        self._thread = None
        self._off = False

    def _path(self):
        return self._state_path or self._notice.default_state_path()

    def _begin(self, argv, check=None):
        """Once per window process, at start: the console's background check in a daemon thread (never blocks the
        window, never raises). `check` = update_notice.check_once (tests inject it). Switched off: nothing at all.
        Returns the thread, or None when nothing was started."""
        try:
            un = self._notice
            if un is None:
                return None
            if un.switched_off(argv):
                self._off = True
                return None
            with self._lock:
                if self._thread is not None:
                    return self._thread
                th = threading.Thread(target=check or un.check_once,
                                      args=(tuple(un.FEED_URLS), self._path(), self._log),
                                      name='update-check', daemon=True)   # = the console's name (tests/conftest.py joins it)
                self._thread = th
            th.start()
            return th
        except Exception as e:  # noqa: BLE001
            try:
                self._log('update check: window start failed: %s' % type(e).__name__)
            except Exception:  # noqa: BLE001
                pass
            return None

    def state(self):
        out = {'current': self._version, 'latest': '', 'newer': False, 'safety': False, 'text': '',
               'page': self._page, 'fixed': []}
        un = self._notice
        if un is None or self._off:
            return js.ok(**out)
        try:
            st = un.load_state(self._path())          # missing / corrupt / too big = fresh state; the feed re-checked
            feed = st.get('feed')
            if not feed or un.version_tuple(self._version) is None:
                return js.ok(**out)
            latest = feed['latest']
            out.update(latest=latest, fixed=list(feed['fixed']))
            if un.is_newer(latest, self._version):
                if st.get('bucket', 99) < feed['rollout_percent']:    # the console's staged rollout (decide)
                    out.update(newer=True, safety=bool(feed['safety']),
                               text=(tr('py.update.safety', SAFETY_TEXT, latest=latest) if feed['safety']
                                    else tr('py.update.available', AVAILABLE_TEXT, latest=latest)))
            else:
                out['text'] = tr('py.update.latest', LATEST_TEXT)
        except Exception as e:  # noqa: BLE001
            try:
                self._log('update check: window state failed: %s' % type(e).__name__)
            except Exception:  # noqa: BLE001
                pass
            out.update(latest='', newer=False, safety=False, text='', fixed=[])
        return js.ok(**out)

    def open(self, where):
        if not isinstance(where, str) or where not in js.UPDATE_WHERE or not self._page:
            return js.fail('unknown', tr('py.link.unknown', UNKNOWN_TEXT))
        url = utm.tag(self._page, CAMPAIGN, where, version=self._version)
        try:
            opened = self._open(url)
        except Exception:  # noqa: BLE001
            opened = False
        if opened is False:
            return js.fail('no_browser', tr('py.update.no_browser', NO_BROWSER_TEXT, url=url))
        return js.ok(url=url)
