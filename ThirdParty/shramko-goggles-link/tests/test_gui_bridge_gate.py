"""Train GUI lane B: the Goggles 2 / Integra gate.

B0 (lead 24 decision 2): a device the flag would send to the bridge path, run WITHOUT --experimental-bridge, is
told it was identified as a Goggles 2 / Integra (by its USB name, or by its USB layout when the name says no model:
the real Integra shows as e3t-<serial>, docs/wip/goggles2-live.md) and that an experimental path exists (window: the
"Start Goggles 2 / Integra" button; console: --experimental-bridge). Nothing is sent to it and nothing is deployed:
the refusal comes from the same place as before (Goggles.open -> NotGoggles3 -> Fatal). An N3 (a named model the
flag refuses too) keeps the 1.4.0 text and is never pointed at the bridge path.
"""
import pytest

import device_profiles
import shramko_goggles_link as sl
from test_launcher_passes_tuning import REAL_REACH, rig  # noqa: F401 - rig is a fixture

INTEGRA_BUS = 'DJI Goggles Integra-1A2B3C4D5E6F'
GOGGLES2_BUS = 'DJI Goggles 2-6F5E4D3C2B1A'
REAL_INTEGRA_BUS = 'e3t-5VPDKCA00399NQ'            # the bus name our Integra reports (live, 2026-12-04)
BRIDGE_LAYOUT = {0: 'rndis', 2: 'storage', 3: 'bulk', 4: 'bulk', 5: 'bulk', 6: 'bulk', 7: 'bulk'}


@pytest.mark.parametrize('bus, start', [
    (INTEGRA_BUS, 'DJI Goggles Integra found on USB: identified as a DJI Goggles Integra by its USB name.'),
    (GOGGLES2_BUS, 'DJI Goggles 2 found on USB: identified as a DJI Goggles 2 by its USB name.'),
    (REAL_INTEGRA_BUS, 'The DJI device e3t-5VPDKCA00399NQ found on USB: identified as a DJI Goggles 2 / Goggles '
                       'Integra by its USB layout (its USB name does not say which).')])
def test_no_flag_text_names_the_model_and_the_experimental_path(bus, start):
    code, verdict = device_profiles.classify_usb(bus, BRIDGE_LAYOUT)
    assert verdict == 'not_zv902'
    assert device_profiles.dispatch(code, verdict, experimental=False) == 'refused'      # without the flag
    assert device_profiles.dispatch(code, verdict, experimental=True) == 'bridge'        # what the text points at
    text = sl.not_goggles3_text(bus, code)
    assert text.startswith(start + '\n')
    assert 'Nothing was sent to them and their USB driver was not changed.' in text
    assert '"Start Goggles 2 / Integra" button' in text                                   # window
    assert 'run again with %s' % device_profiles.BRIDGE_FLAG in text                       # console
    assert '--goggles <its name>' in text
    assert device_profiles.SUPPORTED_TEXT not in text      # "works with Goggles 3 only" would contradict the path


def test_n3_is_not_pointed_at_the_bridge():
    code, verdict = device_profiles.classify_usb('GogglesN3-FAKE01', BRIDGE_LAYOUT)
    assert (code, device_profiles.dispatch(code, verdict, experimental=True)) == ('zv300', 'refused')
    text = sl.not_goggles3_text('GogglesN3-FAKE01', code)
    assert text.startswith('DJI Goggles N3 found on USB. It is not a DJI Goggles 3, so this program leaves it as it is.')
    assert device_profiles.BRIDGE_FLAG not in text and 'Integra' not in text


def test_run_without_the_flag_on_an_integra_refuses_with_the_new_text_and_sends_nothing(rig):  # noqa: F811
    """The real reach_service_mode: Goggles.open sees an Integra by its bus name and raises NotGoggles3 (no packet
    is sent before that: PnP data only); the launcher stops with the B0 text, nothing deployed, no sender."""
    mp = rig.monkeypatch
    mp.setattr(sl, 'reach_service_mode', REAL_REACH)

    def integra(*a, **k):
        rig.calls.append('gate')
        raise rig.goggles_usb.NotGoggles3(REAL_INTEGRA_BUS, None)      # what Goggles.open raises for e3t-<serial>
    mp.setattr(rig.goggles_usb.Goggles, 'open', staticmethod(integra))
    rig.winpnp.list_goggles = lambda: [{'mi': 0}]
    rig.winpnp.mode = lambda nodes: 'stock'
    rig.winpnp.goggles_name = lambda nodes: REAL_INTEGRA_BUS
    with pytest.raises(sl.Fatal) as e:
        rig.main('--latprobe', '10', '--latprobe-dir', str(rig.tmp))
    text = str(e.value)
    assert 'identified as a DJI Goggles 2 / Goggles Integra' in text and device_profiles.BRIDGE_FLAG in text
    assert 'gate' in rig.calls
    for step in ('deploy', 'eyepiece_pc.run', 'stop_receiver', 'bind_winusb_elevated'):
        assert step not in rig.calls


