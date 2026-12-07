"""F3 / U5 (lead 26, G8 B on 34af1f2 with a real DJI Goggles Integra): a Goggles 2 / Integra session ('bridge') gets
its own steps in the window. Before: it stayed on "Looking for the goggles · Step 1 of 5", added "Switch the goggles on
and connect them..." after 20 s while the Integra was on USB, and never showed the picture, its numbers or Stop.

The lines below are the run log of the G8 B session (U:/Temp/goggles-video/train-gui/g8b/B4/run-20261204-235556.log,
leading spaces as there); no goggles, no launcher: Events is fed the lines the LineTap hands it.
"""
from gui import stream

RUN_LOG = """\
Experimental: DJI Goggles 2 / Goggles Integra path (--experimental-bridge). The goggles keep their firmware;
  this program sends them only the Virtual Flight handshake and the picture. No head tracking on this path.
bridge path: on (--experimental-bridge)
bridge path: device e3t-5VPDKCA00399NQ (USB\\VID_2CA3&PID_0020\\987654321ABCDEF) code None verdict not_zv902 -> bridge
Goggles on USB: stock e3t
  MI_00    driver=usbrndis6      problem=0  Remote NDIS based Internet Sharing Device #2
Other DJI devices on USB: none
Goggles seen on this PC before: none
Goggles 2 / Integra (by USB layout): picture at 100 fps, 32 Mbps, ddagrab + nvenc. Reads the identity first; only ZV900 / ZV901 get the picture.
[bridge] {'event': 'starting', 'resolution': '1920x1080', 'intra_refresh': True, 'multipass': 'qres', 'fps': 100}
[bridge] {'event': 'connected', 'attempt': 1}
On the goggles, open More > DJI Virtual Flight and leave that screen showing.
  The goggles answer, but outside that screen they do not take the picture. This window keeps waiting.
DJI Goggles Integra answered (E3T ZV901 AC Feb 27 2025|04:28:11). Starting the picture...
[bridge] {'event': 'ready', 'model': 'DJI Goggles Integra', 'identity': 'E3T ZV901 AC Feb 27 2025|04:28:11'}

READY: the first frame was sent to the goggles (no head tracking on this path).
Put the goggles on. Leave this window open; close it or press Ctrl+C to stop.

[bridge] {'event': 'streaming', 'encoder_pid': 50180, 'gpu_realtime': True}
[bridge] sent 49.1 fps | largest frame 43 KB | oversize 0 | guard 0 | usb send p95 9.52 ms
""".splitlines()
END_LOG = """\
[bridge] {'event': 'session_ended', 'frames': 1333, 'bytes': 14440346, 'discarded_bytes': 0}
[bridge] {'event': 'stopped'}

Stopped. Nothing more is sent to the goggles.
""".splitlines()


class Rec:
    def __init__(self):
        self.events = []

    def _emit(self, name, payload):
        self.events.append((name, payload))

    def of(self, name):
        return [p for n, p in self.events if n == name]


def _bridge():
    rec = Rec()
    ev = stream.Events(rec, 'bridge')
    ev.status('starting')
    ev.checks_passed()                   # the instance guard hook; review 28 R3: a bridge session stays 'starting'
    return rec, ev


def test_bridge_waits_with_the_virtual_flight_hint_never_the_usb_one():
    rec, ev = _bridge()
    assert rec.of('status')[-1]['step_id'] == 'starting'            # R3: the encoder test may still come (step 0)
    ev.line(RUN_LOG[[i for i, s in enumerate(RUN_LOG) if ': picture at ' in s][0]])   # the plan line: the wait
    looking = rec.of('status')[-1]
    assert looking['step_id'] == 'looking' and looking['steps_total'] == 3
    assert looking['hint'] == 'On the goggles open More > DJI Virtual Flight and keep that screen.'
    assert looking['usual_s'] == 1                                   # said now, not after the 20 s "slow" wait
    assert 'Switch the goggles on' not in looking['hint'] and 'service mode' not in looking['step']


