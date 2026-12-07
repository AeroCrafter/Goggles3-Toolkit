"""Lane p131-b, stage 2 (since lane b2: with buttons=True / --goggles-buttons only): the bridge starts with -b (it holds the goggles buttons and ends on Back), the PC
reads a Back exit with ended_on_goggles (contract 2: read-only, never raises, doubt = False), and
stop_by_watchdog accepts a watchdog that already finished the stop by itself. Fake adb only."""
import re
from pathlib import Path

import pytest

import deploy_goggles3 as dg
import notices
from fake_adb import FakeAdb
from test_deadman import deploy_armed


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(dg, 'SESSION', {'selinux_addr': None, 'selinux_wrote': False, 'blocked': False,
                                        'receiver_started': False, 'unrestorable': False})
    monkeypatch.setattr(notices, 'RECOVERY', 'RECOVERY-TEXT')
    monkeypatch.setattr(dg.time, 'sleep', lambda s: None)


# -- deploy starts the bridge with -b -------------------------------------------------------------

def test_deploy_starts_the_bridge_with_b_before_l(monkeypatch):     # lane b2: only with buttons=True
    adb = deploy_armed(monkeypatch)
    dg.deploy(adb, log=lambda s: None, buttons=True)
    starts = [c for c in adb.calls if 'exec ' + dg.BRIDGE_REMOTE in c]
    assert len(starts) == 1
    start = starts[0]
    assert f'exec {dg.BRIDGE_REMOTE} -b -l /data/local/tmp/eyepiece.log' in start
    assert start.index(' -b ') < start.index(' -l ')
    # an old session's Back line can never be read as this one's: the log is removed before the start
    assert start.index('rm -f /data/local/tmp/eyepiece.lock /data/local/tmp/eyepiece.log') < start.index('exec ')


# -- ended_on_goggles -----------------------------------------------------------------------------

def goggles(pid='', log='', reads=None):
    """Fake goggles answering the ended_on_goggles read with a bridge pid (maybe empty) and a log tail.
    reads: optional list of log tails, one per read (the last one repeats)."""
    seen = []

    def answer(m):
        tail = log if reads is None else reads[min(len(seen), len(reads) - 1)]
        seen.append(tail)
        return f'pid={pid}\n{tail}'
    adb = FakeAdb(handlers=[(r'^echo pid=\$\(pidof eyepiece_bridge\); tail -n 20 /data/local/tmp/eyepiece\.log',
                             answer)])
    adb.reads = seen
    return adb


BACK_CLICK = 'back: buttons grabbed (gpio_keys, omc_keys)\nback: key down at +7.41 s\nBack clicked\n exiting\n'
BACK_HELD = 'back: buttons grabbed (gpio_keys)\nBack held\n exiting\n'


@pytest.mark.parametrize('log', [BACK_CLICK, BACK_HELD, 'Back clicked\n exiting'])
def test_back_exit_is_read_as_ended(log):
    adb = goggles(pid='', log=log)
    assert dg.ended_on_goggles(adb) is True
    # read-only: one command, only pidof and tail
    assert adb.calls == [dg.ENDED_CMD]


def test_bridge_that_never_ends_after_its_back_line_is_not_ended_after_bounded_reads():
    adb = goggles(pid='4321', log=BACK_CLICK)
    assert dg.ended_on_goggles(adb) is False
    assert len(adb.reads) == 4          # the first read, then 3 more while it would still be exiting, never more


def test_bridge_running_without_a_back_line_is_not_ended_at_once():
    adb = goggles(pid='4321', log='back: buttons grabbed (gpio_keys)\nclient connected\n')
    assert dg.ended_on_goggles(adb) is False
    assert len(adb.reads) == 1


