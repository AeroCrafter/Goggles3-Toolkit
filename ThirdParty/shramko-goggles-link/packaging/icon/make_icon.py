"""Draw the application icon of Shramko Goggles Link.

The picture: white FPV goggles on a dark tile, their visor lit like a monitor with a mouse
pointer in it (the PC screen inside the goggles), and a USB cable below. Small sizes are drawn
separately with fewer details, not scaled down from the big one.

    python packaging/icon/make_icon.py

Writes next to this file:
    shramko-goggles-link.ico    16, 20, 24, 32, 40, 48, 64, 128, 256 px (used by the installer build)
    shramko-goggles-link.png    1024 px master, for the site and the README

Needs Pillow. Part of Shramko Goggles Link (AGPL-3.0-or-later); the icon itself is original work.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]

TILE_TOP, TILE_BOTTOM = (24, 31, 58), (7, 10, 20)
BODY_TOP, BODY_BOTTOM = (246, 248, 252), (196, 205, 220)
STRAP = (120, 131, 152)
SCREEN_A, SCREEN_B = (38, 232, 214), (64, 118, 255)        # lit visor: teal to blue
CABLE = (38, 232, 214)
INK = (10, 14, 28)


def gradient(size, top, bottom, horizontal=False):
    """A size x size image fading from `top` to `bottom` (left to right when horizontal)."""
    ramp = Image.linear_gradient('L').resize((size, size))
    if horizontal:
        ramp = ramp.rotate(90)
    return Image.composite(Image.new('RGB', (size, size), bottom), Image.new('RGB', (size, size), top), ramp)


def paste_shape(img, fill_img, draw_mask):
    """Paste `fill_img` through a mask produced by draw_mask(ImageDraw)."""
    mask = Image.new('L', img.size, 0)
    draw_mask(ImageDraw.Draw(mask))
    img.paste(fill_img, (0, 0), mask)


def render(px, detail):
    """One icon at px x px. detail: 0 = tile, goggles, visor; 1 = + nose and straps; 2 = everything."""
    ss = 8 if px <= 64 else 4
    n = px * ss

    def u(v):
        return int(round(v * n))

    def rr(d, box, r, fill=255):
        d.rounded_rectangle([u(box[0]), u(box[1]), u(box[2]), u(box[3])], radius=u(r), fill=fill)

    img = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    inset = 0.0 if px <= 24 else 0.035
    tile = (inset, inset, 1 - inset, 1 - inset)
    paste_shape(img, gradient(n, TILE_TOP, TILE_BOTTOM), lambda d: rr(d, tile, 0.215))

    # goggles: bigger on small sizes, where the cable is left out
    if detail >= 2:
        body = (0.135, 0.245, 0.865, 0.625)
    else:
        body = (0.085, 0.27, 0.915, 0.73)
    bw, bh = body[2] - body[0], body[3] - body[1]

    if detail >= 2:                                            # soft light behind the goggles
        glow = Image.new('RGBA', (n, n), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse([u(0.16), u(0.20), u(0.84), u(0.70)], fill=SCREEN_B + (70,))
        glow = glow.filter(ImageFilter.GaussianBlur(u(0.09)))
        tile_mask = Image.new('L', (n, n), 0)
        rr(ImageDraw.Draw(tile_mask), tile, 0.215)
        img.paste(glow, (0, 0), Image.composite(glow.getchannel('A'), Image.new('L', (n, n), 0), tile_mask))

    # the goggles are drawn on their own layer, so the nose cut-out can be erased from it
    g = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    if detail >= 1:                                            # strap mounts left and right
        sw = 0.055
        dg = ImageDraw.Draw(g)
        for x0 in (body[0] - sw, body[2] - 0.02):
            dg.rounded_rectangle([u(x0), u(body[1] + bh * 0.27), u(x0 + sw + 0.02), u(body[3] - bh * 0.27)],
                                 radius=u(0.02), fill=STRAP)

    body_mask = Image.new('L', (n, n), 0)
    rr(ImageDraw.Draw(body_mask), body, bh * 0.36)
    g.paste(gradient(n, BODY_TOP, BODY_BOTTOM), (0, 0), body_mask)

    m = bh * (0.17 if detail else 0.2)                         # visor
    visor = (body[0] + m * 1.15, body[1] + m, body[2] - m * 1.15, body[3] - m)
    paste_shape(g, gradient(n, SCREEN_A, SCREEN_B, horizontal=True),
                lambda d: rr(d, visor, (visor[3] - visor[1]) * 0.36))

    if detail >= 1:                                            # nose bridge and cut-out
        cx, r = 0.5, bw * 0.088
        ring = bw * 0.042
        bridge = Image.new('L', (n, n), 0)
        ImageDraw.Draw(bridge).ellipse([u(cx - r - ring), u(body[3] - r - ring), u(cx + r + ring), u(body[3] + r + ring)],
                                       fill=255)
        g.paste(gradient(n, BODY_TOP, BODY_BOTTOM), (0, 0),
                Image.composite(bridge, Image.new('L', (n, n), 0), body_mask))
        hole = Image.new('L', (n, n), 0)
        ImageDraw.Draw(hole).ellipse([u(cx - r), u(body[3] - r), u(cx + r), u(body[3] + r)], fill=255)
        alpha = g.getchannel('A')
        alpha.paste(0, (0, 0), hole)
        g.putalpha(alpha)
    img.alpha_composite(g)

    d = ImageDraw.Draw(img)
    if detail >= 2:
        # glass shine
        shine = Image.new('RGBA', (n, n), (0, 0, 0, 0))
        ds = ImageDraw.Draw(shine)
        vh = visor[3] - visor[1]
        ds.rounded_rectangle([u(visor[0] + 0.03), u(visor[1] + vh * 0.13), u(visor[2] - 0.03), u(visor[1] + vh * 0.36)],
                             radius=u(vh * 0.12), fill=(255, 255, 255, 46))
        img.alpha_composite(shine)
        # mouse pointer: this is a computer screen
        ax, ay, s = visor[0] + (visor[2] - visor[0]) * 0.60, visor[1] + vh * 0.22, vh * 0.66
        arrow = [(0, 0), (0, 0.80), (0.20, 0.62), (0.34, 0.95), (0.47, 0.89), (0.33, 0.57), (0.60, 0.57)]
        pts = [(u(ax + x * s), u(ay + y * s)) for x, y in arrow]
        d.polygon(pts, fill=(255, 255, 255), outline=INK)
        d.line(pts + [pts[0]], fill=INK, width=max(1, u(0.008)), joint='curve')
        # USB cable from the goggles down to a plug
        w = u(0.034)
        x_start, y_start = 0.70, body[3] - 0.01
        steps = 60
        path = []
        for i in range(steps + 1):
            t = i / steps                                       # cubic Bezier
            p0, p1, p2, p3 = (x_start, y_start), (x_start, 0.86), (0.60, 0.815), (0.435, 0.815)
            x = (1 - t) ** 3 * p0[0] + 3 * (1 - t) ** 2 * t * p1[0] + 3 * (1 - t) * t * t * p2[0] + t ** 3 * p3[0]
            y = (1 - t) ** 3 * p0[1] + 3 * (1 - t) ** 2 * t * p1[1] + 3 * (1 - t) * t * t * p2[1] + t ** 3 * p3[1]
            path.append((u(x), u(y)))
        d.line(path, fill=CABLE, width=w, joint='curve')
        for x, y in (path[0], path[-1]):
            d.ellipse([x - w // 2, y - w // 2, x + w // 2, y + w // 2], fill=CABLE)
        d.rounded_rectangle([u(0.285), u(0.765), u(0.445), u(0.865)], radius=u(0.028), fill=BODY_TOP)   # plug body
        d.rounded_rectangle([u(0.215), u(0.785), u(0.300), u(0.845)], radius=u(0.012), fill=STRAP)      # plug tip
    return img.resize((px, px), Image.LANCZOS)


def detail_for(px):
    return 0 if px <= 24 else 1 if px <= 48 else 2


def main():
    icons = [render(px, detail_for(px)) for px in SIZES]
    big = icons[-1]
    ico = HERE / 'shramko-goggles-link.ico'
    big.save(ico, format='ICO', sizes=[(p, p) for p in SIZES], append_images=icons[:-1], bitmap_format='bmp')
    master = render(1024, 2)
    master.save(HERE / 'shramko-goggles-link.png')
    # contact sheet for a human look at every size
    sheet = Image.new('RGBA', (sum(SIZES) + 12 * (len(SIZES) + 1), 256 + 24), (40, 44, 52, 255))
    x = 12
    for im in icons:
        sheet.alpha_composite(im, (x, 12 + 256 - im.height))
        x += im.width + 12
    sheet.save(HERE / 'sizes-preview.png')
    print('wrote', ico, ico.stat().st_size, 'bytes; sizes', SIZES)


if __name__ == '__main__':
    main()
