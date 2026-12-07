"""Train GUI lead contract: the JS API surface, the opt-in --gui dispatch, and the unchanged console start.

No stream, no USB, no adb, no goggles: main() is stopped by a sentinel at its first step after the dispatch
(start_log), and the window launcher is replaced by a recorder.
"""
import json
from pathlib import Path

import pytest

import gui
import gui.jsapi as js
import shramko_goggles_link as sl

ROOT = Path(__file__).resolve().parent.parent

PLANNED = {
    'home': {'start': '(self, opts)', 'stop': '(self)', 'status': '(self)', 'stats': '(self)',
             'environment': '(self)', 'monitors': '(self)', 'get_settings': '(self)',
             'set_settings': '(self, values)', 'about': '(self)', 'uninstall': '(self)',
             'restore_usb': '(self)', 'open_logs': '(self)',
             'quality_plan': '(self, preset)'},                                    # u161-quality B1 item 1 (lead 28)
    'goggles': {'devices': '(self)', 'select': '(self, bus_name)', 'watch_web360': '(self, target, fov)',
                'play360': '(self, path)', 'pose': '(self)', 'start_bridge': '(self, risk_ack)',
                'n3_report': '(self, risk_ack)'},
    'report': {'build': '(self, trigger)', 'toggle': '(self, group)', 'set_note': '(self, text, contact)',
               'preview': '(self)', 'send': '(self)'},
    'sim': {'links': '(self)', 'open': '(self, kind)', 'state': '(self)'},          # lane D (lead 25)
    'community': {'feed': '(self)', 'open': '(self, url)',                          # lane D (lead 25)
                  'build_with_us': '(self, problem)'},                             # u161-ux S2 item 9
    'update': {'state': '(self)', 'open': '(self, where)'},                         # lane gui-andrey (lead 26)
}
SESSION = {'run_session': '(self, kind, options)', 'clean_stop': '(self, reason)', 'busy': '(self)'}


# -- the JS API surface -------------------------------------------------------------------------------------

def test_namespaces_expose_exactly_the_planned_methods():
    assert set(js.NAMESPACES) == set(PLANNED)
    for ns, cls in js.NAMESPACES.items():
        assert js.public_methods(cls) == PLANNED[ns], ns


def test_session_contract_has_the_s1_exit_path():
    assert js.public_methods(js.Session) == SESSION
    assert 'window' in js.STOP_REASONS and 'button' in js.STOP_REASONS and 'signal' in js.STOP_REASONS


def test_lane_methods_are_unimplemented_in_the_contract():
    for cls in (*js.NAMESPACES.values(), js.Session):
        obj = cls()
        for name, sig in js.public_methods(cls).items():
            n = sig.count(',')      # arguments after self
            with pytest.raises(NotImplementedError):
                getattr(obj, name)(*([None] * n))


def test_desktop_wires_namespaces_and_closing_runs_clean_stop():
    calls = []

    class S(js.Session):
        def clean_stop(self, reason):
            calls.append(reason)
            return js.ok(clean=True, text='')

    d = js.Desktop(js.HomeApi(), js.GogglesApi(), js.ReportApi(), S(), version='9.9.9')
    assert isinstance(d.home, js.HomeApi) and isinstance(d.goggles, js.GogglesApi) and isinstance(d.report, js.ReportApi)
    assert js.public_methods(js.Desktop) == {'api_version': '(self)', 'version': '(self)', 'closing': '(self)'}
    assert d.api_version() == js.API_VERSION and d.version() == '9.9.9'
    assert d.closing() is True and calls == ['window']


def test_result_shapes():
    assert js.ok(a=1) == {'ok': True, 'a': 1}
    assert js.fail('busy', 'x') == {'ok': False, 'error': {'code': 'busy', 'text': 'x'}}


def test_constants_match_the_cores_they_mirror():
    import feedback
    assert set(js.REPORT_TRIGGERS) == set(feedback.TRIGGERS)
    assert set(js.REPORT_GROUPS) == set(feedback.GROUPS)
    assert js.DEOVR_COUNT_PATH.startswith('/go/deovr?from=goggles-app')


