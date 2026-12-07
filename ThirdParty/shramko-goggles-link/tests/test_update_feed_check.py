"""Lane d stage 4: tools/update_feed_check.py accepts a good feed and refuses each bad one naming the field."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / 'update_feed_fixtures'
_spec = importlib.util.spec_from_file_location('update_feed_check', ROOT / 'tools' / 'update_feed_check.py')
ufc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ufc)

PUBLISHED = (12, '1.3.2')     # what normal.json says


def run(name, published=None):
    from update_stub_server import fixture_bytes
    return ufc.check(fixture_bytes(name), published)


def test_normal_accepted():
    assert run('normal.json') == ''
    assert run('safety.json') == ''


@pytest.mark.parametrize('name,field', [
    ('ansi.json', 'fixed['),
    ('link.json', 'fixed['),
    ('bad-help-url.json', 'help.url'),
    ('big.json', 'file'),
    ('schema2.json', 'schema'),
    ('garbage.bin', 'file'),
])
def test_bad_fixture_refused_with_field(name, field):
    msg = run(name)
    assert msg.startswith('REFUSED ' + field), msg
    assert '\n' not in msg


def test_old_serial_refused_against_published():
    assert run('old.json') == ''                       # alone it is a valid file
    msg = run('old.json', PUBLISHED)
    assert msg.startswith('REFUSED serial'), msg


def test_downgrade_refused_against_published():
    msg = run('downgrade.json', PUBLISHED)
    assert msg.startswith('REFUSED latest'), msg


def test_same_serial_refused():
    assert run('normal.json', PUBLISHED).startswith('REFUSED serial')


def test_two_kb_limit():
    obj = json.loads((FIX / 'normal.json').read_text(encoding='utf-8'))
    obj['date'] = 'x' * 10
    raw = json.dumps(obj).encode() + b' ' * 2100
    assert ufc.check(raw).startswith('REFUSED file')


def test_cli_exit_codes(tmp_path, capsys):
    pub = tmp_path / 'pub.json'
    pub.write_bytes((FIX / 'normal.json').read_bytes())
    assert ufc.main([str(FIX / 'normal.json')]) == 0
    assert capsys.readouterr().out.startswith('OK')
    assert ufc.main([str(FIX / 'old.json'), '--published', str(pub)]) == 1
    assert 'serial' in capsys.readouterr().out
    assert ufc.main([str(tmp_path / 'missing.json')]) == 2
