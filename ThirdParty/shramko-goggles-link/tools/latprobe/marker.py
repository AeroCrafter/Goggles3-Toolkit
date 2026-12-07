"""Marker strip for latprobe: 14 cells of 40 px (white reference, black reference, 12-bit counter) in a
top-most window at the top-left of the screen. Every change is followed by DwmFlush(); the QPC time
after it is the "shown on the PC monitor" time (+-1 composition, 6-7 ms at 165 Hz).

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import ctypes
import time

NCELL, CELL, BITS = 14, 40, 12
MIN_CONTRAST = 80


def qpc_us():
    return time.perf_counter_ns() // 1000


def read_counter(lum):
    """lum = NCELL luminance values (cell centres). Returns (counter, white, black); counter -1 when the
    two reference cells do not differ enough (strip not visible or smeared)."""
    white, black = lum[0], lum[1]
    if white - black < MIN_CONTRAST:
        return -1, white, black
    thr = (white + black) / 2
    return sum(1 << b for b in range(BITS) if lum[2 + b] > thr), white, black


def counter_bits(k):
    """The 12 counter bits of presentation number k, least significant first."""
    v = k % (1 << BITS)
    return [(v >> b) & 1 for b in range(BITS)]


def cell_centres(scale):
    """x offsets (in the encoded picture) of the cell centres for a screen->picture scale."""
    return [int((j + 0.5) * CELL * scale) for j in range(NCELL)]


def set_dpi_aware():
    """Physical pixels for every size query and for the marker window. Idempotent. A library caller
    that measured before this ran saw the DPI-scaled screen (1707x960 for 2560x1440 at 150 %), so
    the crop geometry of the FIRST measure() of a process was wrong (bogus 18 s); later calls were
    right because run_marker had made the process aware by then."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


def run_marker(stop, presents):
    """Draw the strip until stop is set; presents gets (k, t_before_flush, t_present). Main thread (Tk)."""
    set_dpi_aware()
    import tkinter as tk
    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes('-topmost', True)
    root.geometry('%dx%d+0+0' % (NCELL * CELL, CELL))
    cv = tk.Canvas(root, width=NCELL * CELL, height=CELL, highlightthickness=0, bg='black')
    cv.pack()
    rects = [cv.create_rectangle(j * CELL, 0, (j + 1) * CELL, CELL, width=0, fill='black')
             for j in range(NCELL)]
    cv.itemconfig(rects[0], fill='white')
    state = [None] * NCELL
    dwm = ctypes.windll.dwmapi
    k = 0
    while not stop.is_set():
        k += 1
        for b, bit in enumerate(counter_bits(k)):
            col = 'white' if bit else 'black'
            if state[2 + b] != col:
                cv.itemconfig(rects[2 + b], fill=col)
                state[2 + b] = col
        root.update()
        t0 = qpc_us()
        dwm.DwmFlush()
        presents.append((k, t0, qpc_us()))
    root.destroy()
