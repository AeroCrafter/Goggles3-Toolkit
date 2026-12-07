"""Adapters and monitors (lane t2-b stage 1): which GPU draws which screen.

Windows: DXGI through ctypes (no extra packages). Other systems: one adapter "system" with the monitors
ffmpeg/xrandr list. Every public call has a 2 s budget and never raises: on failure it returns an empty
list plus a reason in ``Analysis['reasons']``.

``analyze()`` returns the plain dict the T3 window and ``--tuning-json`` use::

    {'platform': 'windows', 'adapters': [{'index', 'name', 'vendor_id', 'vendor', 'luid', 'dedicated_mb',
      'software', 'temp_c', 'outputs': [{'index', 'name', 'left', 'top', 'width', 'height', 'refresh_hz',
      'primary'}]}], 'monitors': [flat list: monitor index, size, refresh, adapter, adapter_index,
      output_index, primary], 'reasons': [str]}
"""
import ctypes
import re
import subprocess
import sys
import threading

BUDGET_S = 2.0
VENDORS = {0x10DE: 'nvidia', 0x1002: 'amd', 0x1022: 'amd', 0x8086: 'intel', 0x1414: 'microsoft'}


def _vendor(vid):
    return VENDORS.get(vid, 'other')


def _budget(fn, default, reasons, what, seconds=None):
    """Run fn() in a daemon thread; on exception or timeout return default and add a reason."""
    box = {}

    def run():
        try:
            box['v'] = fn()
        except BaseException as e:  # never raises out of this module
            box['e'] = '%s: %s' % (type(e).__name__, e)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(BUDGET_S if seconds is None else seconds)
    if t.is_alive():
        reasons.append('%s: no answer in %.0f s' % (what, BUDGET_S if seconds is None else seconds))
        return default
    if 'e' in box:
        reasons.append('%s: %s' % (what, box['e']))
        return default
    return box['v']


# ---------------------------------------------------------------- Windows DXGI

class _Guid(ctypes.Structure):
    _fields_ = [('a', ctypes.c_uint32), ('b', ctypes.c_uint16), ('c', ctypes.c_uint16),
                ('d', ctypes.c_ubyte * 8)]


def _guid(a, b, c, *d):
    return _Guid(a, b, c, (ctypes.c_ubyte * 8)(*d))


IID_FACTORY1 = _guid(0x770AAE78, 0xF26F, 0x4DBA, 0xA8, 0x29, 0x25, 0x3C, 0x83, 0xD1, 0xB3, 0x87)
IID_DXGI_DEVICE = _guid(0x54EC77FA, 0x1377, 0x44E6, 0x8C, 0x32, 0x88, 0xFD, 0x5F, 0x44, 0xC8, 0x4C)


def _driver_version(ad):
    """User-mode driver version of the adapter ("31.0.101.5186"), from IDXGIAdapter::CheckInterfaceSupport."""
    v = ctypes.c_longlong()
    try:
        hr = _vcall(ad, 9, ctypes.POINTER(type(IID_DXGI_DEVICE)), ctypes.POINTER(ctypes.c_longlong))(
            ctypes.byref(IID_DXGI_DEVICE), ctypes.byref(v))
    except OSError:
        return ''
    if hr != 0:
        return ''
    n = v.value & 0xFFFFFFFFFFFFFFFF
    return '%d.%d.%d.%d' % (n >> 48, (n >> 32) & 0xFFFF, (n >> 16) & 0xFFFF, n & 0xFFFF)


class _AdapterDesc1(ctypes.Structure):
    _fields_ = [('Description', ctypes.c_wchar * 128), ('VendorId', ctypes.c_uint32),
                ('DeviceId', ctypes.c_uint32), ('SubSystemId', ctypes.c_uint32),
                ('Revision', ctypes.c_uint32), ('DedicatedVideoMemory', ctypes.c_size_t),
                ('DedicatedSystemMemory', ctypes.c_size_t), ('SharedSystemMemory', ctypes.c_size_t),
                ('LuidLow', ctypes.c_uint32), ('LuidHigh', ctypes.c_int32), ('Flags', ctypes.c_uint32)]


class _Rect(ctypes.Structure):
    _fields_ = [('left', ctypes.c_long), ('top', ctypes.c_long), ('right', ctypes.c_long),
                ('bottom', ctypes.c_long)]