def test_jsapi_imports_no_window_toolkit():
    text = (ROOT / 'gui' / 'jsapi.py').read_text(encoding='utf-8') + (ROOT / 'gui' / '__init__.py').read_text(encoding='utf-8')
    assert 'import webview' not in text and 'import usb' not in text


def test_manifest_screens_match_the_shell_sections():
    m = json.loads((ROOT / 'gui' / 'ui' / 'manifest.json').read_text(encoding='utf-8'))
    shell = (ROOT / 'gui' / 'ui' / 'shell.html').read_text(encoding='utf-8')
    ids = [s['id'] for s in m['screens']]
    assert len(ids) == 10 and len(set(ids)) == 10            # lane D (lead 25): + sim, community
    for s in m['screens']:
        assert f'id="scr-{s["id"]}"' in shell and f'data-nav="{s["id"]}"' in shell
        assert s['lane'] in ('A', 'B', 'C', 'D') and s['file'].startswith('screens/')


def test_spec_lists_the_gui_package_and_its_files():
    spec = (ROOT / 'packaging' / 'ShramkoGogglesLink-Setup.spec').read_text(encoding='utf-8')
    assert "hiddenimports += ['gui', 'gui.jsapi']" in spec
    assert "'gui', 'ui'" in spec and "collect_submodules('webview')" in spec
    assert 'pywebview' in (ROOT / 'requirements-gui.txt').read_text(encoding='utf-8')


# -- the launcher dispatch ----------------------------------------------------------------------------------

class _Console(Exception):
    """Raised where the console start continues (start_log): proof the console path was taken unchanged."""


@pytest.fixture
def rig(monkeypatch):
    seen = {'launch': []}

    def launch(argv):
        seen['launch'].append(list(argv))
        return 0

    def console(*a, **k):
        raise _Console()

    def forbidden(*a, **k):
        raise AssertionError('reached the instance guard / goggles')

    monkeypatch.setattr(gui, 'launch', launch)
    monkeypatch.setattr(sl, 'start_log', console)
    monkeypatch.setattr(sl, 'take_instance_guard', forbidden)
    monkeypatch.setattr(sl, 'bind_winusb_elevated', forbidden)
    return seen


def _main(monkeypatch, argv):
    monkeypatch.setattr(sl.sys, 'argv', ['shramko_goggles_link.py', *argv])
    sl.main()


def test_gui_and_cli_are_known_options():
    assert sl.check_argv(['--gui']) is None and sl.check_argv(['--cli']) is None
    assert '--gui' in sl.usage() and '--cli' in sl.usage()


def test_gui_goes_to_the_window_before_anything_else(rig, monkeypatch):
    with pytest.raises(SystemExit) as e:
        _main(monkeypatch, ['--gui', '--preset', 'fps'])
    assert e.value.code == 0
    assert rig['launch'] == [['--preset', 'fps']]


def test_gui_with_cli_is_refused_and_starts_nothing(rig, monkeypatch):
    with pytest.raises(SystemExit) as e:
        _main(monkeypatch, ['--gui', '--cli'])
    assert 'cannot be combined' in str(e.value.code)
    assert rig['launch'] == []


@pytest.mark.parametrize('argv', [[], ['--cli']])
def test_no_option_and_cli_keep_the_console_start(rig, monkeypatch, argv):
    monkeypatch.setattr(sl, 'window_default', lambda: False)   # lead 25: no option = the window on Windows only
    with pytest.raises(_Console):
        _main(monkeypatch, argv)
    assert rig['launch'] == []


def test_cli_reaches_no_stream_option():
    assert '--cli' not in sl.stream_options(['--cli', '--preset', 'fps'])


def test_window_missing_says_so_and_touches_nothing(monkeypatch, capsys):
    import builtins
    real = builtins.__import__

    def no_host(name, *a, **k):
        if name == 'gui' and a and a[2] and 'host' in a[2]:
            raise ImportError('no host yet')
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, '__import__', no_host)
    assert gui.launch(['--preset', 'fps']) == 2
    assert 'not in this build' in capsys.readouterr().out
