"""T2-W W3 (request 9): the frozen build lists every in-repo module the launcher can reach.

PyInstaller is not run here (the build is the lead's G7). The test walks the imports of
shramko_goggles_link.py through orchestrator/, eyepiece-pc/ and tools/latprobe/ (top-level, inside functions
and importlib.import_module('name')) and checks each reached module against the spec's hiddenimports, which
are taken by running the spec's own hiddenimports lines.
"""
import ast
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / 'packaging' / 'ShramkoGogglesLink-Setup.spec'
DIRS = [ROOT / 'orchestrator', ROOT / 'eyepiece-pc', ROOT / 'tools' / 'latprobe']
LAZY_NAMED = {'autotune', 'gpu_probe', 'settings', 'capture_base', 'capture_win', 'latency'}
# Reached only from latprobe.main() (`--target goggles`, the developer CLI); the launcher calls
# latprobe.measure(target='fake') and never main(), so the goggles probe driver is not listed on purpose.
# world_screen is reached only with --world (numpy + OpenCV, which the Windows build does not bundle); the
# launcher never passes --world, so it is left out on purpose too.
NOT_LISTED = {'run_goggles', 'world_screen'}


def _spec_hiddenimports(root):
    text = SPEC.read_text(encoding='utf-8')
    start = text.index('hiddenimports = [')
    end = text.index("hiddenimports += collect_submodules('usb')")
    scope = {'os': os, 'ROOT': str(root)}
    exec(compile(text[start:end], str(SPEC), 'exec'), scope)  # noqa: S102 - our own spec, list lines only
    return scope['hiddenimports']


def _local(name):
    for d in DIRS:
        if (d / (name + '.py')).is_file():
            return d / (name + '.py')
        if (d / name / '__init__.py').is_file():
            return d / name / '__init__.py'
    return None


def _imports(path):
    """(name, lazy) for every import in the file; lazy = inside a function or by importlib."""
    tree = ast.parse(path.read_text(encoding='utf-8'))
    top = {id(n) for n in tree.body}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                yield a.name, id(node) not in top
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            yield node.module, id(node) not in top
        elif (isinstance(node, ast.Call) and getattr(node.func, 'attr', '') == 'import_module'
              and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
            yield node.args[0].value, True


def _reached():
    seen, lazy, todo = {}, set(), [ROOT / 'shramko_goggles_link.py']
    while todo:
        for name, is_lazy in _imports(todo.pop()):
            base = name.split('.')[0]
            path = _local(base)
            if path is None:
                continue
            if is_lazy:
                lazy.add(name)
            if name not in seen:
                seen[name] = path
                todo.append(path)
    return seen, lazy


def test_every_reached_in_repo_module_is_a_hidden_import(tmp_path):
    listed = set(_spec_hiddenimports(tmp_path))
    reached, lazy = _reached()
    assert LAZY_NAMED <= set(reached), sorted(LAZY_NAMED - set(reached))
    missing = sorted(set(reached) - listed - NOT_LISTED)
    assert missing == [], 'not in hiddenimports: %s' % missing
    assert lazy and lazy - NOT_LISTED <= listed
    assert not NOT_LISTED & listed


def test_pathex_covers_the_module_folders():
    text = SPEC.read_text(encoding='utf-8')
    for parts in (("'orchestrator'",), ("'eyepiece-pc'",), ("'tools'", "'latprobe'")):
        assert "os.path.join(ROOT, %s)" % ', '.join(parts) in text


def test_vr360_player_is_always_listed(tmp_path):
    # t5-a stage 5 (contract 15): the sender imports vr360.backend, so the 360 player is part of every build
    listed = set(_spec_hiddenimports(tmp_path))
    assert {'vr360', 'vr360.backend', 'vr360.player', 'vr360.decode', 'vr360.gl_view'} <= listed
    for f in sorted((ROOT / 'eyepiece-pc' / 'vr360').glob('*.py')):
        if f.stem not in ('__init__', 'clipgen', 'trace'):    # clipgen, trace: test and dev tools only
            assert 'vr360.' + f.stem in listed, f.stem


def test_web360_is_always_listed(tmp_path):
    # web360: lane t3-a stage 4; the import walk above sees the package, not its relative imports
    listed = set(_spec_hiddenimports(tmp_path))
    reached, _ = _reached()
    assert {'web360.session', 'web360.browser'} <= set(reached)
    assert 'web360' in listed
    for f in sorted((ROOT / 'eyepiece-pc' / 'web360').glob('*.py')):
        if f.stem != '__init__':
            assert 'web360.' + f.stem in listed, f.stem
