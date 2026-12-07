"""natartos_watchdog.sh in a POSIX shell against a made-up goggles (tests/watchdog_harness.py), lane t1-d.
Timeouts in these runs: no client 3 ticks, first client 5, stall 4, no keep-alive 8 (5 before the first one)
(the script's defaults are 20/90/60/45 s)."""
import pytest

from watchdog_harness import (ADDR, ALIVE, BYTE, ENFORCING, FLOWING, PERMISSIVE, WD_PID_OTHER, Goggles,
                              bridge_back_at, bridge_gone_at, drop_client_at, find_sh, pc_blocked_at)

pytestmark = pytest.mark.skipif(find_sh() is None, reason='no POSIX shell on this machine')

ORDER = ['busybox pkill -9 eyepiece_bridge', 'kill -9 700', 'kill 400', 'start dji_glasses',
         'mount -o remount,ro /vendor', f'busybox devmem {BYTE} 8 0x01']


def in_order(calls, wanted):
    i = 0
    for c in calls:
        if i < len(wanted) and c.startswith(wanted[i]):
            i += 1
    return i == len(wanted)


def test_client_present_and_frames_flowing_never_acts(tmp_path):
    g = Goggles(tmp_path)
    g.hook(FLOWING + ALIVE)
    r = g.run(WD_MAX_TICKS=40)
    assert g.ticks() > 40, r.stderr            # ran until the tick limit stopped it
    assert g.calls() == [c for c in g.calls() if c.startswith(('kill -0', 'tick limit'))]
    assert g.writes() == [] and g.read('sim/word').strip() == PERMISSIVE
    assert g.read('tmp/natartos_watchdog.state').strip() == 'watching'


def test_client_gone_acts_once_in_order_after_timeout(tmp_path):
    g = Goggles(tmp_path)
    g.hook(drop_client_at(6))
    r = g.run()
    assert r.returncode == 0, r.stderr
    calls = g.calls()
    assert in_order(calls, ORDER), calls
    assert sum(c.startswith('busybox pkill') for c in calls) == 1
    assert g.writes() == [f'busybox devmem {BYTE} 8 0x01']          # exactly one write
    assert g.read('sim/word').strip() == ENFORCING
    lines = g.read('sim/calls').splitlines()
    pk = next(i for i, c in enumerate(lines) if c.startswith('busybox pkill'))
    assert sum(c.startswith('sleep') for c in lines[:pk]) == 6 + 3 - 1   # client gone at tick 6, 3 ticks later
    log = g.log()
    assert 'no PC client for 3 s' in log and 'set back to enforcing' in log and 'done' in log
    assert g.read('sim/svc').strip() == 'running' and g.read('sim/vendor').strip() == 'ro'
    assert g.read('tmp/natartos_inject.pid') is None and g.read('tmp/natartos_watchdog.restore') is None
    assert g.read('tmp/natartos_watchdog.pid') is None
    assert g.read('tmp/natartos_watchdog.state').strip() == 'done'


def test_short_gap_shorter_than_timeout_does_not_act(tmp_path):
    g = Goggles(tmp_path)
    # client away for ticks 4-5 (2 ticks < 3), then back with frames
    g.hook(FLOWING + ALIVE + 'case "$1" in 4|5) head -2 "$ROOT/proc/net/tcp" > "$ROOT/t.n"; mv "$ROOT/t.n" "$ROOT/proc/net/tcp";; '
           '6) printf "%s\\n" "   3: 0100007F:A5B4 0100007F:9C40 01 0" >> "$ROOT/proc/net/tcp";; esac\n')
    g.run(WD_MAX_TICKS=20)
    assert not any(c.startswith('busybox pkill') for c in g.calls())
    assert g.writes() == []


def test_wrong_bytes_no_write(tmp_path):
    g = Goggles(tmp_path, word='0x01000101')
    g.hook(drop_client_at(2))
    r = g.run()
    assert r.returncode == 0, r.stderr
    assert g.writes() == []
    assert 'nothing written' in g.log() and 'read=0x01000101' in g.log()
    assert in_order(g.calls(), ORDER[:-1])                 # the rest of the stop still happens


