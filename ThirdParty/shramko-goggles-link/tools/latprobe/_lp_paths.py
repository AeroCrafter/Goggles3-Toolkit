"""Make the product's eyepiece-pc/ modules importable from tools/latprobe (flat imports).

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (HERE, REPO / 'eyepiece-pc'):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
