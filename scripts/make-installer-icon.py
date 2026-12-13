#!/usr/bin/env python3
"""Generate Packaging/AnalogRX.iconset + Packaging/AnalogRX.icns for the installer app.

Requires Pillow (the workspace runtime provides it) and macOS `iconutil`.
Run:  <python-with-Pillow> scripts/make-installer-icon.py
"""
from __future__ import annotations

import math
import os
import subprocess
import sys

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "Packaging", "AnalogRX.iconset")
ICNS = os.path.join(ROOT, "Packaging", "AnalogRX.icns")

TEAL = (95, 214, 190, 255)
PAPER = (243, 243, 238, 255)
BLACK = (11, 11, 11, 255)


def render(size: int) -> Image.Image:
    scale = size / 1024.0
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    radius = int(224 * scale)
    draw.rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=BLACK)

    # soft teal glow in the upper-left (three translucent ellipses)
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    for i, alpha in enumerate((26, 18, 10)):
        pad = int((120 + i * 90) * scale)
        gdraw.ellipse(
            [-pad, -pad, int(size * 0.72) + pad, int(size * 0.72) + pad],
            fill=(95, 214, 190, alpha),
        )
    image = Image.alpha_composite(image, glow)
    draw = ImageDraw.Draw(image)

    # lens ring
    cx, cy = size // 2, int(size * 0.48)
    ring = int(292 * scale)
    width = max(2, int(44 * scale))
    draw.ellipse([cx - ring, cy - ring, cx + ring, cy + ring], outline=TEAL, width=width)

    # analog waveform inside the lens
    amplitude = int(118 * scale)
    points = []
    steps = 220
    for i in range(steps + 1):
        t = i / steps
        x = cx - ring * 0.82 + 2 * ring * 0.82 * t
        y = cy - math.sin(t * math.pi * 2 * 2.2) * amplitude * math.sin(t * math.pi)
        points.append((x, y))
    draw.line(points, fill=PAPER, width=max(2, int(26 * scale)), joint="curve")

    # small center dot (tuning marker)
    dot = max(2, int(18 * scale))
    draw.ellipse([cx - dot, cy - dot, cx + dot, cy + dot], fill=TEAL)
    return image


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    sizes = {
        "icon_16x16.png": 16,
        "icon_16x16@2x.png": 32,
        "icon_32x32.png": 32,
        "icon_32x32@2x.png": 64,
        "icon_128x128.png": 128,
        "icon_128x128@2x.png": 256,
        "icon_256x256.png": 256,
        "icon_256x256@2x.png": 512,
        "icon_512x512.png": 512,
        "icon_512x512@2x.png": 1024,
    }
    base = render(1024)
    for name, size in sizes.items():
        base.resize((size, size), Image.LANCZOS).save(os.path.join(OUT, name))
    subprocess.run(["iconutil", "-c", "icns", OUT, "-o", ICNS], check=True)
    print(f"wrote {ICNS} ({os.path.getsize(ICNS)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