def test_already_enforcing_no_write(tmp_path):
    g = Goggles(tmp_path, word=ENFORCING)
    g.hook(drop_client_at(2))
    g.run()
    assert g.writes() == []


def test_bad_restore_file_no_write(tmp_path):
    g = Goggles(tmp_path)
    g.put('tmp/natartos_watchdog.restore', f'{ADDR} 0x17B7000 {PERMISSIVE}\n')   # byte is not addr+1
    g.hook(drop_client_at(2))
    g.run()
    assert g.writes() == [] and 'restore file not valid' in g.log()


def test_no_restore_file_no_write(tmp_path):
    g = Goggles(tmp_path, restore=False)
    g.hook(drop_client_at(2))
    g.run()
    assert g.writes() == [] and 'no restore file' in g.log()


def test_read_back_mismatch_never_writes_twice(tmp_path):
    g = Goggles(tmp_path)
    g.put('sim/stuck', '1')
    g.hook(drop_client_at(2))
    g.run()
    assert len(g.writes()) == 1 and 'read-back mismatch' in g.log()


def test_stop_request_acts_at_once_when_frames_stop(tmp_path):
    g = Goggles(tmp_path)
    # frames flow until tick 3; at tick 3 the PC writes the stop file and stops sending (client still there)
    g.hook('[ "$1" -lt 3 ] && { ' + FLOWING.strip() + '; }; [ "$1" -eq 3 ] && : > "$ROOT/tmp/natartos_watchdog.stop"\n')
    r = g.run()
    assert r.returncode == 0, r.stderr
    assert 'the PC asked to stop' in g.log()
    assert g.ticks() < 3 + 4 + 16          # acted before the stall time (4) would have; +16 = stop's own waits
    first = g.read('sim/calls').splitlines()
    pk = next(i for i, c in enumerate(first) if c.startswith('busybox pkill'))
    assert sum(c.startswith('sleep') for c in first[:pk]) <= 4
    assert in_order(g.calls(), ORDER)


def test_stop_request_waits_while_frames_flow(tmp_path):
    g = Goggles(tmp_path)
    g.put('tmp/natartos_watchdog.stop', '')
    g.hook(FLOWING + ALIVE)
    g.run(WD_MAX_TICKS=15)
    assert not any(c.startswith('busybox pkill') for c in g.calls())


def test_stalled_client_acts_after_stall_time(tmp_path):
    g = Goggles(tmp_path)               # client connected, nothing arrives (PC asleep with the link up)
    g.run()
    assert 'nothing arrived for 4 s' in g.log()
    assert in_order(g.calls(), ORDER)


def test_no_first_client_acts_after_grace(tmp_path):
    g = Goggles(tmp_path, client=False)
    g.run()
    assert 'no PC client came within 5 s' in g.log()
    assert in_order(g.calls(), ORDER)


def test_second_instance_refuses(tmp_path):
    g = Goggles(tmp_path)
    g.proc_entry(WD_PID_OTHER, 'sh\0/vendor/natartos/natartos_watchdog.sh\0')
    g.put('tmp/natartos_watchdog.pid', WD_PID_OTHER + '\n')
    r = g.run()
    assert r.returncode == 3
    assert 'another watchdog runs' in g.log()
    assert g.read('tmp/natartos_watchdog.pid').strip() == WD_PID_OTHER
    assert [c for c in g.calls() if not c.startswith('kill -0')] == []


def test_stale_pid_file_is_taken_over(tmp_path):
    g = Goggles(tmp_path)
    g.put('tmp/natartos_watchdog.pid', '4242\n')        # no such process
    g.hook(drop_client_at(2))
    r = g.run()
    assert r.returncode == 0 and 'done' in g.log()


def test_new_session_takes_the_pid_file_and_old_one_exits_without_acting(tmp_path):
    g = Goggles(tmp_path)
    g.hook(FLOWING.strip() + '; [ "$1" -eq 3 ] && echo 9999 > "$ROOT/tmp/natartos_watchdog.pid"\n')
    r = g.run()
    assert r.returncode == 0
    assert 'not ours any more' in g.log()
    assert not any(c.startswith('busybox pkill') for c in g.calls())


