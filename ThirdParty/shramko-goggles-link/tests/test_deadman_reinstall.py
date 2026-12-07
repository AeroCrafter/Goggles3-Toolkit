"""Train GUI adversary M2 (lead 25): the program window installs the dead man once per session; the previous
session's keep-alive thread must end instead of living on next to the new one."""
import os
import sys

_p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'orchestrator')
if _p not in sys.path:
    sys.path.insert(0, _p)

import deadman  # noqa: E402


def test_second_install_stops_the_first_keepalive_thread():
    touched = []
    first = deadman.install('adb', active=lambda: True, log=lambda s: None,
                            request_stop=lambda adb, timeout: None, keep_alive=lambda adb: touched.append(1))
    try:
        second = deadman.install('adb', active=lambda: True, log=lambda s: None,
                                 request_stop=lambda adb, timeout: None, keep_alive=lambda adb: None)
        try:
            assert first.keepalive.stopped.is_set()
            assert not second.keepalive.stopped.is_set()
            assert deadman._INSTALLED == [second.keepalive]
        finally:
            second.keepalive.stopped.set()
    finally:
        first.keepalive.stopped.set()
