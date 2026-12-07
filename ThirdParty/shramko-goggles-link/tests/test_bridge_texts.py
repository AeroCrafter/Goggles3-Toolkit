"""Lane t4-c, stage S6: the user texts of the Goggles 2 bridge path.

Pins the wording rules: the help lists --fps=60|100 only and the probe flag and has no "Integra"; the ready text
says "first frame sent" and never "showing"; the stop texts say what the program did and nothing about what the
goggles do; no banned phrases; the licence note says what the lead worded; no README or site file is part of
the branch. Pure text checks, no goggles, no USB.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT))

import bridge_goggles2 as bridge  # noqa: E402
import shramko_goggles_link as sl  # noqa: E402

BANNED = ('no root', 'fully reversible', 'no permanent modification')
GOGGLES_VERBS = re.compile(r'goggles (show|display|are showing|will show|work)', re.I)


def reporter_lines(event, **fields):
    """Run one engine event through the Reporter and return what it said."""
    said = []
    r = bridge.Reporter(said.append, lambda line: None)
    getattr(r, 'on_' + event)(dict(event=event, **fields))
    return said


def test_help_lists_fps_60_and_100_only_and_the_probe_flag():
    text = sl.usage()
    assert 'Integra' not in text
    assert '--fps=60|100' in text
    assert '75' not in text.split('--experimental-bridge')[1].split('--about')[0]
    assert '--bridge-probe' in text


def test_help_has_no_banned_phrase():
    low = sl.usage().lower()
    assert not [b for b in BANNED if b in low]


def test_ready_text_says_first_frame_sent_not_showing():
    assert 'first frame' in bridge.READY_TEXT and 'sent' in bridge.READY_TEXT
    assert 'showing' not in bridge.READY_TEXT.lower()
    lines = reporter_lines('streaming')
    assert any('first frame' in s for s in lines)
    assert not any('showing your screen' in s for s in lines)


def test_frame_guard_text_says_what_the_program_did_only():
    lines = reporter_lines('frame_guard', wire_bytes=60000, frame_bytes=60000, limit=56000, dropped=1)
    text = ' '.join(lines)
    assert 'Stopped' in text and '60000' in text and '56000' in text
    assert 'not sent' in text and 'nothing more was written' in text
    assert not GOGGLES_VERBS.search(text)
    assert 'was not sent.' not in text.replace('It was not sent,', '')      # the old "write ... not sent" line


def test_frame_dropped_text_says_what_the_program_did_only():
    lines = reporter_lines('frame_dropped', wire_bytes=60000, frame_bytes=60000, limit=56000, dropped=1)
    text = ' '.join(lines)
    assert '60000' in text and '56000' in text and 'not sent' in text and 'next keyframe' in text
    assert 'Stopped' not in text and not GOGGLES_VERBS.search(text)


def test_refusals_say_only_the_identity_request_was_sent():
    class Ident:
        text = 'E3T ZV999'
    assert 'Only the identity request was sent' in bridge.refused_text(Ident)
    assert 'Only the identity request was sent' in bridge.no_reply_text(3)


def test_busy_text_closes_assistant_and_says_nothing_was_sent():
    assert 'Close DJI Assistant 2, then start again' in bridge.BUSY_TEXT
    assert 'Nothing was sent' in bridge.BUSY_TEXT


def test_two_devices_text_asks_to_unplug_the_other_one():
    assert 'Unplug the other DJI device' in bridge.two_devices_text('x')


def test_no_text_promises_what_the_goggles_show_or_has_a_banned_phrase():
    texts = [bridge.READY_TEXT, bridge.BUSY_TEXT, bridge.EXPERIMENTAL_NOTICE, bridge.BUNDLE_HINT,
             bridge.refused_text(type('I', (), {'text': 'x'})), bridge.no_reply_text(3), bridge.two_devices_text('x')]
    for t in texts:
        low = t.lower()
        assert not [b for b in BANNED if b in low]
        assert 'latency' not in low and ' ms ' not in low


def test_assistant_line_says_the_program_does_not_close_it():
    src = (ROOT / 'shramko_goggles_link.py').read_text(encoding='utf-8')
    assert 'This program does not close it' in src


def test_licence_note_claims_no_compatibility():
    note = (ROOT / 'packaging' / 'licenses' / 'goggles-bridge-SOURCE.txt').read_text(encoding='utf-8')
    assert ('This program is licensed under AGPL-3.0-or-later. goggles-bridge is licensed under GPL-3.0 and is '
            'loaded at run time, unchanged, from the source named above. Section 13 of GPL-3.0 and section 13 of '
            'AGPL-3.0 describe how works under these two licences are combined.') in note
    assert 'is compatible' not in note


# The lane guard test_branch_touches_no_readme_or_site_file (the bridge LANE must not edit README or site files) was
# removed by the lead at the merge into train 3: there the release-texts lane edits README by design, and the test
# compared the whole branch with main (lead 22, 2026-12-04; CI run 47330627144).


def test_ctrl_c_stop_text_says_nothing_about_what_the_goggles_do():
    # t4-c review round 1, reviewer M1 / adversary m2 (a9)
    src = (ROOT / 'orchestrator' / 'bridge_goggles2.py').read_text(encoding='utf-8')
    assert 'by themselves' not in src and 'Virtual Flight screen' not in src
    assert bridge.STOP_TEXT.strip() == 'Stopped. Nothing more is sent to the goggles.'
    assert not GOGGLES_VERBS.search(bridge.STOP_TEXT)
    ctrl_c = src.split('except KeyboardInterrupt:', 1)[1].split('except', 1)[0]
    assert 'say(STOP_TEXT)' in ctrl_c