# -- the PC's keep-alive (adversary review: probes and pauses without a client or frames) ------------------
ALIVE_UNTIL_12 = '[ "$1" -le 12 ] && [ $(($1 % 2)) = 0 ] && touch "$ROOT/tmp/natartos_watchdog.alive"\n'


def ticks_before_act(g):
    lines = g.read('sim/calls').splitlines()
    pk = next(i for i, c in enumerate(lines) if c.startswith('busybox pkill'))
    return sum(c.startswith('sleep') for c in lines[:pk])


def test_keepalive_holds_off_no_client_then_acts_when_it_stops(tmp_path):
    g = Goggles(tmp_path)
    g.hook(drop_client_at(2) + ALIVE_UNTIL_12)             # client gone at 2, the PC still there (probing)
    r = g.run()
    assert r.returncode == 0, r.stderr
    assert ticks_before_act(g) >= 12 + 3 - 1 and 'no PC client for 3 s' in g.log()
    assert g.writes() == [f'busybox devmem {BYTE} 8 0x01']
    assert g.read('tmp/natartos_watchdog.alive') is None


def test_keepalive_holds_off_the_stall_rule(tmp_path):
    g = Goggles(tmp_path)                                   # client connected, nothing read (a pause)
    g.hook(ALIVE_UNTIL_12)
    g.run()
    assert ticks_before_act(g) >= 12 + 4 - 1 and 'nothing arrived for 4 s' in g.log()


def test_keepalive_holds_off_the_first_client_grace(tmp_path):
    g = Goggles(tmp_path, client=False)                     # deploy and probes before the first client
    g.hook(ALIVE_UNTIL_12)
    g.run()
    assert ticks_before_act(g) >= 12 + 5 - 1 and 'no PC client came within 5 s' in g.log()


def test_stop_request_wins_over_keepalive(tmp_path):
    g = Goggles(tmp_path)
    g.hook('touch "$ROOT/tmp/natartos_watchdog.alive"; [ "$1" -eq 3 ] && touch "$ROOT/tmp/natartos_watchdog.stop"\n')
    g.run()
    assert ticks_before_act(g) <= 4 and 'the PC asked to stop' in g.log()


# -- round 5, rule B: a read-back mismatch is remembered on the goggles as state 'blocked' --------------

def test_read_back_mismatch_leaves_state_blocked_not_done(tmp_path):
    g = Goggles(tmp_path)
    g.put('sim/stuck', '1')
    g.hook(drop_client_at(2))
    g.run()
    assert len(g.writes()) == 1 and g.state() == 'blocked'


def test_pc_blocked_state_survives_the_watchdogs_stop(tmp_path):
    g = Goggles(tmp_path)
    g.hook(pc_blocked_at(1) + drop_client_at(2))
    g.run()
    assert g.writes() == [] and 'kill -9 700' in g.calls() and g.state() == 'blocked'


# -- defect D of live gate 5: the PC's keep-alive is the dead-man signal ---------------------------------
# adbd keeps the forwarded connection ESTABLISHED while the USB link is up, and the receiver's read counter
# grows with the goggles' own head tracking: "frames flowing" holds with no PC behind it.
EVERY_2 = '[ $(($1 % 2)) = 0 ] && touch "$ROOT/tmp/natartos_watchdog.alive"\n'


def test_keepalive_lost_acts_while_client_connected_and_counter_grows(tmp_path):
    g = Goggles(tmp_path)
    g.hook(FLOWING + '[ "$1" -le 10 ] && ' + EVERY_2)      # PC asleep from tick 10 on, link and client stay
    r = g.run()
    assert r.returncode == 0, r.stderr
    assert ticks_before_act(g) == 10 + 8 and 'no keep-alive from the PC for 8 s' in g.log()
    assert in_order(g.calls(), ORDER)
    assert g.writes() == [f'busybox devmem {BYTE} 8 0x01'] and g.state() == 'done'


