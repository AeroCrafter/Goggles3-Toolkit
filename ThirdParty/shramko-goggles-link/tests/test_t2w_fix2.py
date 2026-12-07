"""Lane t2-w-wiring, fix round 2 (review + adversary of be5ea81, HOLD).

M1: the launcher checks exactly the value the sender's argparse takes, before any goggles step: a key given twice,
an abbreviation (`--mon=`, `--latprobe-d=`), a key without a value or with an empty one, and a value the sender
refuses (`--fps=33`) all stop with "nothing was started"; `--monitor=NAME` is checked like `--monitor NAME`.
m1: the write check file has a unique name, a user's `.ggl_write_check` is left alone, and a probe file that cannot
be removed is logged without stopping the run.

Launcher main() runs in-process with every device step replaced (rig of test_launcher_passes_tuning).
No adb, USB or goggles."""
import os

import shramko_goggles_link as sl
from test_launcher_passes_tuning import DEVICE_STEPS, rig  # noqa: F401 - the fixture
from test_t2w_fix1 import GOGGLES, _unknown_monitor


def _refused(rig, code, words):  # noqa: F811
    text = code if isinstance(code, str) else '\n'.join(rig.out)
    for w in words:
        assert w in text, (code, rig.out)
    assert 'nothing was started' in text or 'unknown option' in text, (code, rig.out)
    touched = [c for c in rig.calls if c in DEVICE_STEPS or c in GOGGLES]
    assert touched == [], 'a device step ran: %s' % touched


# ---- M1: the value the sender takes is the value checked ------------------------------------------

def test_repeated_monitor_is_refused_before_the_goggles(rig):  # noqa: F811
    _unknown_monitor(rig)
    _refused(rig, rig.main('--monitor', '1', '--monitor', 'DELL U2419X'), ['--monitor is given twice'])


def test_repeated_monitor_in_mixed_forms_is_refused(rig):  # noqa: F811
    _unknown_monitor(rig)
    _refused(rig, rig.main('--monitor=1', '--monitor', 'DELL U2419X'), ['--monitor is given twice'])


def test_monitor_equals_form_unknown_is_refused(rig):  # noqa: F811
    _unknown_monitor(rig)
    code = rig.main('--monitor=DELL U2419X')
    assert code == 2, code
    _refused(rig, code, ['DELL U2419X', 'Monitors:'])


def test_monitor_abbreviations_do_not_reach_the_sender(rig):  # noqa: F811
    _unknown_monitor(rig)
    for argv in (('--mon=DELL U2419X',), ('--mon', 'DELL U2419X'), ('--monit=DELL',), ('--monitorx=1',),
                 ('--monitor', '1', '--mon=DELL U2419X')):
        rig.calls.clear()
        code = rig.main(*argv)
        assert isinstance(code, str) and 'unknown option' in code, (argv, code)
        assert [c for c in rig.calls if c in DEVICE_STEPS or c in GOGGLES] == [], argv


def test_monitor_without_value_is_refused(rig):  # noqa: F811
    for argv in (('--monitor',), ('--monitor', '--once')):
        _refused(rig, rig.main(*argv), ['--monitor needs a value'])


def test_monitor_with_empty_value_is_refused(rig):  # noqa: F811
    for argv in (('--monitor=',), ('--monitor', ''), ('--monitor', '  '), ('--monitor=  ',)):
        _refused(rig, rig.main(*argv), ['--monitor needs a value'])


def test_known_monitor_in_equals_form_goes_on(rig):  # noqa: F811
    _unknown_monitor(rig)
    rig.main('--monitor=1')
    assert 'eyepiece_pc.run' in rig.calls and rig.runs[0].monitor == '1'


def test_other_keys_given_twice_are_refused(rig):  # noqa: F811
    d = str(rig.tmp)
    for argv, key in ((('--fps=50', '--fps=100'), '--fps'),
                      (('--latprobe', '5', '--latprobe=6', '--latprobe-dir', d), '--latprobe'),
                      (('--latprobe', '5', '--latprobe-dir', d, '--latprobe-dir=' + d), '--latprobe-dir'),
                      (('--encoder=libx264', '--encoder=h264_nvenc'), '--encoder')):
        _refused(rig, rig.main(*argv), [key + ' is given twice'])


def test_latprobe_dir_abbreviation_does_not_reach_the_sender(rig):  # noqa: F811
    code = rig.main('--latprobe', '5', '--latprobe-dir', str(rig.tmp), '--latprobe-d=' + str(rig.tmp / 'x'))
    assert isinstance(code, str) and 'unknown option' in code, code
    assert [c for c in rig.calls if c in DEVICE_STEPS or c in GOGGLES] == []


def test_a_value_the_sender_refuses_stops_before_the_goggles(rig):  # noqa: F811
    for argv in (('--fps=33',), ('--encoder=bogus',), ('--frames=many',)):
        rig.calls.clear()
        rig.out.clear()
        code = rig.main(*argv)
        assert code == 2, (argv, code)
        _refused(rig, code, [argv[0].partition('=')[0]])


# ---- m1: write check file ---------------------------------------------------------------------------

def test_foreign_write_check_file_is_left_alone(tmp_path):
    (tmp_path / sl.WRITE_CHECK).write_text('mine', encoding='utf-8')
    assert sl.run_dir_unwritable(str(tmp_path)) == ''
    assert sorted(p.name for p in tmp_path.iterdir()) == [sl.WRITE_CHECK]
    assert (tmp_path / sl.WRITE_CHECK).read_text(encoding='utf-8') == 'mine'


def test_probe_file_that_cannot_be_removed_is_logged_not_fatal(tmp_path, monkeypatch):
    lines = []
    monkeypatch.setattr(sl, 'log_only', lines.append)

    def deny(p):
        raise PermissionError(13, 'Access is denied', p)
    monkeypatch.setattr(sl.os, 'remove', deny)
    why = sl.run_dir_unwritable(str(tmp_path))
    monkeypatch.undo()
    assert why == '', why
    assert len(lines) == 1 and 'could not remove' in lines[0] and 'Access is denied' in lines[0], lines
    left = [p.name for p in tmp_path.iterdir()]
    assert len(left) == 1 and left[0].startswith(sl.WRITE_CHECK) and left[0] != sl.WRITE_CHECK, left
    assert left[0] in lines[0]
    os.remove(tmp_path / left[0])