class _OutputDesc(ctypes.Structure):
    _fields_ = [('DeviceName', ctypes.c_wchar * 32), ('Rect', _Rect), ('Attached', ctypes.c_int),
                ('Rotation', ctypes.c_uint32), ('Monitor', ctypes.c_void_p)]


class _MonitorInfoEx(ctypes.Structure):
    _fields_ = [('cbSize', ctypes.c_uint32), ('rcMonitor', _Rect), ('rcWork', _Rect),
                ('dwFlags', ctypes.c_uint32), ('szDevice', ctypes.c_wchar * 32)]


def _vcall(obj, index, *argtypes):
    """Bind method ``index`` of the COM object pointer ``obj`` (HRESULT result)."""
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)
    return lambda *a: proto(vtbl[index])(obj, *a)


def _release(obj):
    if obj:
        _vcall(obj, 2)()


def _mode(device_name):
    """(width, height, refresh Hz) in real pixels from EnumDisplaySettingsW (DEVMODEW, 220 bytes).

    The DXGI rectangle is in DPI-scaled units for a process that is not DPI aware (1707x960 for a
    2560x1440 panel at 150 %), so the size comes from here."""
    buf = ctypes.create_string_buffer(220)
    ctypes.c_uint16.from_buffer(buf, 68).value = 220  # dmSize
    ok = ctypes.windll.user32.EnumDisplaySettingsW(device_name, -1, buf)
    if not ok:
        return None
    u = ctypes.c_uint32
    hz = u.from_buffer(buf, 184).value
    return u.from_buffer(buf, 172).value, u.from_buffer(buf, 176).value, (hz if hz > 1 else None)


class _DisplayDevice(ctypes.Structure):
    _fields_ = [('cb', ctypes.c_uint32), ('DeviceName', ctypes.c_wchar * 32),
                ('DeviceString', ctypes.c_wchar * 128), ('StateFlags', ctypes.c_uint32),
                ('DeviceID', ctypes.c_wchar * 128), ('DeviceKey', ctypes.c_wchar * 128)]


def _label(device_name):
    """The monitor's own name ("DELL P2422H", often "Generic PnP Monitor") from EnumDisplayDevicesW.

    Only DeviceString is kept: DeviceID and DeviceKey hold instance ids and never leave this function."""
    dd = _DisplayDevice()
    dd.cb = ctypes.sizeof(dd)
    if ctypes.windll.user32.EnumDisplayDevicesW(device_name, 0, ctypes.byref(dd), 0):
        return dd.DeviceString.strip() or None
    return None


def _is_primary(hmonitor):
    mi = _MonitorInfoEx()
    mi.cbSize = ctypes.sizeof(mi)
    if ctypes.windll.user32.GetMonitorInfoW(ctypes.c_void_p(hmonitor), ctypes.byref(mi)):
        return bool(mi.dwFlags & 1)
    return None


class RealDxgi:
    """The only layer that touches Windows. ``adapters()`` returns raw dicts; tests replace this class."""

    def adapters(self):
        dxgi = ctypes.windll.dxgi
        factory = ctypes.c_void_p()
        hr = dxgi.CreateDXGIFactory1(ctypes.byref(IID_FACTORY1), ctypes.byref(factory))
        if hr != 0 or not factory:
            raise OSError('CreateDXGIFactory1 failed 0x%08x' % (hr & 0xFFFFFFFF))
        out = []
        try:
            enum_adapters = _vcall(factory, 12, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p))
            i = 0
            while True:
                ad = ctypes.c_void_p()
                if enum_adapters(i, ctypes.byref(ad)) != 0:  # DXGI_ERROR_NOT_FOUND ends the list
                    break
                try:
                    out.append(self._adapter(ad, i))
                finally:
                    _release(ad)
                i += 1
        finally:
            _release(factory)
        return out

    def _adapter(self, ad, index):
        desc = _AdapterDesc1()
        _vcall(ad, 10, ctypes.POINTER(_AdapterDesc1))(ctypes.byref(desc))
        outputs = []
        enum_outputs = _vcall(ad, 7, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p))
        j = 0
        while True:
            op = ctypes.c_void_p()
            if enum_outputs(j, ctypes.byref(op)) != 0:
                break
            try:
                od = _OutputDesc()
                _vcall(op, 7, ctypes.POINTER(_OutputDesc))(ctypes.byref(od))
                r = od.Rect
                mode = _mode(od.DeviceName)
                rect = [r.left, r.top, r.right, r.bottom]
                if mode and mode[0] and mode[1]:
                    rect[2], rect[3] = r.left + mode[0], r.top + mode[1]
                outputs.append({'name': od.DeviceName, 'rect': rect, 'label': _label(od.DeviceName),
                                'refresh_hz': mode[2] if mode else None,
                                'primary': _is_primary(od.Monitor) if od.Monitor else None})
            finally:
                _release(op)
            j += 1
        return {'name': desc.Description, 'vendor_id': desc.VendorId, 'luid': [desc.LuidHigh, desc.LuidLow],
                'dedicated_bytes': desc.DedicatedVideoMemory, 'flags': desc.Flags, 'outputs': outputs,
                'driver': _driver_version(ad)}