def test_no_keepalive_ever_acts_after_grace_while_client_connected_and_counter_grows(tmp_path):
    g = Goggles(tmp_path)
    g.hook(FLOWING)
    r = g.run()
    assert r.returncode == 0, r.stderr
    assert ticks_before_act(g) == 5 and 'no keep-alive from the PC for 5 s' in g.log()
    assert in_order(g.calls(), ORDER)


def test_keepalives_arriving_never_act_whatever_the_counter_does(tmp_path):
    g = Goggles(tmp_path)
    # the counter grows on 3 ticks of every 7 and stands still on the others; a keep-alive every 2 ticks
    g.hook('[ $(($1 % 7)) -lt 3 ] && { ' + FLOWING.strip() + '; }\n' + EVERY_2)
    g.run(WD_MAX_TICKS=150)
    assert g.ticks() > 150
    assert not any(c.startswith('busybox pkill') for c in g.calls()) and g.writes() == []
    assert g.state() == 'watching' and 'keep-alive back' not in g.log()


def test_gap_of_15_s_that_ends_is_logged_once_and_does_not_act(tmp_path):
    g = Goggles(tmp_path)
    # keep-alives every 2 ticks, none from tick 11 to 27 (last at 10, back at 28: an 18 s gap)
    g.hook(FLOWING + '{ [ "$1" -le 10 ] || [ "$1" -ge 28 ]; } && ' + EVERY_2)
    g.run(WD_MAX_TICKS=50, WD_ALIVE_LOST=30)
    assert not any(c.startswith('busybox pkill') for c in g.calls())
    assert g.log().count('keep-alive back after') == 1 and 'keep-alive back after 18 s' in g.log()


# -- lane p131-b: the receiver runs with -b (holds the goggles' buttons) and ends itself on Back ------------
HUNG_WARNING = 'WARNING: the receiver did not end; the goggles buttons may stay held until power-off'
# deploy: the receiver running at the watchdog's start (pid 300) is an earlier one; deploy kills it and
# starts this session's at [6/6]. Only a receiver that started after the watchdog arms "receiver ended".
DEPLOY_RESTART = bridge_gone_at(1) + bridge_back_at(2)
STALE_CLIENT_DROPS_AT_3 = ('[ "$1" -ge 3 ] && { head -2 "$ROOT/proc/net/tcp" > "$ROOT/t.n"; '
                           'mv "$ROOT/t.n" "$ROOT/proc/net/tcp"; }\n')


def test_earlier_receiver_with_a_stale_client_killed_by_deploy_never_arms_the_rule(tmp_path):
    """Review b r1 #1: an earlier receiver (1.2.0 leftover, a session whose watchdog did not start) still
    holds an ESTABLISHED connection from a dead PC when this session's watchdog starts. Deploy kills it and
    starts its own 6 s later under keep-alives: the watchdog must not act in the middle of the deploy."""
    g = Goggles(tmp_path)
    g.hook(ALIVE + bridge_gone_at(3) + STALE_CLIENT_DROPS_AT_3 + bridge_back_at(9))
    g.run(WD_MAX_TICKS=30)
    assert not any(c.startswith('busybox pkill') for c in g.calls()), g.log()
    assert g.state() == 'watching' and 'receiver ended' not in g.log()


def test_earlier_receiver_with_a_client_that_ends_for_good_never_arms_the_rule(tmp_path):
    """--uninstall (or a deploy that fails before [6/6]) beside an earlier receiver with a client: that
    receiver predates the watchdog, so its end is the PC's own doing, never 'the receiver ended'."""
    g = Goggles(tmp_path)
    g.hook(ALIVE + bridge_gone_at(3))
    g.run(WD_MAX_TICKS=30)
    assert not any(c.startswith('busybox pkill') for c in g.calls()), g.log()
    assert 'receiver ended' not in g.log()


def test_back_on_the_waiting_screen_before_any_client_is_undone_by_the_watchdog(tmp_path):
    """Adversary b r1 F2: Back while the bridge waits for the PC's first connection ends it with no client
    ever seen; keep-alives keep every other rule off. The watchdog still brings stock back within seconds."""
    g = Goggles(tmp_path, client=False)
    g.hook(ALIVE + bridge_gone_at(1) + bridge_back_at(5) + bridge_gone_at(15))
    g.run(WD_MAX_TICKS=40)
    log = g.log()
    assert 'acting: the receiver ended on the goggles' in log, log[-600:]
    assert ticks_before_act(g) <= 15 + 3 and g.state() == 'done'
    assert in_order(g.calls(), ORDER)


