"""feedback.sanitise (fb17 section 5 + ADV-19 M7, m1-m3): a table of synthetic cases and a corpus of real run logs.

Corpus: tests/data/feedback/issue85-run.txt, issue87-run.log (attachments of issues #85 and #87, the real user names
replaced by synthetic ones of the same shape: `Pylvon`, `vorna`) and mainpc-live76b-run.txt (a run on the main PC).
No real person's name is in this repo.
"""
import re
from pathlib import Path

import pytest

import feedback as fb

DATA = Path(__file__).parent / 'data' / 'feedback'
SALT = b'fixed-test-salt-'


def ctx(users=('Pylvon', 'vorna'), hosts=('SYNTH-PC01',), homes=()):
    return fb.Ctx(users=fb._names(users), hosts=fb._names(hosts), homes=homes, salt=SALT)


def H(value):
    return ctx().h(value)


CASES = [
    # (id, input, expected)
    ('home-win', r'log C:\Users\Pylvon\AppData\Local\ShramkoGogglesLink\logs\run-1.log end',
     r'log ~\AppData\Local\ShramkoGogglesLink\logs\run-1.log end'),
    ('home-mei', r'push C:\Users\Pylvon\AppData\Local\Temp\_MEI198282\goggles-mods\dist\w.sh -> /data/local/tmp/w',
     r'push ~\AppData\Local\Temp\_MEI198282\goggles-mods\dist\w.sh -> /data/local/tmp/w'),
    ('onedrive', r'file C:\Users\Pylvon\OneDrive - Acme Widgets Sp. z o.o\Dokumenty\trip 360 Kraków.mp4 opened',
     'file ~\\\u2026\\*.mp4 opened'),
    ('home-lower-slash', 'c:/users/Pylvon/Desktop/Client X/notes.txt', '~/\u2026/*.txt'),
    ('long-prefix', r'\\?\C:\Users\Pylvon\AppData\Roaming\Secret Co\x.dat', '~\\\u2026\\*.dat'),
    ('unicode-home', r'C:\Users\Łukasz Żółw\Videos\a.mp4', '~\\\u2026\\*.mp4'),
    ('mac-home', '/Users/Pylvon/Movies/x.mov and /home/vorna/clip', '~/\u2026/*.mov and ~/\u2026'),
    ('home-relative', r'~\Documents\Wedding of Ann\cut.mkv', '~\\\u2026\\*.mkv'),
    ('other-drive', r'D:\Filmy\Wesele Kowalskich\film.mp4 ok', 'D:\\\u2026\\*.mp4 ok'),
    ('windows-kept', r'C:\Windows\System32\libusb0.dll, C:\Program Files\DJI\x.dll',
     r'C:\Windows\System32\libusb0.dll, C:\Program Files\DJI\x.dll'),
    ('name-word', 'Pylvon ran it; Pylvonia stays; PYLVON too', '<user> ran it; Pylvonia stays; <user> too'),
    ('host', 'host SYNTH-PC01 up', 'host <host> up'),
    ('goggles-serial', 'Goggles3-753XN9N702FSPF found', 'Goggles3-%s found' % H('753XN9N702FSPF')),
    ('adb-line', '753XN9N702FSPF\tdevice', '%s\tdevice' % H('753XN9N702FSPF')),
    ('usb-instance', r'USB\VID_2CA3&PID_0020&MI_02\7&1a2b3c&0&0002 x',
     r'USB\VID_2CA3&PID_0020&MI_02\%s x' % H('7&1a2b3c&0&0002')),
    ('guid-kept', 'via WinUSB {5C1B7A0E-3B6D-4E0A-9C55-6A7B0D2E9F31}', 'via WinUSB {5C1B7A0E-3B6D-4E0A-9C55-6A7B0D2E9F31}'),
    ('guid-hashed', 'iface {12345678-ABCD-4E0A-9C55-6A7B0D2E9F31}',
     'iface %s' % H('{12345678-ABCD-4E0A-9C55-6A7B0D2E9F31}')),
    ('email', 'write to jan.kowal+x@example.co.uk now', 'write to <email> now'),
    ('mac', 'wlan 3C:22:FB:01:AB:9e up', 'wlan %s up' % H('3c:22:fb:01:ab:9e')),
    ('ipv4', 'from 10.1.2.3 and 127.0.0.1 and 192.168.42.2', 'from %s and 127.0.0.1 and 192.168.42.2' % H('10.1.2.3')),
    ('ipv6', 'addr fe80::1c2b:3d4e and ::1', 'addr %s and ::1' % H('fe80::1c2b:3d4e')),
    ('ssid', 'SSID: HomeNet_5G and ssid="Kowalscy WiFi"', 'SSID: <ssid> and ssid=<ssid>'),
    ('url', 'see https://example.com/u/Pylvon/x?token=abc#f ok', 'see https://example.com/\u2026 ok'),
    ('kept-time', 'user mark 01:06:16, sha256 43813989730d8341e33, 0x17B6648, 01.00.1600, VC8000D, mmcblk0p15',
     'user mark 01:06:16, sha256 43813989730d8341e33, 0x17B6648, 01.00.1600, VC8000D, mmcblk0p15'),
]


