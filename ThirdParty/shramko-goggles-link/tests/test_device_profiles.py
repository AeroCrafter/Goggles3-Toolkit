"""Stage 1 of t1-a: device registry lookups (contract 5)."""
import device_profiles as dp
import duml


def test_goggles3_supported_and_service_mode_allowed():
    p = dp.lookup('e3t_zv902')
    assert p.code == 'zv902'
    assert p.name == 'DJI Goggles 3'
    assert p.path == 'receiver'
    assert p.service_mode_allowed is True
    assert p.supported is True


def test_integra_bridge_never_service_mode():
    p = dp.lookup('WM170_ZV901')
    assert p.code == 'zv901'
    assert p.path == 'bridge'
    assert p.service_mode_allowed is False
    assert p.supported is False


def test_goggles2_bridge_never_service_mode():
    p = dp.lookup('zv900')
    assert p.code == 'zv900'
    assert p.path == 'bridge'
    assert p.service_mode_allowed is False
    assert p.supported is False


def test_n3_refused_with_issue_link():
    p = dp.lookup('e3t_zv300')
    assert p.code == 'zv300'
    assert p.path == 'refused'
    assert p.service_mode_allowed is False
    assert p.supported is False
    assert 'issues/7' in p.why


def test_unknown_refused():
    for dev in (None, '', 'wm260', 'zv902 zv901'):
        p = dp.lookup(dev)
        assert p.code is None, dev
        assert p.path == 'refused'
        assert p.service_mode_allowed is False
        assert p.supported is False


def test_duml_models_come_from_registry():
    assert duml.MODELS == dp.model_names()
    assert duml.model_name('e3t_zv902') == 'DJI Goggles 3'
    assert duml.model_name('zv300') == 'DJI Goggles N3'


# ---- stage 3: the model is decided from PnP data / USB descriptors before any packet ----

INTEGRA_LAYOUT = {0: 'rndis', 2: 'storage', 3: 'bulk', 4: 'bulk', 5: 'bulk', 6: 'bulk', 7: 'bulk'}
G3_STOCK = {3: 'bulk', 4: 'bulk', 5: 'bulk', 6: 'bulk', 7: 'bulk'}


def test_classify_usb_from_name_and_layout():
    assert dp.classify_usb('Goggles3-123ABC', G3_STOCK) == ('zv902', 'zv902')
    assert dp.classify_usb('Goggles 3', {0: 'serial', 2: 'adb'}) == ('zv902', 'zv902')
    # the layout of Goggles 2 / Integra wins over any name: never treated as Goggles 3
    # this Goggles 3 firmware shows the Integra's layout in stock mode: the bus name decides
    assert dp.classify_usb('Goggles3-753XN9N702FSPF', INTEGRA_LAYOUT) == ('zv902', 'zv902')
    assert dp.classify_usb('e3t-5VPDKCA00399NQ', INTEGRA_LAYOUT) == (None, 'not_zv902')
    assert dp.classify_usb('Goggles-XYZ', INTEGRA_LAYOUT) == (None, 'not_zv902')
    assert dp.classify_usb('GogglesIntegra-1', G3_STOCK) == ('zv901', 'not_zv902')
    assert dp.classify_usb('GogglesN3-1', G3_STOCK) == ('zv300', 'not_zv902')
    assert dp.classify_usb('Goggles2-1', G3_STOCK) == ('zv900', 'not_zv902')
    assert dp.classify_usb('Goggles30-1', G3_STOCK) == (None, 'unknown')
    assert dp.classify_usb('', G3_STOCK) == (None, 'unknown')


def _dev(serial, bus, layout):
    import winpnp
    parent = 'USB\\VID_2CA3&PID_0020\\' + serial
    out = [{'id': parent, 'mi': None, 'service': 'usbccgp', 'cls': 'USB', 'name': 'USB Composite Device',
            'bus_name': bus, 'problem': 0, 'parent': 'USB\\ROOT_HUB30\\X', 'location': f'Port_#000{serial[-1]}'}]
    names = {'rndis': ('usb_rndis', 'Net'), 'storage': ('USBSTOR', 'USB'), 'bulk': ('WinUSB', 'USB')}
    for mi, tag in layout.items():
        service, cls = names[tag]
        out.append({'id': f'USB\\VID_2CA3&PID_0020&MI_{mi:02d}\\8&{serial}&0', 'mi': mi, 'service': service,
                    'cls': cls, 'name': f'MI{mi:02d}', 'bus_name': '', 'problem': 0, 'parent': parent,
                    'location': ''})
    assert all(winpnp._ids(n['id'])[2] == n['mi'] for n in out)
    return out


def test_pick_device_prefers_goggles3_over_integra_listed_first():
    import winpnp
    nodes = _dev('INTEGRA1', 'Goggles-A', INTEGRA_LAYOUT) + _dev('G3SERIAL2', 'Goggles3-B', G3_STOCK)
    devs = winpnp.dji_devices(nodes)
    assert [(d['serial'], d['verdict']) for d in devs] == [('INTEGRA1', 'not_zv902'), ('G3SERIAL2', 'zv902')]
    assert winpnp.pick_device(nodes)['serial'] == 'G3SERIAL2'
    assert winpnp.pick_device(nodes, bus_name='Goggles-A')['serial'] == 'INTEGRA1'
    assert winpnp.pick_device(nodes, port='Port_#0002')['serial'] == 'G3SERIAL2'
    assert winpnp.pick_device(nodes, bus_name='nope') is None
    # a lone Integra is still taken (to be refused with a message), it is marked not_zv902
    assert winpnp.pick_device(_dev('INTEGRA1', 'Goggles-A', INTEGRA_LAYOUT))['verdict'] == 'not_zv902'