def test_receiver_ended_acts_within_3_s_while_keepalives_continue(tmp_path):
    g = Goggles(tmp_path)
    # deploy kills the earlier receiver (tick 1) and starts this session's (tick 2); client and frames, the
    # PC's keep-alive every tick; Back at tick 6 ends the receiver
    g.hook(FLOWING + ALIVE + DEPLOY_RESTART + bridge_gone_at(6))
    r = g.run()
    assert r.returncode == 0, r.stderr
    assert 'acting: the receiver ended on the goggles' in g.log()
    assert 6 < ticks_before_act(g) <= 6 + 3
    assert in_order(g.calls(), ORDER)
    assert g.writes() == [f'busybox devmem {BYTE} 8 0x01'] and g.state() == 'done'
    assert HUNG_WARNING not in g.log()


def test_receiver_ended_acts_when_the_client_goes_with_it(tmp_path):
    g = Goggles(tmp_path)
    # the forward's connection closes with the receiver; the PC still sends keep-alives (it reads the end)
    g.hook(ALIVE + FLOWING + DEPLOY_RESTART + bridge_gone_at(4)
           + '[ "$1" -ge 4 ] && { head -2 "$ROOT/proc/net/tcp" > "$ROOT/t.n"; mv "$ROOT/t.n" "$ROOT/proc/net/tcp"; }\n')
    r = g.run()
    assert r.returncode == 0, r.stderr
    assert 'acting: the receiver ended on the goggles' in g.log()
    assert ticks_before_act(g) <= 4 + 3 and g.state() == 'done'


def test_receiver_ended_rule_never_fires_before_a_client_deploy_window(tmp_path):
    """Must-not-act guard (passes on the base too): deploy kills the earlier receiver and starts its own
    while this session's watchdog watches with no client yet."""
    g = Goggles(tmp_path, client=False)
    g.hook(ALIVE + bridge_gone_at(2) + bridge_back_at(5))
    g.run(WD_MAX_TICKS=30)
    assert g.ticks() > 30
    assert not any(c.startswith('busybox pkill') for c in g.calls()) and g.writes() == []
    assert g.state() == 'watching' and 'receiver ended' not in g.log()


def test_receiver_ended_rule_never_fires_in_an_uninstall_session(tmp_path):
    """--uninstall: take_guard starts a fresh watchdog (no client in this session), then kills the receiver
    for good; that watchdog must not act on the missing receiver (the uninstall's own stop follows)."""
    g = Goggles(tmp_path, client=False)
    g.hook(ALIVE + bridge_gone_at(2))
    g.run(WD_MAX_TICKS=30)
    assert g.ticks() > 30
    assert not any(c.startswith('busybox pkill') for c in g.calls())
    assert g.state() == 'watching' and 'receiver ended' not in g.log()


def test_hung_receiver_warns_once_and_the_restore_still_runs(tmp_path):
    g = Goggles(tmp_path)
    g.put('sim/bridge_hung', '1')                           # kill -9 leaves the pid (process stuck in the kernel)
    g.hook(drop_client_at(2))
    r = g.run()
    assert r.returncode == 0, r.stderr
    log = g.log()
    assert log.count(HUNG_WARNING) == 1
    assert log.index(HUNG_WARNING) < log.index('receiver stopped')
    assert in_order(g.calls(), ORDER)
    assert sum(c.startswith('busybox pkill') for c in g.calls()) == 1      # never loops on the kill
    assert g.writes() == [f'busybox devmem {BYTE} 8 0x01'] and g.state() == 'done'
    lines = g.read('sim/calls').splitlines()
    pk = next(i for i, c in enumerate(lines) if c.startswith('busybox pkill'))
    k7 = next(i for i, c in enumerate(lines) if c.startswith('kill -9 700'))
    assert sum(c.startswith('sleep') for c in lines[pk:k7]) == 2            # the 2 s wait, no more
