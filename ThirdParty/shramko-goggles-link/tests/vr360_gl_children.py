"""Functions the launcher's OpenGL check process runs in tests (review t5a-s5 m8).

The check runs in a child process (spawn), so a test cannot patch it from the parent: it hands one of these
module-level functions to `shramko_goggles_link.PLAY360_GL_CHECK`; the child imports this module by name.
"""
import os
import re
import sys
from types import SimpleNamespace

HOG_N = 28   # (a+)+$ on 'a' * 28 + 'b' backtracks about 10 s on the lane PC, in C, holding the GIL


def hog_gil(gpu=None):
    """A driver that hangs inside C code that keeps the GIL (as moderngl/glcontext do)."""
    re.match(r'(a+)+$', 'a' * HOG_N + 'b')
    return 'hog ended'


def no_moderngl():
    sys.modules['moderngl'] = None            # import moderngl -> ImportError (a build without it)
    from vr360 import gl_view
    return gl_view.check_gl()


def gl_11():
    def refuse(require):
        raise RuntimeError('requested OpenGL 3.3, got 1.1')
    sys.modules['moderngl'] = SimpleNamespace(create_standalone_context=refuse)
    from vr360 import gl_view
    return gl_view.check_gl()


def crash():
    os._exit(3)


def fake_gl():
    return 'Fake GL'