def test_back_line_with_the_bridge_still_exiting_waits_for_it_to_end():
    """Adversary b r1 F4: Back logged, the PC's connection closed, the bridge still in its own cleanup: a
    pid with a Back line is re-read until the pid is gone (a Back exit never redeploys)."""
    seen = []

    def answer(m):
        seen.append(1)
        return ('pid=4321\n' if len(seen) == 1 else 'pid=\n') + BACK_CLICK
    adb = FakeAdb(handlers=[(r'^echo pid=\$\(pidof eyepiece_bridge\); tail', answer)])
    assert dg.ended_on_goggles(adb) is True
    assert len(seen) == 2


def test_every_back_exit_line_of_the_shipped_binary_is_known():
    """Adversary b r1 F3: the list is pinned against the binary's own strings ('<what> -> exiting')."""
    data = (Path(__file__).resolve().parent.parent / 'goggles-mods' / 'dist' / 'eyepiece_bridge').read_bytes()
    exits = {s.decode('utf-8').split(' → ')[0]
             for s in re.findall(rb'[ -~\x80-\xff]{4,}', data) if s.endswith('→ exiting'.encode())}
    back = {s for s in exits if 'Back' in s}
    assert back and back <= set(dg.BACK_LINES), (back, exits)
    adb = goggles(pid='', log='back: grab 3 failed: busy\nfb_stop seen (long-hold Back) → exiting\n')
    assert dg.ended_on_goggles(adb) is True


@pytest.mark.parametrize('out', ['adb: warning pid=\nBack clicked\n', 'xx pid=4321 Back held', 'pid', ''])
def test_answer_without_its_own_pid_line_is_not_ended_and_never_raises(out):
    """Review b r1 #2: 'pid=' only inside a line (a warning glued to the echo) is doubt: False, no raise."""
    adb = FakeAdb(handlers=[(r'pidof eyepiece_bridge', lambda m: out)])
    assert dg.ended_on_goggles(adb) is False


def test_bridge_that_survives_kill_9_is_reported_with_the_power_cycle_line():
    """Adversary b r1 F1: after the PC's pkill -9 a receiver that still runs holds the buttons: one line to
    the user, never a second kill."""
    from test_deploy_guard import vendor_adb
    adb = vendor_adb()
    adb.watchdog = 'done'
    adb.handlers.append((r'^echo pid=\$\(pidof eyepiece_bridge\)$', lambda m: 'pid=300\n'))
    dg.SESSION['buttons'] = True        # lane b2: this session's bridge ran with -b (--goggles-buttons)
    lines, said = [], []
    dg.stop_receiver(adb, log=lines.append, warn=said.append)
    assert said == [dg.BUTTONS_HELD]
    assert 'off and on' in dg.BUTTONS_HELD and 'buttons' in dg.BUTTONS_HELD
    assert sum('pkill -9 eyepiece_bridge' in c for c in adb.calls) == 1
    assert not any('bridge stopped' in ln for ln in lines)


def test_bridge_that_ended_after_kill_9_says_nothing_more():
    from test_deploy_guard import vendor_adb
    adb = vendor_adb()
    adb.watchdog = 'done'
    adb.handlers.append((r'^echo pid=\$\(pidof eyepiece_bridge\)$', lambda m: 'pid=\n'))
    lines, said = [], []
    dg.stop_receiver(adb, log=lines.append, warn=said.append)
    assert dg.BUTTONS_HELD not in said and any('bridge stopped' in ln for ln in lines)


def test_no_back_line_is_not_ended_after_one_retry():
    adb = goggles(pid='', log='back: buttons grabbed (gpio_keys)\nclient connected\n')
    assert dg.ended_on_goggles(adb) is False
    assert len(adb.reads) == 2          # one retry for a log not flushed yet, never more


def test_back_line_flushed_late_is_found_on_the_retry():
    adb = goggles(pid='', reads=['back: buttons grabbed (gpio_keys)\n', BACK_CLICK])
    assert dg.ended_on_goggles(adb) is True
    assert len(adb.reads) == 2


def test_adb_timeout_is_not_ended():
    adb = FakeAdb(handlers=[(r'pidof eyepiece_bridge', lambda m: 'adb timed out after 5 s')])
    assert dg.ended_on_goggles(adb) is False