def test_both_stock_same_layout_picks_goggles3_in_either_order():
    import winpnp
    g3 = _dev('G3SERIAL2', 'Goggles3-753XN9N702FSPF', INTEGRA_LAYOUT)
    integra = _dev('INTEGRA1', 'e3t-5VPDKCA00399NQ', INTEGRA_LAYOUT)
    for nodes in (integra + g3, g3 + integra):
        assert winpnp.pick_device(nodes)['serial'] == 'G3SERIAL2'


def test_open_never_opens_a_device_known_as_another_model(monkeypatch):
    import goggles_usb
    import winpnp
    nodes = _dev('INTEGRA1', 'e3t-5VPDKCA00399NQ', INTEGRA_LAYOUT)
    nodes[4]['service'], nodes[4]['problem'] = '', 28         # MI_04 without a driver
    monkeypatch.setattr(goggles_usb.sys, 'platform', 'win32')
    monkeypatch.setattr(winpnp, 'usb_nodes', lambda present=True: nodes)
    opened = []
    monkeypatch.setattr(goggles_usb.Goggles, '_open_windows', classmethod(lambda cls, *a: opened.append(a)))
    try:
        goggles_usb.Goggles.open()
    except goggles_usb.NotGoggles3 as e:
        assert e.bus_name == 'e3t-5VPDKCA00399NQ'
    else:
        raise AssertionError('a device known as another model must not be opened')
    assert opened == []


def test_two_goggles3_need_a_choice():
    import winpnp
    nodes = _dev('G3SERIAL1', 'Goggles3-A', G3_STOCK) + _dev('G3SERIAL2', 'Goggles3-B', G3_STOCK)
    try:
        winpnp.pick_device(nodes)
    except dp.TwoGoggles as e:
        assert e.names == ['Goggles3-A', 'Goggles3-B']
    else:
        raise AssertionError('two Goggles 3 must not be picked silently')
    assert winpnp.pick_device(nodes, bus_name='Goggles3-B')['serial'] == 'G3SERIAL2'


def test_open_marks_links_from_pnp():
    import goggles_usb

    class L:
        pass
    links = [L(), L()]
    goggles_usb.Goggles._mark(links, None, 'not_zv902', 'Goggles-A')
    assert all(link.model_code == 'pnp:Goggles-A' for link in links)
    goggles_usb.Goggles._mark(links, 'zv902', 'zv902', 'Goggles3-B')
    assert all(link.model_code == 'zv902' for link in links)
    goggles_usb.Goggles._mark(links, None, 'unknown', 'X')
    assert all(link.model_code is None for link in links)


# --- stage 9: PC side ------------------------------------------------------------------------

# winusb.inf entries as a German Windows lists them (localized descriptions; issue #7, Timon-sys)
GERMAN_WINUSB_INF = [
    ('Billboard-Gerät', 'BILLBOARD', 'USB\\Class_11&SubClass_00&Prot_00'),
    ('WinUSB-Gerät', 'WINUSB', 'USB\\MS_COMP_WINUSB'),
    ('ADB-Gerät', 'ADB', 'USB\\Class_ff&SubClass_42&Prot_01'),
]


def test_inf_entry_matched_by_section_not_localized_name():
    import winpnp
    assert winpnp.pick_inf_entry(GERMAN_WINUSB_INF, 'WinUsb Device') == 1
    assert winpnp.pick_inf_entry(GERMAN_WINUSB_INF, 'ADB Device') == 2
    # Windows gave no section (detail call failed): the hardware id alone still finds it
    assert winpnp.pick_inf_entry([('WinUSB-Gerät', '', 'usb\\ms_comp_winusb')], 'WinUsb Device') == 0
    # a description equal to the English name but another section is not taken
    assert winpnp.pick_inf_entry([('WinUsb Device', 'OTHER', 'USB\\X')], 'WinUsb Device') is None


def test_dji_assistant_gets_wm_close_before_terminate(monkeypatch):
    import winpnp
    running = [[(11, 'DJI Assistant 2.exe', ''), (12, 'DJIService.exe', 'C:/Assistant/x')]]
    events = []

    def post(pids):
        events.append(('close', tuple(pids)))
        running[0] = [p for p in running[0] if p[0] != 11]     # the window closes, the service stays
        return 1

    def term(pid):
        events.append(('terminate', pid))
        running[0] = [p for p in running[0] if p[0] != pid]
        return True

    monkeypatch.setattr(winpnp, 'dji_assistant_processes', lambda: list(running[0]))
    monkeypatch.setattr(winpnp, '_post_wm_close', post)
    monkeypatch.setattr(winpnp, '_terminate', term)
    monkeypatch.setattr(winpnp.time, 'sleep', lambda s: None)
    assert winpnp.close_dji_assistant(log=lambda s: None, wait_s=0.01) == (2, 0)
    assert events == [('close', (11, 12)), ('terminate', 12)]


def _app():
    import os
    import sys
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root not in sys.path:
        sys.path.insert(0, root)
    import shramko_goggles_link
    return shramko_goggles_link


def test_selfcheck_absent_names_the_chosen_device():
    app = _app()
    assert "no device named 'NO-SUCH-DEVICE' is connected" in app.absent_text('NO-SUCH-DEVICE')
    assert 'not connected right now' in app.absent_text(None)


def test_unknown_flag_never_starts_a_run():
    app = _app()
    assert app.check_argv([]) is None
    assert app.check_argv(['--goggles', 'Goggles3-X', '--once', '--encoder=h264_nvenc', '--uninstall']) is None
    assert app.check_argv(['--about']) is None
    assert app.check_argv(['--frobnicate']) == '--frobnicate'
    assert app.check_argv(['--encoder', 'x']) == '--encoder'