# -- B3: the "Start Goggles 2 / Integra" button, B4: the N3 readiness report (gui/goggles.py) ----------------------
# Without the risk box nothing is called (not even the USB list); with it the options are exactly
# ['--experimental-bridge'] (+ ['--goggles', <bus name>] when two DJI devices are on USB), never with web360/play360;
# the launcher's bridge_path() / device_profiles.dispatch decide the path from there, the window adds none.

@pytest.mark.parametrize('ack', [False, None, 'true', 1, 'yes', [True], {}])
def test_no_risk_box_nothing_called(ack):
    from test_gui_goggles import FakeSession, make_api
    called = []
    api, session = make_api(None, session=FakeSession())
    api._pnp = lambda: called.append('pnp') or []
    assert api.start_bridge(ack)['error']['code'] == 'risk_not_accepted'
    assert api.n3_report(ack)['error']['code'] == 'risk_not_accepted'
    # u161-ux S1: start_bridge reads the USB list once (read-only) to see whether the goggles need the box (an
    # Integra does not); an empty list = unknown goggles = the box is needed; nothing is started either way
    assert session.calls == [] and called in ([], ['pnp'])


def test_one_device_options_are_exactly_the_flag():
    from test_gui_goggles import integra_nodes, make_api
    api, session = make_api(integra_nodes())
    assert api.start_bridge(True) == {'ok': True, 'kind': 'bridge'}
    assert session.calls == [('bridge', ['--experimental-bridge'])]
    assert sl.check_argv(session.calls[0][1]) is None


def test_goggles3_and_integra_the_integra_is_named(monkeypatch):
    import winpnp
    from test_gui_goggles import INTEGRA_BUS, make_api, two_devices
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    nodes = two_devices()
    api, session = make_api(nodes)
    api.start_bridge(True)
    assert session.calls == [('bridge', ['--experimental-bridge', '--goggles', INTEGRA_BUS])]
    opts = session.calls[0][1]
    assert sl.check_argv(opts) is None and not {o.partition('=')[0] for o in opts} & set(sl.NOT_WITH_BRIDGE)
    # what the launcher does with that name: pick_device takes the Integra (not the Goggles 3 that would win
    # without --goggles) and dispatch sends it to the bridge path; the Goggles 3 alone would stay on 'receiver'
    dev = winpnp.pick_device(nodes, bus_name=INTEGRA_BUS)
    assert device_profiles.dispatch(dev['code'], dev['verdict'], experimental=True) == 'bridge'
    assert winpnp.pick_device(nodes)['bus_name'] != INTEGRA_BUS


def test_the_chosen_row_wins_and_two_candidates_need_a_choice(monkeypatch):
    from test_gui_goggles import G3_BUS, integra_nodes, make_api, two_devices
    monkeypatch.delenv('SHRAMKO_GOGGLES', raising=False)
    api, session = make_api(two_devices())
    api.select(G3_BUS)                       # the launcher sends a Goggles 3 to its own 1.3.1 path, as on the console
    api.start_bridge(True)
    # u161-ux C1: no bridge row chosen (the box was ticked): the consent goes along; the launcher sends a Goggles 3
    # to its own path, where the consent means nothing
    assert session.calls == [('bridge', ['--experimental-bridge', '--goggles', G3_BUS, '--goggles2-consent'])]
    nodes = integra_nodes('6&AA&0&1', 'e3t-AAAA', 'd4') + integra_nodes('6&BB&0&2', 'e3t-BBBB', 'e5')
    api2, s2 = make_api(nodes)
    assert api2.start_bridge(True)['error']['code'] == 'choose' and s2.calls == []
    api2.select('e3t-BBBB')
    api2.start_bridge(True)
    assert s2.calls == [('bridge', ['--experimental-bridge', '--goggles', 'e3t-BBBB'])]


def test_usb_list_failure_leaves_the_choice_to_the_launcher():
    from test_gui_goggles import make_api

    def broken():
        raise OSError('SetupDi failed')
    api, session = make_api(None)
    api._pnp = broken
    api.start_bridge(True)
    # bridge.wait_for_device's one-device rule; u161-ux C1: goggles the list cannot name, ticked box = consent
    assert session.calls == [('bridge', ['--experimental-bridge', '--goggles2-consent'])]


def test_the_launchers_refusal_reaches_the_window_unchanged():
    from gui import jsapi as js
    from test_gui_goggles import FakeSession, make_api
    busy = js.fail('busy', 'A session is already running. Stop it first.')
    api, session = make_api([], session=FakeSession(result=busy))
    assert api.start_bridge(True) == busy and api.n3_report(True) == busy


def test_n3_report_options_are_exactly_the_flag():
    from test_gui_goggles import make_api, two_devices
    api, session = make_api(two_devices())
    api.select('Goggles3-753XN9N702FSPF')
    assert api.n3_report(True) == {'ok': True, 'kind': 'n3_report'}
    assert session.calls == [('n3_report', ['--experimental-n3-report'])]   # its own USB list: never --goggles
    assert sl.N3_REPORT_FLAG == '--experimental-n3-report' and sl.check_argv(session.calls[0][1]) is None