def _shape_dxgi(raw):
    adapters = []
    for i, a in enumerate(raw):
        high, low = a['luid']
        outs = []
        for j, o in enumerate(a.get('outputs', [])):
            l, t, r, b = o['rect']
            outs.append({'index': j, 'name': o['name'], 'left': l, 'top': t, 'width': r - l,
                         'height': b - t, 'refresh_hz': o.get('refresh_hz'),
                         'primary': bool(o.get('primary')), 'label': o.get('label')})
        adapters.append({'index': i, 'name': a['name'], 'vendor_id': a['vendor_id'],
                         'vendor': _vendor(a['vendor_id']), 'luid': '%08x:%08x' % (high & 0xFFFFFFFF, low),
                         'dedicated_mb': a.get('dedicated_bytes', 0) // (1024 * 1024),
                         'software': bool(a.get('flags', 0) & 2) or a['vendor_id'] == 0x1414,
                         'temp_c': None, 'driver': a.get('driver') or '', 'outputs': outs})
    return adapters


# ---------------------------------------------------------------- NVML temperatures

def _nvml_dll():
    for name in ('nvml.dll', r'C:\Program Files\NVIDIA Corporation\NVSMI\nvml.dll'):
        try:
            return ctypes.CDLL(name)
        except OSError:
            continue
    return None


def _read_nvml(dll=None):
    dll = dll or _nvml_dll()
    if dll is None:
        return {}
    if dll.nvmlInit_v2() != 0:
        return {}
    temps = {}
    try:
        n = ctypes.c_uint()
        if dll.nvmlDeviceGetCount_v2(ctypes.byref(n)) != 0:
            return {}
        for i in range(n.value):
            h = ctypes.c_void_p()
            if dll.nvmlDeviceGetHandleByIndex_v2(i, ctypes.byref(h)) != 0:
                continue
            name = ctypes.create_string_buffer(96)
            t = ctypes.c_uint()
            if dll.nvmlDeviceGetName(h, name, 96) != 0:
                continue
            if dll.nvmlDeviceGetTemperature(h, 0, ctypes.byref(t)) != 0:
                continue
            temps[name.value.decode('utf-8', 'replace')] = int(t.value)
    finally:
        dll.nvmlShutdown()
    return temps


def gpu_temps(_nvml=None):
    """{NVIDIA adapter name: temperature C}. Empty when nvml.dll is missing. Never raises."""
    reasons = []
    return _budget(lambda: _read_nvml(_nvml), {}, reasons, 'nvml')


class TempCache:
    """GPU temperatures read on a background thread every `period_s`, so the frame-sending thread never
    waits for NVML (nvmlInit ... nvmlShutdown). `get()` returns the newest reading at once: {} until the
    first one is in, and {} again when the newest is older than `max_age_s` (a hung or failing NVML reads
    as unknown, not as the last temperature). The thread starts on get() and is a daemon. It
    calls NVML itself, not through _budget: it may wait, and a hung NVML call then holds this one
    thread, not a new budget thread every period. It ends with the session: when nobody has called
    get() for `max_age_s` it stops (no NVML call every period while the GUI idles between sessions;
    on an Optimus laptop an NVML call wakes the dGPU), and the next get() starts it again (#159 F3)."""

    def __init__(self, read=_read_nvml, period_s=3.0, max_age_s=15.0):
        self.read, self.period_s, self.max_age_s = read, period_s, max_age_s
        self.value = {}
        self.t_value = None             # time.monotonic() of the newest reading
        self.t_asked = None             # time.monotonic() of the newest get()
        self.lock = threading.Lock()
        self.thread = None

    def _run(self):
        import time
        while True:
            try:
                v = self.read() or {}
            except Exception:  # noqa: BLE001 - a failed read keeps the old value
                v = None
            if v is not None:
                with self.lock:
                    self.value, self.t_value = dict(v), time.monotonic()
            time.sleep(self.period_s)
            with self.lock:             # one step with get(): either it sees the thread gone, or we see it ask
                if time.monotonic() - self.t_asked > self.max_age_s:
                    self.thread = None
                    return

    def get(self):
        import time
        with self.lock:
            self.t_asked = time.monotonic()
            if self.thread is None:
                self.thread = threading.Thread(target=self._run, name='gpu-temps', daemon=True)
                self.thread.start()
            if self.t_value is None or time.monotonic() - self.t_value > self.max_age_s:
                return {}
            return dict(self.value)