@pytest.mark.parametrize('case_id,text,want', CASES, ids=[c[0] for c in CASES])
def test_sanitise_table(case_id, text, want):
    assert fb.sanitise(text, ctx(users=('Pylvon', 'vorna', 'Łukasz Żółw'))) == want


def test_same_value_same_hash_other_report_other_hash():
    a, b = fb.Ctx(salt=b'a' * 16), fb.Ctx(salt=b'b' * 16)
    s = 'Goggles3-753XN9N702FSPF and 753XN9N702FSPF\tdevice'
    out = fb.sanitise(s, a)
    assert out.count(a.h('753XN9N702FSPF')) == 2
    assert a.h('753XN9N702FSPF') != b.h('753XN9N702FSPF')
    assert 'salt' not in repr(a) and repr(a.salt) not in repr(a)


def test_username_user_is_stop_listed_and_short_names_skipped():
    c = fb.make_ctx(env={'USERNAME': 'user', 'COMPUTERNAME': 'PC', 'USERPROFILE': r'C:\Users\user'},
                    full_name='', hostname='')
    assert c.users == () and c.hosts == ()
    assert fb.sanitise('user mark 10:00:00 on goggles stream', c) == 'user mark 10:00:00 on goggles stream'


def test_make_ctx_reads_env_full_name_and_profile():
    c = fb.make_ctx(env={'USERNAME': 'pkow', 'COMPUTERNAME': 'SYNTH-PC01', 'USERPROFILE': r'E:\Profiles\Pylvon'},
                    full_name='Pylvon Vornasky', hostname='synth-pc01.lan')
    assert {'pkow', 'Pylvon', 'Vornasky', 'Pylvon Vornasky'} <= set(c.users)
    assert 'SYNTH-PC01' in c.hosts and 'synth-pc01' in c.hosts
    out = fb.sanitise(r'E:\Profiles\Pylvon\Videos\a.mp4 by Pylvon Vornasky on synth-pc01', c)
    assert out == '~\\\u2026\\*.mp4 by <user> on <host>'


def test_argv_paths_and_urls():
    got = fb.sanitise_argv(['--play360', r'D:\Filmy\Wesele Kowalskich.mp4', '--fps=60', '--monitor=2',
                            r'--latprobe-dir=C:\Users\Pylvon\Desktop\probe', 'https://youtu.be/abc?t=1', 'trip.mov'],
                           ctx())
    assert got == ['--play360', '\u2026\\*.mp4', '--fps=60', '--monitor=2', '--latprobe-dir=\u2026',
                   'https://youtu.be/\u2026', '\u2026\\*.mov']


def test_power_plan_and_exe_name():
    assert fb.power_plan_name('{381B4222-F694-41F0-9685-FF5BB260DF2E}') == 'Balanced'
    assert fb.power_plan_name('11111111-2222-3333-4444-555555555555') == '<custom>'
    assert fb.exe_name(r'C:\Games\Liftoff\Liftoff.exe') == 'Liftoff.exe'
    assert fb.exe_name('Liftoff - Pylvon session (Kraków)') == '<other>'       # a window title never passes
    assert fb.exe_name('x' * 70 + '.exe') == '<other>'


def test_guid_allowlist_equals_winpnp():
    winpnp = pytest.importorskip('winpnp')
    assert winpnp.SHRAMKO_GUID.upper() in fb.GUID_ALLOW and winpnp.ADB_GUID.upper() in fb.GUID_ALLOW


@pytest.mark.parametrize('name', ['issue85-run.txt', 'issue87-run.txt', 'mainpc-live76b-run.txt'])
def test_corpus(name):
    raw = (DATA / name).read_text(encoding='utf-8').splitlines()
    c = ctx()
    out = [fb.sanitise(ln, c) for ln in raw]
    text = '\n'.join(out)
    assert not re.search(r'pylvon|vorna|synth-pc01', text, re.I)
    assert not re.search(r'[A-Za-z]:[\\/]Users[\\/]', text, re.I)
    for src, got in zip(raw, out):
        home_only = re.sub(r'C:\\Users\\(Pylvon|vorna)', '~', src)
        if re.match(r'\s*Problem:|.*firmware|.*driver=|.*/vendor gate', src):
            assert got == home_only, src                     # word for word apart from `~`
        if not re.search(r'[\\@]|://|Pylvon|vorna', src):
            assert got == src, src                           # nothing else of a technical line is touched