@pytest.mark.parametrize('exc', [RuntimeError('adb: device offline'), TimeoutError('timed out'), OSError('gone')])
def test_adb_error_is_not_ended_and_never_raises(exc):
    class Broken(FakeAdb):
        def shell(self, cmd, check=False, timeout=60):
            self.calls.append((cmd, timeout))
            raise exc
    adb = Broken()
    assert dg.ended_on_goggles(adb) is False
    assert adb.calls[0][1] <= 5             # contract 2: timeout 5 s


# -- stop_by_watchdog on a watchdog that already finished --------------------------------------------

def test_stop_by_watchdog_on_done_returns_true_quietly():
    adb = FakeAdb()
    adb.watchdog = 'done'        # the watchdog saw the receiver end (Back) and did the whole stop itself
    lines = []
    assert dg.stop_by_watchdog(adb, log=lines.append) is True
    assert not any('did not finish' in ln for ln in lines)
    assert any('had already set their own state back' in ln for ln in lines)
    assert adb.wd_stop_requests == 0         # nothing left to ask


def test_stop_by_watchdog_without_a_watchdog_is_still_false():
    adb = FakeAdb()
    assert dg.stop_by_watchdog(adb, log=lambda s: None) is False


# -- Q1 / stage 2b: run 5 defect E is fixed in 1.3.0 (bd8b9a3, rule E); the Back stop takes that path ------

BACK_ACT = ['08:00:01 watching (pid 4242): no keep-alive 45 s (90 s before the first), no client 60 s',
            '08:00:05 first keep-alive after 3 s',
            '08:03:00 acting: the receiver ended on the goggles',
            '08:03:00 receiver stopped',
            '08:03:02 the goggles run their own dji_glasses again',
            '08:03:02 /vendor is read-only',
            '08:03:02 SELinux state at 0x8C3E0000 set back to enforcing',
            '08:03:02 done: the goggles are back in their own state']


def test_quit_after_a_back_stop_with_a_blind_shell_prints_no_recovery():
    from test_blind_stop import LOG_RX
    from test_deploy_guard import vendor_adb
    adb = vendor_adb()
    adb.watchdog = 'done'       # Back: the watchdog saw the bridge gone and did the whole stop before the PC asked
    adb.handlers.append((LOG_RX, lambda m: ''.join(ln + '\n' for ln in BACK_ACT)))
    # enforcing again: the PC's root shell sees the service but no dji_glasses at all (defect E of run 5)
    adb.handlers.append((r'^echo svc=\$\(getprop init\.svc\.dji_glasses\)', lambda m: 'svc=running\n'))
    lines, said = [], []
    dg.stop_receiver(adb, log=lines.append, warn=said.append)
    out = '\n'.join(lines)
    assert 'the watchdog on the goggles had already set their own state back' in out
    assert dg.BLIND_OK in out
    assert 'did not finish' not in out and 'did not bring' not in out
    assert 'RECOVERY-TEXT' not in out and said == []


# -- user pages: no button/Back behaviour sentence ships unmarked before G8 H2-H5 confirm it ------------

BEHAVIOUR = ('belong to the receiver', 'swallows the 5D', 'Back on the goggles ends', 'Back ends')


@pytest.mark.parametrize('page', ['README.md', 'docs/warnings.md', 'docs/FAQ.md', 'SECURITY.md'])
def test_button_behaviour_sentences_carry_the_not_yet_tried_mark(page):
    """Review b r1 #3, since lane b2: every button/Back behaviour paragraph names the key --goggles-buttons, says
    it is experimental and says what is not yet tried (finger, power button during the picture: G8 H6/H7)."""
    text = (Path(__file__).resolve().parent.parent / page).read_text(encoding='utf-8')
    hits = [p for p in text.split('\n') if any(b in p for b in BEHAVIOUR)]
    assert hits, page
    for p in hits:
        low = p.lower()
        assert '--goggles-buttons' in p and 'experimental' in low, (page, p[:120])
        assert 'not yet tried' in low and 'power button' in low, (page, p[:120])
