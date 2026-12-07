"""T2-B stage 8 (contract 9): settings.json schema 1, atomic, CLI beats the file, the autotune cache inside it."""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / 'eyepiece-pc') not in sys.path:
    sys.path.insert(0, str(ROOT / 'eyepiece-pc'))

import autotune  # noqa: E402
import settings  # noqa: E402
from test_autotune_choice import _analysis  # noqa: E402  (fake DXGI layer of stage 4)

LAPTOP = _analysis('laptop')


def _write(p, data):
    p.write_text(json.dumps(data) if not isinstance(data, str) else data, encoding='utf-8')


def test_path_is_the_contract_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, 'platform', 'win32')
    monkeypatch.setenv('APPDATA', str(tmp_path))
    assert settings.settings_path() == tmp_path / 'ShramkoGogglesLink' / 'settings.json'
    assert autotune.cache_path() == settings.settings_path()


def test_round_trip(tmp_path):
    p = tmp_path / 'sub' / 'settings.json'
    data = settings.defaults()
    data['options'].update(preset='quality', monitor='DELL U2419H', fps=50, mbit=40.0)
    data['tuning_cache'] = {'k1': {'measurements': {'ddagrab+h264_qsv': {'ok': True}}, 'mbit': 30}}
    assert settings.save(data, p)
    back = settings.load(p)
    assert back == data and back['schema'] == 1
    assert [x.name for x in p.parent.iterdir()] == ['settings.json']   # no temp file left


def test_missing_file_is_defaults_without_a_word(tmp_path):
    log = []
    assert settings.load(tmp_path / 'settings.json', log.append) == settings.defaults() and log == []


@pytest.mark.parametrize('body', ['{not json', '[1, 2]', {'schema': 2, 'options': {'preset': 'quality'}}, ''])
def test_corrupt_or_foreign_file_gives_defaults_and_one_log_line(tmp_path, body):
    p = tmp_path / 'settings.json'
    _write(p, body)
    log = []
    assert settings.load(p, log.append) == settings.defaults()
    assert len(log) == 1 and 'settings.json' in log[0] and 'defaults' in log[0]


def test_wrong_values_are_dropped_one_by_one(tmp_path):
    p = tmp_path / 'settings.json'
    _write(p, {'schema': 1, 'options': {'preset': 'turbo', 'fps': 'fast', 'mbit': 45, 'monitor': 1},
               'tuning_cache': {'k': {}}})
    got = settings.load(p)
    assert got['options']['preset'] is None and got['options']['fps'] is None
    assert got['options']['mbit'] == 45.0 and got['options']['monitor'] == '1' and got['tuning_cache'] == {'k': {}}


def test_failed_write_keeps_the_old_file(tmp_path, monkeypatch):
    p = tmp_path / 'settings.json'
    old = settings.defaults()
    old['options']['preset'] = 'latency'
    assert settings.save(old, p)

    def boom(*a, **k):
        raise OSError('disk full')
    monkeypatch.setattr(os, 'replace', boom)
    new = settings.defaults()
    new['options']['preset'] = 'quality'
    assert settings.save(new, p) is False
    assert settings.load(p)['options']['preset'] == 'latency'
    assert [x.name for x in tmp_path.iterdir()] == ['settings.json']


def test_cli_beats_the_file():
    file_opts = {'preset': 'quality', 'monitor': '1', 'fps': 50, 'mbit': None}
    merged = settings.merge_options(file_opts, {'preset': 'latency', 'monitor': None, 'fps': None})
    assert (merged['preset'], merged['monitor'], merged['fps']) == ('latency', '1', 50)


def test_plan_reads_the_file_and_the_command_line_wins(tmp_path):
    p = tmp_path / 'settings.json'
    _write(p, {'schema': 1, 'options': {'preset': 'quality', 'fps': 50}})
    from_file = autotune.plan(LAPTOP, autotune.Options(), cache_file=p, ffmpeg='')
    assert (from_file.preset, from_file.fps) == ('quality', 50)
    cli = autotune.plan(LAPTOP, autotune.Options(preset='latency'), cache_file=p, ffmpeg='')
    assert cli.preset == 'latency'


def test_plan_with_a_corrupt_file_says_it_once_and_plans(tmp_path):
    p = tmp_path / 'settings.json'
    _write(p, '{"schema": 1, "options": ')
    plan = autotune.plan(LAPTOP, autotune.Options(), cache_file=p, ffmpeg='')
    assert sum('settings.json' in m for m in plan.messages) == 1 and plan.pipelines


def test_cache_lives_in_settings_and_keeps_the_options(tmp_path):
    p = tmp_path / 'settings.json'
    _write(p, {'schema': 1, 'options': {'preset': 'fps', 'monitor': '2'}})
    assert autotune.save_cache({'schema': 1, 'entries': {'key1': {'mbit': 30}}}, p)
    data = json.loads(p.read_text(encoding='utf-8'))
    assert data['tuning_cache'] == {'key1': {'mbit': 30}} and data['options']['monitor'] == '2'
    assert autotune.load_cache(p)['entries'] == {'key1': {'mbit': 30}}
    assert not (tmp_path / 'tuning-cache.json').exists()


def test_stage4_cache_file_is_read_when_settings_is_missing(tmp_path):
    _write(tmp_path / 'tuning-cache.json', {'schema': 1, 'entries': {'old': {'mbit': 30}}})
    assert autotune.load_cache(tmp_path / 'settings.json')['entries'] == {'old': {'mbit': 30}}
