"""Review 20 round 2 adversary: a queued item answered 2xx without an id must not stay queued (R20-R3 on the flush).
Copied from C:/dev/ggl-wt/review-20/test_t3d_d1_adversary_r2.py (only ROOT made relative)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT / 'tests'))

import feedback as fb  # noqa: E402


def _queued(base):
    return sorted(fb.queue_dir(base).glob('q-*.json'))


def test_flush_never_resends_a_2xx_without_id(tmp_path, monkeypatch):
    body = (b'{"page": "%s", "x": 1}' % fb.PAGE.encode())
    monkeypatch.setattr(fb, '_post', lambda *a, **k: (503, b''))
    r = fb.send_bytes(body, release='1.5.0', url='http://127.0.0.1:9/api/app-report', base=tmp_path)
    assert r.status == 'queued' and len(_queued(tmp_path)) == 1
    posts = []

    def ok_no_id(*a, **k):
        posts.append(1)
        return (201, b'{"ok": true}')
    monkeypatch.setattr(fb, '_post', ok_no_id)
    for _ in range(3):                                  # three later starts
        fb.queue_flush(release='1.5.0', url='http://127.0.0.1:9/api/app-report', base=tmp_path)
    assert len(posts) == 1, 'the same bytes were POSTed %d times after a 2xx' % len(posts)
    assert _queued(tmp_path) == []
