"""u164-fix F3 (lead 32, 06.12, from #154): "the bridge listens" needs the socket 127.0.0.1:42420 in state LISTEN
(st 0A) in /proc/net/tcp, not only that address. A closed connection of an earlier session (TIME_WAIT, CLOSE_WAIT)
or a live client (ESTABLISHED) keeps the address in the table while no bridge listens.

The lines below are /proc/net/tcp as the Linux kernel prints it (a TIME_WAIT row is the short form of a timewait
socket). The deploy path ([6/6] after the bridge start) is driven through test_deploy_guard's stand-in goggles.
"""
import pytest

import deploy_goggles3 as dg
import notices
import test_deploy_guard as guard

HEAD = '  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n'
LISTEN = ('   0: 0100007F:A5B4 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 31337 1 '
          '0000000000000000 100 0 0 10 0\n')
TIME_WAIT = '   1: 0100007F:A5B4 0100007F:C350 06 00000000:00000000 03:000016A3 00000000     0        0 0 3 0000000000000000\n'
CLOSE_WAIT = ('   2: 0100007F:A5B4 0100007F:C351 08 00000000:00000001 00:00000000 00000000     0        0 31402 1 '
              '0000000000000000 20 4 30 10 -1\n')
ESTABLISHED = ('   3: 0100007F:A5B4 0100007F:9C40 01 00000000:00000000 00:00000000 00000000     0        0 31400 1 '
               '0000000000000000 20 4 30 10 -1\n')
OTHER_PORT = ('   4: 0100007F:13AD 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 9001 1 '
              '0000000000000000 100 0 0 10 0\n')
PEER_IS_BRIDGE = ('   5: 0100007F:9C40 0100007F:A5B4 0A 00000000:00000000 00:00000000 00000000     0        0 9002 1 '
                  '0000000000000000 100 0 0 10 0\n')


@pytest.mark.parametrize('rows,listening', [
    ([LISTEN], True),
    ([TIME_WAIT, ESTABLISHED, LISTEN], True),
    ([TIME_WAIT], False),
    ([CLOSE_WAIT], False),
    ([ESTABLISHED], False),
    ([TIME_WAIT, CLOSE_WAIT, ESTABLISHED], False),
    ([OTHER_PORT], False),
    ([PEER_IS_BRIDGE], False),
    ([], False),
], ids=['listen', 'listen-among-others', 'time-wait', 'close-wait', 'established', 'stale-only', 'other-port',
        'port-as-peer', 'header-only'])
def test_listening_needs_state_listen_on_the_bridge_address(rows, listening):
    assert dg.bridge_listening(HEAD + ''.join(rows)) is listening


def test_nothing_read_is_not_listening():
    assert dg.bridge_listening('') is False and dg.bridge_listening(None) is False
    assert dg.bridge_listening('adb timed out after 20 s') is False


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv('SHRAMKO_SELINUX_SCAN', raising=False)
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False})
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT power-cycle')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


@pytest.mark.parametrize('rows', [[TIME_WAIT], [CLOSE_WAIT, ESTABLISHED]], ids=['time-wait', 'close-wait+client'])
def test_deploy_with_only_a_stale_entry_stops_the_receiver_and_restores(rows):
    adb = guard.armed()
    adb.handlers.insert(0, (r'cat /proc/net/tcp', lambda m: HEAD + ''.join(rows)))
    fwd = []
    adb.forward = fwd.append
    err, _lines = guard.call_deploy(adb)
    assert isinstance(err, SystemExit) and 'not listening' in str(err), err
    assert guard.watchdog_restored(adb)
    assert any(c.startswith('busybox pkill -9 eyepiece_bridge') and 'fb_stop' in c for c in adb.calls)
    assert not dg.SESSION['receiver_started']
    assert fwd == []


def test_deploy_with_the_bridge_listening_next_to_a_stale_entry_goes_on():
    adb = guard.armed()
    adb.handlers.insert(0, (r'cat /proc/net/tcp', lambda m: HEAD + TIME_WAIT + LISTEN))
    fwd = []
    adb.forward = fwd.append
    err, lines = guard.call_deploy(adb)
    assert err is None, err
    assert fwd == [dg.EP_PORT]
    assert any('bridge listening on %d' % dg.EP_PORT in s for s in lines)
