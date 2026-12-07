"""Lane t3-a stage 4: the launcher passes `--web360`, `--web360-fov`, `--web360-hook` to the sender unchanged,
refuses wrong values before the instance guard, adb, USB or the goggles, and closes the browser in its finally.

main() runs in-process on the rig of test_launcher_passes_tuning (fake adb, fake deploy, fake sender run); the
launcher is never started as a program (RULE 2).
"""
import pytest

import eyepiece_pc as ep_pc
import shramko_goggles_link as sl
from test_launcher_passes_tuning import DEVICE_STEPS, rig  # noqa: F401 - the fixture
from test_t2w_fix1 import GOGGLES


@pytest.fixture(autouse=True)
def chrome(monkeypatch):
    import web360.browser
    monkeypatch.setattr(web360.browser, 'find_browser', lambda: 'C:/fake/chrome.exe')


def _refused(rig, code, words):  # noqa: F811
    text = code if isinstance(code, str) else '\n'.join(rig.out)
    assert code == 2 or isinstance(code, str), (code, rig.out)
    for w in words:
        assert w in text, rig.out
    assert 'nothing was started' in text, rig.out
    touched = [c for c in rig.calls if c in DEVICE_STEPS or c in GOGGLES]
    assert touched == [], 'a device step ran: %s' % touched


def test_options_are_known_and_pass_as_name_value():
    for argv in (['--web360'], ['--web360=youtube'], ['--web360-fov', '80'], ['--web360-hook=off'],
                 ['--web360=https://deovr.com/00ypyv', '--web360-fov=90', '--web360-hook', 'off']):
        assert sl.check_argv(argv) is None, argv
    assert sl.stream_options(['--web360']) == ['--web360=deovr']
    assert sl.stream_options(['--web360=youtube', '--web360-fov', '80', '--web360-hook', 'off']) == [
        '--web360=youtube', '--web360-fov=80', '--web360-hook=off']
    assert sl.stream_options(['--web360=https://deovr.com/00ypyv']) == ['--web360=https://deovr.com/00ypyv']
    with pytest.raises(SystemExit, match='given twice'):
        sl.stream_options(['--web360', '--web360=youtube'])
    with pytest.raises(SystemExit, match='needs a value'):
        sl.stream_options(['--web360-fov'])
    assert sl.check_argv(['--web360-fovv=3']) == '--web360-fovv=3'     # exact names only


@pytest.mark.parametrize('spaced', [True, False])
def test_options_reach_the_sender_unchanged_and_the_browser_closes_at_the_end(rig, spaced):  # noqa: F811
    stops = []
    rig.monkeypatch.setattr(ep_pc, 'web360_stop', lambda args: stops.append((args, list(rig.calls))))
    argv = ['--web360=youtube'] + (['--web360-fov', '90', '--web360-hook', 'off'] if spaced
                                   else ['--web360-fov=90', '--web360-hook=off'])
    assert rig.main(*argv) is None
    sender_argv = rig.argvs[-1]
    for opt in ('--web360=youtube', '--web360-fov=90', '--web360-hook=off'):
        assert opt in sender_argv
    args = rig.runs[-1]
    assert (args.web360, args.web360_fov, args.web360_hook, args.headtrack) == ('youtube', 90.0, 'off', True)
    assert len(stops) == 1 and stops[0][0] is args
    assert 'eyepiece_pc.run' in stops[0][1]


def test_bare_flag_reaches_the_sender_as_deovr(rig):  # noqa: F811
    assert rig.main('--web360') is None
    assert '--web360=deovr' in rig.argvs[-1]
    assert (rig.runs[-1].web360, rig.runs[-1].web360_fov, rig.runs[-1].web360_hook) == ('deovr', 70.0, 'on')


def test_browser_closes_when_setup_fails(rig):  # noqa: F811
    stops = []
    rig.monkeypatch.setattr(ep_pc, 'web360_stop', lambda args: stops.append(args))

    def boom(*a, **k):
        raise sl.Fatal('setup failed')
    rig.monkeypatch.setattr(rig.deploy, 'deploy', boom)
    with pytest.raises(sl.Fatal):
        rig.main('--web360')
    assert len(stops) == 1


@pytest.mark.parametrize('argv, words', [
    (('--web360=not a site',), ['--web360 must be deovr, youtube or a web address']),
    (('--web360', '--play360=a.mp4'), ['cannot run together']),
    (('--web360', '--web360-fov=500'), ['--web360-fov must be between 20 and 120']),
    (('--web360', '--web360-hook=maybe'), ['--web360-hook']),
    (('--web360=',), ['--web360 needs a value']),
])
def test_wrong_values_are_refused_before_the_goggles(rig, argv, words):  # noqa: F811
    _refused(rig, rig.main(*argv), words)


def test_no_chrome_or_edge_is_refused_before_the_goggles(rig):  # noqa: F811
    import web360.browser
    rig.monkeypatch.setattr(web360.browser, 'find_browser', lambda: None)
    _refused(rig, rig.main('--web360=youtube'), ['needs Google Chrome or Microsoft Edge'])


def test_help_names_the_options():
    text = sl.usage()
    for word in ('--web360[=deovr|youtube|<address>]', '--web360-fov', '--web360-hook=off'):
        assert word in text
    part = text[text.index('--web360'):text.index('--about')].replace('--web360-predict-ms', '--web360-predict')
    for banned in ('latency', 'ms', 'instant', 'perfect', 'guarantee'):   # option names are not claims (chat 21)
        assert banned not in part.lower(), banned
