"""Train GUI lane A stage 3a, item 6 (plan section 13, U1): the window and the page show our icon. The pywebview
window gets packaging/icon/shramko-goggles-link.ico (title bar + taskbar), from source and from the bundle; the
http host serves the favicon and the shell's logo `shramko-goggles-link.png` under the token (window and fallback),
and /favicon.ico at the root for the browser's own request; the spec bundles both files at the same path."""
import sys
import types
from pathlib import Path

from gui import host
from test_gui_host import req

ROOT = Path(__file__).resolve().parent.parent
ICO = ROOT / 'packaging' / 'icon' / 'shramko-goggles-link.ico'
PNG = ROOT / 'packaging' / 'icon' / 'shramko-goggles-link.png'


def test_icon_file_from_source_and_from_the_bundle(monkeypatch, tmp_path):
    assert host.icon_file() == ICO.resolve() and host.icon_file('shramko-goggles-link.png') == PNG.resolve()
    bundled = tmp_path.joinpath(*host.ICON_DIR, 'shramko-goggles-link.ico')
    bundled.parent.mkdir(parents=True)
    bundled.write_bytes(b'ico')
    monkeypatch.setattr(sys, '_MEIPASS', str(tmp_path), raising=False)
    assert host.icon_file() == bundled                           # frozen: the bundle's copy first


def test_host_serves_favicon_and_logo_for_window_and_fallback():
    for api in (None, object()):
        s = host.UiServer(api=api).start()
        try:
            assert req(s, 'GET', s.base + 'favicon.ico') == (200, ICO.read_bytes())
            assert req(s, 'GET', '/favicon.ico') == (200, ICO.read_bytes())
            assert req(s, 'GET', s.base + 'shramko-goggles-link.png') == (200, PNG.read_bytes())
            assert req(s, 'GET', '/favicon.ico', host_header='evil.example:80')[0] == 403
            assert req(s, 'GET', '/shramko-goggles-link.png')[0] == 403   # anything else still needs the token
        finally:
            s.close()


class FakeEvent:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, fn):
        self.handlers.append(fn)
        return self


def test_window_gets_the_icon_and_stops_pushes_once_closed(monkeypatch):
    started, created = {}, []

    def create_window(title, url, **kw):
        w = types.SimpleNamespace(events=types.SimpleNamespace(closing=FakeEvent(), closed=FakeEvent()),
                                  evaluate_js=lambda js: None)
        created.append(w)
        return w

    fake = types.SimpleNamespace(create_window=create_window, start=lambda **kw: started.update(kw))
    monkeypatch.setitem(sys.modules, 'webview', fake)
    monkeypatch.setattr(host, 'set_app_id', lambda: started.setdefault('app_id', True))
    program = host.Program(session=None, desktop=None, bus=host.Bus())
    host.run_window(program, types.SimpleNamespace(url='http://127.0.0.1:1/t/'))
    assert started['icon'] == str(ICO.resolve()) and started['app_id'] is True
    sink = program.bus.sinks[0]
    for fn in created[0].events.closed.handlers:
        fn()
    assert sink.closed.is_set()


def test_app_id_only_from_source():
    assert host.set_app_id(frozen=True) is False


def test_spec_bundles_both_icon_files_in_lane_a_datas_block():
    spec = (ROOT / 'packaging' / 'ShramkoGogglesLink-Setup.spec').read_text(encoding='utf-8')
    block = spec.split('# --- lane A: gui datas ---\n', 1)[1].split('# --- end lane A ---', 1)[0]
    assert "os.path.join('packaging', 'icon', _n)" in block and host.ICON_DIR == ('packaging', 'icon')
    assert "'shramko-goggles-link.ico', 'shramko-goggles-link.png'" in block
    assert spec.index('a = Analysis(') < spec.index('# --- lane A: gui datas ---') < spec.index('pyz = PYZ(')
