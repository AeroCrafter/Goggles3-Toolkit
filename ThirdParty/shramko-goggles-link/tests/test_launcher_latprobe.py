"""T2-W W3 (request 8, contract 14): `--latprobe N --latprobe-dir DIR` is a normal launcher session.

Wrong values stop before the instance guard, adb, USB or the goggles; the probe clock starts with the picture
and the session then ends by the normal return (the sender's 'probe done'), so main()'s checked stop runs as
after Ctrl+C; GGL_LATPROBE_SESSION reaches the sender, which runs in this process.

The launcher is never started as a program: main() runs in-process on the rig of
test_launcher_passes_tuning.py (no USB, no adb, no goggles, no elevation).
"""
import time

import pytest

import shramko_goggles_link as sl
import eyepiece_pc
from test_launcher_passes_tuning import DEVICE_STEPS, rig  # noqa: F401 - the fixture


def _bad(tmp):
    d = str(tmp)
    missing = str(tmp / 'not-there')
    return [
        (['--latprobe', 'abc', '--latprobe-dir', d], 'number of seconds'),
        (['--latprobe', '0', '--latprobe-dir', d], 'more than 0'),
        (['--latprobe', '-3', '--latprobe-dir', d], 'more than 0'),
        (['--latprobe=nan', '--latprobe-dir=' + d], 'more than 0'),
        (['--latprobe', 'inf', '--latprobe-dir', d], 'more than 0'),
        (['--latprobe', '5'], 'go together'),
        (['--latprobe-dir', d], 'go together'),
        (['--latprobe', '5', '--latprobe-dir', missing], 'not an existing folder'),
        (['--latprobe', '5', '--latprobe-dir='], 'needs a value'),     # t2-w r2: an empty value of any key
        (['--latprobe', '5', '--latprobe-dir', d, '--latprobe', '6'], 'given twice'),
        (['--latprobe', '5', '--latprobe-dir', d, '--selfcheck'], 'does not go with --selfcheck'),
        (['--latprobe', '5', '--latprobe-dir', d, '--uninstall'], 'does not go with --uninstall'),
        (['--latprobe', '5', '--latprobe-dir', d, '--list-monitors'], 'does not go with --list-monitors'),
        (['--latprobe'], 'needs a value'),
    ]


@pytest.mark.parametrize('case', range(14))
def test_wrong_probe_values_stop_before_any_device_step(rig, case):  # noqa: F811
    argv, words = _bad(rig.tmp)[case]
    code = rig.main(*argv)
    assert isinstance(code, str), code
    assert words in code and 'nothing was started' in code
    assert [c for c in rig.calls if c in DEVICE_STEPS] == []      # not even the one-copy guard


def test_probe_clock_starts_with_the_picture_and_the_session_id_reaches_the_sender(rig):  # noqa: F811
    rig.monkeypatch.setenv(sl.LATPROBE_SESSION_ENV, 'sess-123')
    seen = {}

    def during(args):
        import os
        seen['env'] = os.environ.get(sl.LATPROBE_SESSION_ENV)
        assert args.latprobe == 7.5 and args.latprobe_dir == str(rig.tmp)
        rig.deploy.SESSION['receiver_started'] = True
        t = time.monotonic()
        args.on_picture('ddagrab', 'h264_nvenc', 100, {'shown': 30})
        seen['deadline'] = args.latprobe_deadline - t
        args.latprobe_deadline = 1.0                    # a later on_picture (pipeline restart) keeps the clock
        args.on_picture('ddagrab', 'h264_nvenc', 100, {'shown': 60})
        seen['kept'] = args.latprobe_deadline
    rig.during_run = during
    assert rig.main('--latprobe', '7.5', '--latprobe-dir', str(rig.tmp)) is None
    assert seen['env'] == 'sess-123'
    assert 7.4 <= seen['deadline'] <= 7.6
    assert seen['kept'] == 1.0
    assert any('session sess-123' in line for line in rig.logged)
    assert rig.calls.count('eyepiece_pc.run') == 1
    assert rig.calls[-1] == 'stop_receiver'           # main()'s finally: the checked stop, as after Ctrl+C


def test_without_probe_the_picture_sets_no_clock(rig):  # noqa: F811
    def during(args):
        args.on_picture('ddagrab', 'h264_nvenc', 100, {'shown': 30})
        assert getattr(args, 'latprobe_deadline', None) is None
    rig.during_run = during
    assert rig.main() is None


def test_probe_does_not_redeploy_after_the_goggles_went_away(rig):  # noqa: F811
    rig.monkeypatch.setattr(time, 'sleep', lambda s: None)

    def during(args):
        rig.deploy.SESSION['receiver_started'] = True
        if rig.calls.count('eyepiece_pc.run') == 1:
            raise eyepiece_pc.GogglesLost('cable out')
    rig.during_run = during
    assert rig.main('--latprobe', '5', '--latprobe-dir', str(rig.tmp)) is None
    assert rig.calls.count('eyepiece_pc.run') == 1
    assert rig.calls.count('reach_service_mode') == 1 and rig.calls.count('deploy') == 1
    assert rig.calls[-1] == 'stop_receiver'


def test_help_names_the_probe_keys_once():
    text = sl.usage()
    assert text.count('--latprobe <s> --latprobe-dir <dir>') == 1