def test_recorded_bridge_run_reaches_the_picture_with_numbers():
    rec, ev = _bridge()
    for line in RUN_LOG:
        ev.line(line)
    steps = [(p['state'], p['step_id']) for p in rec.of('status')]
    assert steps == [('starting', 'starting'), ('waiting', 'looking'), ('waiting', 'answered'),
                     ('picture', 'sending')]             # 1.6.1 (u161-f1): sent, never "confirmed"
    assert [p['step_n'] for p in rec.of('status')] == [0, 1, 2, 3]
    assert not any(p.get('hint') == stream.STEP_HINT['looking'] for p in rec.of('status'))
    # review 26 R3: the bridge counts no shown frames, so Details shows a dash, never "0 frames shown"
    assert rec.of('picture') == [{'capture': 'ddagrab', 'encoder': 'nvenc', 'fps': 100, 'shown': None}]
    stats = rec.of('stats')
    assert len(stats) == 1 and stats[0]['send_fps'] == 49.1 and stats[0]['line'].startswith('[bridge] sent 49.1 fps')
    names = [n for n, _ in rec.events]
    assert names.index('picture') < len(names) - 1 - names[::-1].index('stats')   # numbers after the picture


def test_bridge_stop_has_its_own_steps_and_lines():
    rec, ev = _bridge()
    for line in RUN_LOG:
        ev.line(line)
    ev.status('request')                 # Session._stop: the window's Stop
    ev.status('receiver')
    for line in END_LOG:
        ev.line(line)
    stop = [p for p in rec.of('status') if p['state'] == 'stopping']
    assert [(p['step_id'], p['step_n'], p['steps_total'], p['step']) for p in stop] == [
        ('request', 1, 2, 'Stopping the picture'), ('receiver', 2, 2, 'Closing the link to the goggles')]
    assert not any('receiver' in p['step'].lower() or 'own state' in p.get('hint', '') for p in stop)
    ev.status('service')                 # a Goggles 3 step never appears in a bridge session
    assert rec.of('status')[-1]['step_id'] == 'receiver'


def test_bridge_run_that_ends_by_itself_shows_the_stop_and_a_lost_cable_waits_for_usb():
    rec, ev = _bridge()
    for line in RUN_LOG:
        ev.line(line)
    ev.line('The goggles left USB (cable pulled or switched off). Waiting for them to come back...')
    usb = rec.of('status')[-1]
    assert (usb['state'], usb['step_id'], usb['hint']) == ('waiting', 'usb', stream.STEP_HINT['looking'])
    ev.line('The goggles are back on USB.')
    assert rec.of('status')[-1]['step_id'] == 'looking'
    ev.line('The picture is back.')
    assert rec.of('status')[-1]['state'] == 'picture'
    ev.line('Stopped. Nothing more is sent to the goggles.')
    assert rec.of('status')[-1]['state'] == 'stopping'


def test_r5_a_failed_usb_link_waits_for_virtual_flight_not_for_the_cable():
    rec, ev = _bridge()
    for line in RUN_LOG:
        ev.line(line)
    ev.line('The USB link ended (LIBUSB_ERROR_IO). Waiting for the goggles...')
    last = rec.of('status')[-1]
    assert (last['state'], last['step_id'], last['hint']) == ('waiting', 'looking', stream.BRIDGE_WAIT_HINT)


def test_r4_a_bridge_session_the_launcher_hands_to_the_goggles3_path_shows_the_goggles3_steps():
    # bridge_path() is False for a Goggles 3 (swapped in after the table was read): the 1.3.1 path runs in this session
    rec, ev = _bridge()
    ev.status('service')                 # WindowHooks.stream: stream_rounds begins with reach_service_mode
    last = rec.of('status')[-1]
    assert (last['step_id'], last['step_n'], last['steps_total'], last['step']) == (
        'service', 2, 5, 'Switching the goggles to service mode')
    assert last['hint'] == stream.FIRST_START_HINT and 'usual_s' not in last
    ev.line('Service mode is on. Installing the receiver')
    assert rec.of('status')[-1]['step_id'] == 'install'
    ev.line(RUN_LOG[-1])                 # a bridge line means nothing on that path
    assert rec.of('status')[-1]['step_id'] == 'install' and not rec.of('stats')


def test_goggles3_session_steps_are_unchanged():
    rec = Rec()
    ev = stream.Events(rec, 'picture')
    ev.checks_passed()
    assert rec.of('status')[-1]['hint'] == stream.STEP_HINT['looking'] and 'usual_s' not in rec.of('status')[-1]
    for line in RUN_LOG:                 # bridge lines mean nothing to a Goggles 3 session
        ev.line(line)
    assert [p['step_id'] for p in rec.of('status')] == ['looking'] and not rec.of('stats')
    ev.line('Goggles found on USB: Goggles3')
    assert rec.of('status')[-1]['step_id'] == 'service' and rec.of('status')[-1]['steps_total'] == 5
