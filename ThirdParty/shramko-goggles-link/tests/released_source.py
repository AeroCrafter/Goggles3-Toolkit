"""Source of a file as released under a git tag, for the tests that compare today's code with a release.

A fork made on GitHub without the tags, a shallow clone or a source archive has no `v1.4.0`. There the test is
skipped with the command that brings the tags. In CI the workflow fetches the tags first, so a missing tag fails.
A tag that is present but lacks the file is a real error and is never skipped.
"""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN_REPO = 'https://github.com/AndriiShramko/shramko-goggles-link'


def _has_tag(tag):
    try:
        r = subprocess.run(['git', '-C', ROOT, 'rev-parse', '-q', '--verify', f'refs/tags/{tag}^{{commit}}'],
                           capture_output=True)
    except OSError:  # no git on PATH
        return False
    return r.returncode == 0


def released_source(tag, path):
    """Bytes of `path` at release `tag`; skip (fail in CI) when this clone has no such tag."""
    if not _has_tag(tag):
        msg = (f'release tag {tag} is not in this clone (a fork without tags?); bring the tags with: '
               f'git fetch {MAIN_REPO} "refs/tags/v*:refs/tags/v*"')
        if os.environ.get('CI'):
            pytest.fail(msg)
        pytest.skip(msg)
    return subprocess.check_output(['git', '-C', ROOT, 'show', f'{tag}:{path}'])
