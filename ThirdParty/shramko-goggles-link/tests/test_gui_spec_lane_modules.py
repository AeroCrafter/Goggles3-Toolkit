"""F4 (lead 26, G8 B): every gui module the window imports by name is listed in the spec's hiddenimports.

`gui/host.py` `lane_handler(module, ...)` imports `gui.<module>` with __import__, which PyInstaller cannot see; a
module missing from the spec falls back to the contract class in the built file (`state NotImplementedError` on
every launch of 34af1f2, the update notice). PyInstaller is not run here: the spec's own hiddenimports lines are
executed, as in tests/test_spec_hiddenimports.py.
"""
import ast
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / 'packaging' / 'ShramkoGogglesLink-Setup.spec'
HOST = ROOT / 'gui' / 'host.py'


def _spec_hiddenimports(root):
    text = SPEC.read_text(encoding='utf-8')
    start = text.index('hiddenimports = [')
    end = text.index("hiddenimports += collect_submodules('usb')")
    scope = {'os': os, 'ROOT': str(root)}
    exec(compile(text[start:end], str(SPEC), 'exec'), scope)  # noqa: S102 - our own spec, list lines only
    return set(scope['hiddenimports'])


def _lane_handler_modules():
    tree = ast.parse(HOST.read_text(encoding='utf-8'))
    build = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'build')
    out = []
    for node in ast.walk(build):
        if (isinstance(node, ast.Call) and getattr(node.func, 'id', '') == 'lane_handler' and node.args
                and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
            out.append(node.args[0].value)
    return out


def test_build_names_its_lane_modules():
    mods = _lane_handler_modules()
    assert {'goggles', 'report', 'sim', 'community', 'update'} <= set(mods), mods


def test_every_lane_handler_module_is_a_hidden_import(tmp_path):
    listed = _spec_hiddenimports(tmp_path)
    missing = sorted('gui.' + m for m in _lane_handler_modules() if 'gui.' + m not in listed)
    assert missing == [], 'not in hiddenimports: %s' % missing


def test_every_gui_module_is_a_hidden_import(tmp_path):
    # gui.links is reached only through other gui modules; list every file of the package, not PyInstaller's guess
    listed = _spec_hiddenimports(tmp_path)
    assert 'gui' in listed
    missing = sorted('gui.' + f.stem for f in (ROOT / 'gui').glob('*.py')
                     if f.stem != '__init__' and 'gui.' + f.stem not in listed)
    assert missing == [], 'not in hiddenimports: %s' % missing


def test_every_module_the_gui_imports_is_in_the_build(tmp_path):
    """review 28 R1-10: every in-repo module a gui file imports (also inside functions) is a hidden import, packages
    (gui.i18n) included, and the window's language tables ride with gui/ui (the spec's datas)."""
    listed = _spec_hiddenimports(tmp_path)
    folders = [ROOT / 'orchestrator', ROOT / 'eyepiece-pc']
    wanted = set()
    for f in (ROOT / 'gui').rglob('*.py'):
        for node in ast.walk(ast.parse(f.read_text(encoding='utf-8'))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module] + ([node.module + '.' + a.name for a in node.names] if node.module == 'gui' else [])
            for n in names:
                top = n.split('.')[0]
                if top == 'gui':
                    if (ROOT / (n.replace('.', '/') + '.py')).exists() or (ROOT / n.replace('.', '/') / '__init__.py').exists():
                        wanted.add(n)
                elif any((d / (top + '.py')).exists() for d in folders):
                    wanted.add(top)
    assert {'gui.i18n', 'settings'} <= wanted, sorted(wanted)
    assert sorted(wanted - listed) == [], 'not in hiddenimports: %s' % sorted(wanted - listed)
    spec = SPEC.read_text(encoding='utf-8')
    assert "(os.path.join(ROOT, 'gui', 'ui'), 'gui/ui')" in spec and (ROOT / 'gui' / 'ui' / 'i18n' / 'en.json').exists()