_TEMPS = TempCache()


def cached_temps():
    """gpu_temps() without waiting: the newest background reading (see TempCache)."""
    return _TEMPS.get()


# ---------------------------------------------------------------- macOS / Linux

def _run(cmd, runner=None):
    if runner is not None:
        return runner(cmd)
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=BUDGET_S, errors='replace')
    return (p.stdout or '') + '\n' + (p.stderr or '')


def _parse_xrandr(text):
    outs = []
    for line in text.splitlines():
        m = re.match(r'\s*\d+:\s+\+?(\*?)\+?(\S+)\s+(\d+)/\d+x(\d+)/\d+\+(-?\d+)\+(-?\d+)', line)
        if m:
            star, name, w, h, x, y = m.groups()
            outs.append({'name': name, 'rect': [int(x), int(y), int(x) + int(w), int(y) + int(h)],
                         'refresh_hz': None, 'primary': bool(star) or ('*' in line.split()[1])})
    return outs


def _parse_avfoundation(text):
    outs = []
    for m in re.finditer(r'\[(\d+)\]\s+(Capture screen \d+)', text):
        outs.append({'name': m.group(2), 'rect': [0, 0, 0, 0], 'refresh_hz': None,
                     'primary': m.group(1) == '0' or not outs})
    return outs


def _system_outputs(platform, runner=None):
    if platform == 'macos':
        return _parse_avfoundation(_run(['ffmpeg', '-hide_banner', '-f', 'avfoundation',
                                         '-list_devices', 'true', '-i', ''], runner))
    return _parse_xrandr(_run(['xrandr', '--listmonitors'], runner))


# ---------------------------------------------------------------- public

def _platform():
    if sys.platform.startswith('win'):
        return 'windows'
    if sys.platform == 'darwin':
        return 'macos'
    return 'linux'


def _monitors(adapters):
    flat = []
    for a in adapters:
        for o in a['outputs']:
            flat.append({'index': len(flat), 'name': o['name'], 'width': o['width'], 'height': o['height'],
                         'refresh_hz': o['refresh_hz'], 'adapter': a['name'], 'adapter_index': a['index'],
                         'output_index': o['index'], 'primary': o['primary']})
    return flat


def analyze(platform=None, dxgi=None, nvml=None, runner=None):
    """The Analysis dict (see module doc). ``dxgi``, ``nvml``, ``runner`` are the fake layers for tests."""
    reasons = []
    plat = platform or _platform()
    adapters = []
    if plat == 'windows':
        layer = dxgi if dxgi is not None else RealDxgi()
        raw = _budget(layer.adapters, [], reasons, 'dxgi')
        adapters = _shape_dxgi(raw)
        if adapters:
            temps = _budget(lambda: _read_nvml(nvml), {}, reasons, 'nvml')
            for a in adapters:
                if a['vendor'] == 'nvidia':
                    a['temp_c'] = temps.get(a['name'])
    else:
        raw = _budget(lambda: _system_outputs(plat, runner), [], reasons, 'monitors')
        outs = []
        for j, o in enumerate(raw):
            l, t, r, b = o['rect']
            outs.append({'index': j, 'name': o['name'], 'left': l, 'top': t, 'width': r - l,
                         'height': b - t, 'refresh_hz': o['refresh_hz'], 'primary': o['primary']})
        adapters = [{'index': 0, 'name': 'system', 'vendor_id': 0, 'vendor': 'other', 'luid': '',
                     'dedicated_mb': 0, 'software': False, 'temp_c': None, 'outputs': outs}]
    return {'platform': plat, 'adapters': adapters, 'monitors': _monitors(adapters), 'reasons': reasons}


if __name__ == '__main__':  # read-only listing, never starts a stream
    import json
    print(json.dumps(analyze(), indent=1))
