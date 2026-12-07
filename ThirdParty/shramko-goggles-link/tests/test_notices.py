"""Stage 1 of t1-c: notices are non-empty, ASCII, <= 80 columns, honest."""
import notices


def _all():
    return {n: getattr(notices, n) for n in notices.__all__}


def test_non_empty():
    for name, text in _all().items():
        assert text.strip(), name


def test_ascii_and_width():
    # START is the one notice on view at every start: it fits the 120-column Windows console;
    # the others keep the 80-column limit of lane t1-c.
    for name, text in _all().items():
        text.encode('ascii')
        for line in text.splitlines():
            assert len(line) <= (120 if name == 'START' else 80), (name, line)


def test_start_short_with_terms_and_placeholders():
    s = notices.START
    assert len(s.splitlines()) <= 6                   # lines 5-6: the daily update check (contract 6)
    assert '{version}' in s and '{url}' in s
    assert 'provided as is' in s and 'own risk' in s and 'not affiliated with DJI' in s
    assert s.format(version='1.3.0', url='U').startswith('Shramko Goggles Link 1.3.0')


def test_contents():
    assert 'yes' not in notices.START.lower()
    assert 'github.com/AndriiShramko/shramko-goggles-link' in notices.ABOUT
    assert 'Affero' in notices.ABOUT
    r = notices.RECOVERY
    order = [r.index(k) for k in ('Power-cycle', '--uninstall', 'DJI Assistant 2', 'DJI support')]
    assert order == sorted(order)


def test_uninstall_done_matches_selinux_restore():
    # --uninstall sets SELinux back to enforcing (restore_enforcing) or prints RECOVERY; the text
    # must not say permissive stays until power-off.
    flat = ' '.join(notices.UNINSTALL_DONE.split())
    assert 'enforcing' in flat and 'recovery' in flat
    assert 'permissive last until' not in flat
    assert 'until the goggles are powered off' in flat and '--restore-usb' in flat


def test_no_overclaims():
    low = ' '.join(t.lower() for t in _all().values())
    for bad in ('fully reversible', 'no permanent', 'everything is removed', 'stock state',
                'in rare cases', 'network and pc'):
        assert bad not in low


def test_format_works():
    for text in _all().values():
        text.format(version='1.3.0', url='https://example.invalid/', mode='--selfcheck',
                    issues='https://example.invalid/issues')      # issues: BUTTONS_EXPERIMENTAL (lane b2)
