"""macOS and Linux launchers skip the deploy only when the bridge LISTENs (u164-fix F3 / #154, lead 33).

The address 127.0.0.1:42420 alone stays in /proc/net/tcp after an earlier session (TIME_WAIT, CLOSE_WAIT) or while
a client is connected (ESTABLISHED) with no bridge listening; skipping the deploy then streams into nothing.
"""
import importlib.util
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

LISTEN = '   0: 0100007F:A5B4 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 1 1\n'
TIME_WAIT = '   1: 0100007F:A5B4 0100007F:C350 06 00000000:00000000 03:000016A3 00000000     0        0 0 3\n'
CLOSE_WAIT = '   2: 0100007F:A5B4 0100007F:C351 08 00000000:00000001 00:00000000 00000000     0        0 31402 1\n'
ESTABLISHED = '   3: 0100007F:A5B4 0100007F:9C40 01 00000000:00000000 00:00000000 00000000     0        0 31400 1\n'
HEADER = '  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n'


def _load(name):
    path = REPO / name
    spec = importlib.util.spec_from_file_location(path.stem.replace('-', '_') + '_listen_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Adb:
    def __init__(self, tcp, online=True):
        self.tcp, self._online = tcp, online

    def online(self):
        return self._online

    def shell(self, cmd):
        assert 'cat /proc/net/tcp' in cmd
        return self.tcp


@pytest.fixture(params=['mac/goggles_link_mac.py', 'linux/goggles_link_linux.py'])
def launcher(request):
    return _load(request.param)


@pytest.mark.parametrize('rows', [TIME_WAIT, CLOSE_WAIT, ESTABLISHED, TIME_WAIT + ESTABLISHED, ''])
def test_address_without_listen_is_not_deployed(launcher, rows):
    assert launcher.already_deployed(_Adb(HEADER + rows)) is False


@pytest.mark.parametrize('rows', [LISTEN, TIME_WAIT + LISTEN, ESTABLISHED + LISTEN])
def test_listening_bridge_is_deployed(launcher, rows):
    assert launcher.already_deployed(_Adb(HEADER + rows)) is True


def test_offline_goggles_are_not_deployed(launcher):
    assert launcher.already_deployed(_Adb(HEADER + LISTEN, online=False)) is False
