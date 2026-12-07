"""Stage 5 of web360: .github/workflows/web360-selftest.yml. No YAML library in the gates (pytest, ruff, pyusb only),
so the file is read as indented text: top-level blocks and their keys. PyYAML, when installed, checks it as well."""
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WF = os.path.join(ROOT, '.github', 'workflows', 'web360-selftest.yml')
CI = os.path.join(ROOT, '.github', 'workflows', 'ci.yml')


def _text(path=WF):
    with open(path, encoding='utf-8') as fh:
        return fh.read()


def blocks(text):
    """{top-level key: [its indented lines, comments dropped]}."""
    out, key = {}, None
    for ln in text.splitlines():
        if not ln.strip() or ln.lstrip().startswith('#'):
            continue
        m = re.match(r'^([A-Za-z_][\w-]*):\s*(.*)$', ln)
        if m:
            key = m.group(1)
            out[key] = [m.group(2)] if m.group(2) else []
        elif key:
            out[key].append(ln)
    return out


def test_triggers_only_schedule_and_manual():
    b = blocks(_text())
    on = [ln.strip() for ln in b['on']]
    keys = [ln.rstrip(':') for ln in on if re.match(r'^[a-z_]+:', ln)]
    assert keys == ['schedule', 'workflow_dispatch'], on
    assert any(re.match(r"^- cron: '\d+ \d+ \* \* \*'$", ln) for ln in on), on       # once a day
    body = _text()
    for bad in ('pull_request', 'push:', 'workflow_run', 'pull_request_target'):
        assert bad not in body.split('jobs:')[0].split('on:', 1)[1], bad


def test_read_only_and_no_secrets():
    b = blocks(_text())
    assert [ln.strip() for ln in b['permissions']] == ['contents: read']
    body = _text()
    assert not re.search(r'\$\{\{\s*secrets', body) and 'GITHUB_TOKEN' not in body and 'write' not in ''.join(b['permissions'])
    assert 'persist-credentials: false' in body


def test_job_runner_python_and_pins_as_ci():
    body, ci = _text(), _text(CI)
    assert re.search(r'^\s+runs-on: windows-2022$', body, re.M)
    for pin in ('actions/checkout@v4', 'actions/setup-python@v5', 'actions/upload-artifact@v4'):
        assert pin in body and pin in ci, pin
    py = re.findall(r"python-version: '([\d.]+)'", body)
    assert py == re.findall(r"python-version: '([\d.]+)'", ci) == ['3.13']
    assert 'scripts/web360_selftest.py --out web360-selftest.json' in body
    assert 'path: web360-selftest.json' in body and 'if: always()' in body


def test_fails_only_on_fail_blocked_is_a_notice():
    body = _text()
    # the self-test step never fails by itself; its exit code (1 = fail) decides the last step
    assert 'code=${PIPESTATUS[0]}' in body and 'exit 0\n' in body
    assert "if: steps.selftest.outputs.code != '0'" in body
    assert '::notice' in body and ': blocked |' in body and 'GITHUB_STEP_SUMMARY' in body


def test_yaml_loads_when_pyyaml_is_there():
    yaml = pytest.importorskip('yaml')
    d = yaml.safe_load(_text())
    on = d.get('on', d.get(True))       # PyYAML reads the bare key `on` as True
    assert set(on) == {'schedule', 'workflow_dispatch'} and d['permissions'] == {'contents': 'read'}
    assert d['jobs']['selftest']['runs-on'] == 'windows-2022'
